"""Async yt-dlp subprocess helpers.

The extension never imports the ``yt_dlp`` package: CI installs the core API
without the downloader, and a missing binary must surface as a per-source
error rather than an import failure.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import os
import shutil
import sys
from typing import Sequence

from eiga_cli.api.errors import ExtensionError


class YtDlpError(ExtensionError):
    """yt-dlp is missing, failed, or exceeded its deadline."""


class YtDlpMissing(YtDlpError):
    pass


class YtDlpTimeout(YtDlpError):
    pass


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _within(path: str, root: str) -> bool:
    """Return True when ``path`` is ``root`` or lives inside it."""
    try:
        path = os.path.abspath(path)
        root = os.path.abspath(root)
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def _clean_env() -> dict[str, str]:
    """Return an environment safe for an external ``yt-dlp`` process.

    A frozen (PyInstaller) build prepends its private bundle directory to
    ``LD_LIBRARY_PATH``. Children inherit that, so a system/venv Python
    running yt-dlp can load the bundle's OpenSSL instead of its own and die
    with e.g. ``ImportError: OPENSSL_3.3.0 not found``. Strip the bundle
    paths (and the matching Python overrides) before spawning yt-dlp.
    """
    env = dict(os.environ)
    bundle = getattr(sys, "_MEIPASS", None)
    if not bundle:
        return env

    for name in ("LD_LIBRARY_PATH", "LD_PRELOAD", "DYLD_LIBRARY_PATH",
                 "DYLD_INSERT_LIBRARIES"):
        value = env.get(name)
        if not value:
            continue
        separator = os.pathsep if "LIBRARY_PATH" in name else None
        parts = value.split(separator) if separator else value.split()
        kept = [part for part in parts if part and not _within(part, bundle)]
        if kept:
            env[name] = (separator or " ").join(kept)
        else:
            env.pop(name, None)

    for name in ("PYTHONHOME", "PYTHONPATH"):
        env.pop(name, None)
    return env


def command_prefix(explicit: str | None = None) -> list[str]:
    """Return the command that runs yt-dlp, resolved lazily."""
    if explicit:
        return [str(explicit)]
    env = os.environ.get("EIGA_YT_DLP")
    if env:
        return [env]
    found = shutil.which("yt-dlp")
    if found:
        return [found]
    if getattr(sys, "frozen", False):
        # ``sys.executable -m yt_dlp`` cannot work in a frozen build: the
        # binary's own parser sees ``-m``. Ask it for its bundled copy instead.
        return [sys.executable, "--_yt-dlp"]
    if _module_available("yt_dlp"):
        return [sys.executable, "-m", "yt_dlp"]
    found = shutil.which("eiga-cli")
    if found:
        return [found, "--_yt-dlp"]
    raise YtDlpMissing(
        "yt-dlp was not found. Install it (pip install yt-dlp) or set "
        "extensions.anime.yt_dlp to its path."
    )


def _reason(stderr: str, stdout: str) -> str:
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    for line in lines:
        if line.upper().startswith("ERROR:"):
            return line.split(":", 1)[1].strip()[:300]
    if lines and lines[0].startswith("Traceback (most recent call last)"):
        # The final line carries the actual exception (ImportError, etc.).
        return lines[-1][:300]
    if lines:
        return lines[0][:300]
    for line in stdout.splitlines():
        if line.strip():
            return line.strip()[:300]
    return "no output"


async def list_lines(args: Sequence[str], *, timeout: float,
                     prefix: str | None = None) -> list[str]:
    """Run yt-dlp and return non-empty stdout lines, or raise ``YtDlpError``."""
    command = [*command_prefix(prefix), *args]
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_clean_env(),
        )
    except FileNotFoundError as exc:
        raise YtDlpMissing(f"yt-dlp was not found at {command[0]!r}.") from exc
    except OSError as exc:
        raise YtDlpError(f"Could not start yt-dlp: {exc}") from exc

    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError as exc:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        with contextlib.suppress(Exception):
            await process.wait()
        raise YtDlpTimeout(f"yt-dlp timed out after {timeout:.0f}s") from exc

    output = stdout.decode("utf-8", "replace")
    if process.returncode != 0:
        reason = _reason(stderr.decode("utf-8", "replace"), output)
        raise YtDlpError(f"yt-dlp failed: {reason}")
    return [line for line in output.splitlines() if line.strip()]
