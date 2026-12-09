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
    if _module_available("yt_dlp"):
        return [sys.executable, "-m", "yt_dlp"]
    if getattr(sys, "frozen", False):
        return [sys.executable, "--_yt-dlp"]
    found = shutil.which("eiga-cli")
    if found:
        return [found, "--_yt-dlp"]
    raise YtDlpMissing(
        "yt-dlp was not found. Install it (pip install yt-dlp) or set "
        "extensions.anime.yt_dlp to its path."
    )


def _reason(stderr: str, stdout: str) -> str:
    for line in stderr.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.upper().startswith("ERROR:"):
            line = line.split(":", 1)[1].strip()
        return line[:300]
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
