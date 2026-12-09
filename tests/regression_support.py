"""Shared helpers for the offline extension regression tests."""

from __future__ import annotations

import io
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
from rich.console import Console

ROOT = Path(__file__).resolve().parents[1]
for _directory in (ROOT / "moviesda", ROOT / "isaidub", ROOT / "dubbed",
                   ROOT / "yts", ROOT / "anime"):
    if str(_directory) not in sys.path:
        sys.path.insert(0, str(_directory))

from eiga_cli.api import CatalogueCache, Scraper
from eiga_cli.extensions.context import ExtensionAccess


def site_settings(domain: str, endpoints: dict | None = None, junk_titles: list | None = None) -> dict:
    return {
        "domains": {"site": domain},
        "endpoints": endpoints or {},
        "junk_titles": junk_titles or [],
    }


def make_context(client: httpx.AsyncClient, settings: dict, cache_dir: Path,
                 extensions: dict | None = None, download: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        settings=settings,
        http=client,
        scraper=Scraper(),
        cache=CatalogueCache(cache_dir),
        console=Console(file=io.StringIO(), force_terminal=False, width=200),
        download=download,
        extensions=ExtensionAccess(extensions or {}),
    )


def quiet_console() -> Console:
    return Console(file=io.StringIO(), force_terminal=False, width=200)


def html(text: str) -> httpx.Response:
    return httpx.Response(200, text=text)


def media(url: str | None = None) -> httpx.Response:
    headers = {"Content-Type": "video/mp4"}
    if url is not None:
        headers["Location"] = url
        return httpx.Response(302, headers=headers)
    return httpx.Response(200, headers=headers, content=b"x")
