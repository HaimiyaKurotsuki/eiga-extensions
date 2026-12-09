"""Channel-scoped search and playlist enumeration through yt-dlp."""

from __future__ import annotations

import asyncio
import re
from urllib.parse import parse_qs, urlsplit

from eiga_cli.api.errors import ExtensionError

from .models import Episode, Playlist
from .settings import (AnimeSettings, Channel, channel_search_url,
                       playlist_url, settings, validate_query, watch_url)
from .ytdlp import list_lines

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
SKIP_TITLES = frozenset({
    "[Private video]", "[Deleted video]", "Private video", "Deleted video",
})

# A real tab keeps titles containing "|" or " - " intact.
PLAYLIST_PRINT = "%(title)s\t%(url)s"
EPISODE_PRINT = "%(playlist_index)s\t%(id)s\t%(title)s"


def _base_args() -> list[str]:
    return ["--flat-playlist", "--simulate", "--no-warnings"]


def _cookie_args(config: AnimeSettings) -> list[str]:
    if config.cookies_from_browser:
        return ["--cookies-from-browser", config.cookies_from_browser]
    return []


def _playlist_id(url: str) -> str:
    """Extract a playlist id from a playlist URL (or a bare id)."""
    value = (url or "").strip()
    if not value:
        return ""
    parts = urlsplit(value)
    if not parts.scheme:
        return value if re.fullmatch(r"[A-Za-z0-9_-]{10,}", value) else ""
    if parts.hostname and parts.hostname.endswith("youtube.com"):
        if parts.path.rstrip("/") == "/playlist":
            values = parse_qs(parts.query).get("list")
            return values[0] if values else ""
    return ""


def playlist_from_line(line: str, channel: Channel, referer: str) -> Playlist | None:
    """Parse one ``title<TAB>url`` line; keep playlists only."""
    title, separator, link = line.partition("\t")
    if not separator:
        return None
    playlist_id = _playlist_id(link)
    if not playlist_id:
        return None
    return Playlist(
        title=title.strip() or playlist_id,
        url=playlist_url(playlist_id),
        referer=referer,
        channel=channel.name,
        playlist_id=playlist_id,
    )


def episode_from_line(line: str, referer: str) -> Episode | None:
    """Parse one ``index<TAB>id<TAB>title`` line; skip unavailable videos."""
    index_text, separator, rest = line.partition("\t")
    if not separator:
        return None
    video_id, second, title = rest.partition("\t")
    video_id = video_id.strip()
    if not VIDEO_ID_RE.fullmatch(video_id):
        return None
    title = title.strip() if second else ""
    if title in SKIP_TITLES:
        return None
    # Keep one printed line per episode even if the title embeds a tab.
    title = " ".join(title.split())
    try:
        index = int(index_text.strip())
    except ValueError:
        index = 0
    label = title or (f"Episode {index}" if index else "Episode")
    return Episode(label, watch_url(video_id), referer, index, video_id)


async def search_channel(channel: Channel, query: str, config: AnimeSettings,
                         *, timeout: float | None = None) -> list[Playlist]:
    """Search one channel and return the playlists it exposes."""
    referer = channel_search_url(channel.id, query)
    lines = await list_lines(
        [
            *_base_args(),
            *_cookie_args(config),
            "--playlist-end", str(config.search_end),
            "--print", PLAYLIST_PRINT,
            referer,
        ],
        timeout=timeout if timeout is not None else config.search_timeout,
        prefix=config.yt_dlp,
    )
    found: list[Playlist] = []
    seen: set[str] = set()
    for line in lines:
        item = playlist_from_line(line, channel, referer)
        if item is None or item.playlist_id in seen:
            continue
        seen.add(item.playlist_id)
        found.append(item)
    return found


async def search_all(ctx, query, year=None, *, timeout: float | None = None
                     ) -> tuple[list[Playlist], list[str]]:
    """Search every configured channel in parallel.

    Returns ``(playlists, errors)``: one channel failing must not hide the
    other channel's results. Only an empty result with errors is raised by the
    caller.
    """
    config = settings(ctx)
    needle = validate_query(query, year)
    if not config.channels:
        raise ExtensionError(
            "No anime channels configured. Set extensions.anime.channels in config.json."
        )
    effective = timeout if timeout is not None else config.search_timeout
    outcomes = await asyncio.gather(
        *(search_channel(channel, needle, config, timeout=effective)
          for channel in config.channels),
        return_exceptions=True,
    )

    playlists: list[Playlist] = []
    seen: set[str] = set()
    errors: list[str] = []
    for channel, outcome in zip(config.channels, outcomes):
        if isinstance(outcome, BaseException):
            errors.append(f"{channel.name}: {outcome}")
            continue
        for item in outcome:
            if item.playlist_id in seen:
                continue
            seen.add(item.playlist_id)
            playlists.append(item)
    return playlists, errors


async def playlist_episodes(url: str, config: AnimeSettings,
                            *, timeout: float | None = None) -> list[Episode]:
    """Flat-list every video in a playlist, skipping unavailable entries."""
    lines = await list_lines(
        [
            *_base_args(),
            "--ignore-errors",
            *_cookie_args(config),
            "--playlist-end", str(config.episode_limit),
            "--print", EPISODE_PRINT,
            url,
        ],
        timeout=timeout if timeout is not None else config.episode_timeout,
        prefix=config.yt_dlp,
    )
    episodes: list[Episode] = []
    seen: set[str] = set()
    for line in lines:
        item = episode_from_line(line, url)
        if item is None or item.video_id in seen:
            continue
        seen.add(item.video_id)
        episodes.append(item)
    return episodes


__all__ = [
    "episode_from_line",
    "playlist_episodes",
    "playlist_from_line",
    "search_all",
    "search_channel",
]
