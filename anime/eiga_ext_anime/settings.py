"""Channel inventory, URL builders, limits and query validation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from eiga_cli.api.errors import NoResultsError

CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")

# Used when the manifest/config does not provide a channels list.
DEFAULT_CHANNELS: tuple[tuple[str, str], ...] = (
    ("UCYYhAzgWuxPauRXdPpLAX3Q", "Muse India"),
    ("UC67pLBZ_z4Gd46t6mW7uHjA", "Ani-One India"),
    ("UCsj_CYajUSQ2ca8bYCMan9g", "It's Anime powered by REMOW"),
)


@dataclass(frozen=True)
class Channel:
    id: str
    name: str


@dataclass(frozen=True)
class AnimeSettings:
    channels: tuple[Channel, ...]
    playlist_scan: int = 1000
    search_timeout: float = 15.0
    command_timeout: float = 45.0
    episode_timeout: float = 60.0
    episode_limit: int = 5000
    cookies_from_browser: str | None = None
    yt_dlp: str | None = None


def _number(value, default, low, high, cast):
    try:
        number = cast(value)
    except (TypeError, ValueError):
        return default
    return min(high, max(low, number))


def _clean_text(value) -> str | None:
    text = str(value or "").strip()
    return text or None


def _channels(raw) -> tuple[Channel, ...]:
    if raw is None:
        return tuple(Channel(cid, name) for cid, name in DEFAULT_CHANNELS)
    if not isinstance(raw, (list, tuple)):
        return tuple(Channel(cid, name) for cid, name in DEFAULT_CHANNELS)

    found: list[Channel] = []
    seen: set[str] = set()
    for item in raw:
        cid = name = None
        if isinstance(item, str):
            cid = item
        elif isinstance(item, dict):
            cid = item.get("id") or item.get("channel_id")
            name = item.get("name") or item.get("title")
        cid = str(cid or "").strip()
        if not CHANNEL_ID_RE.fullmatch(cid) or cid in seen:
            continue
        seen.add(cid)
        found.append(Channel(cid, str(name or cid).strip()))
    return tuple(found)


def settings(ctx) -> AnimeSettings:
    raw = getattr(ctx, "settings", None) or {}
    # The fan-out engine cancels a provider after 20s, so its own budget must
    # stay below that; the named command can afford a longer deadline.
    return AnimeSettings(
        channels=_channels(raw.get("channels")),
        playlist_scan=_number(raw.get("playlist_scan"), 1000, 1, 10000, int),
        search_timeout=_number(raw.get("search_timeout"), 15.0, 1.0, 18.0, float),
        command_timeout=_number(raw.get("command_timeout"), 45.0, 1.0, 300.0, float),
        episode_timeout=_number(raw.get("episode_timeout"), 60.0, 1.0, 600.0, float),
        episode_limit=_number(raw.get("episode_limit"), 5000, 1, 50000, int),
        cookies_from_browser=_clean_text(raw.get("cookies_from_browser")),
        yt_dlp=_clean_text(raw.get("yt_dlp")),
    )


def validate_query(query, year=None) -> str:
    text = " ".join(str(query or "").split())
    if not text:
        raise NoResultsError('Enter an anime title, for example: anime -s "blue lock"')
    year_text = str(year or "").strip()
    if year_text and year_text not in text:
        text = f"{text} {year_text}"
    return text


def channel_playlists_url(channel_id: str) -> str:
    """The channel's own playlist catalogue, independent of search ranking."""
    return f"https://www.youtube.com/channel/{channel_id}/playlists"


def playlist_url(playlist_id: str) -> str:
    return f"https://www.youtube.com/playlist?list={playlist_id}"


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"
