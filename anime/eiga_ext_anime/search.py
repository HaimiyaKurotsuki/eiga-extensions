"""Channel playlist enumeration and local title matching through yt-dlp.

YouTube's in-channel search is not a catalogue: it ranks a handful of videos
and playlists, changes with case and wording, and can omit a playlist that
plainly exists on the channel. Enumerating the channel's ``/playlists`` tab
once and matching titles locally is deterministic, complete, and fast enough
for the fan-out budget.
"""

from __future__ import annotations

import asyncio
import re
from urllib.parse import parse_qs, urlsplit

from eiga_cli.api import match_score
from eiga_cli.api.errors import ExtensionError

from .models import Episode, Playlist
from .settings import (AnimeSettings, Channel, channel_playlists_url,
                       playlist_url, settings, validate_query, watch_url)
from .ytdlp import list_lines

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
SKIP_TITLES = frozenset({
    "[Private video]", "[Deleted video]", "Private video", "Deleted video",
})

# A real tab keeps titles containing "|" or " - " intact. ``live_status`` is
# ``NA`` for ordinary videos and ``is_upcoming`` for a scheduled premiere.
PLAYLIST_PRINT = "%(title)s\t%(url)s"
EPISODE_PRINT = "%(playlist_index)s\t%(id)s\t%(live_status)s\t%(title)s"
MISSING_VALUES = frozenset({"", "NA", "N/A", "NONE"})

# Titles abbreviate languages ("EN Sub", "JPN Dub"), so a plain token match on
# "english" would miss them. Expand a language word to its common spellings.
LANGUAGE_ALIASES = {
    "english": ("english", "eng", "en"),
    "eng": ("eng", "english", "en"),
    "en": ("en", "eng", "english"),
    "tamil": ("tamil", "tam"),
    "tam": ("tam", "tamil"),
    "telugu": ("telugu", "tel"),
    "tel": ("tel", "telugu"),
    "hindi": ("hindi", "hin"),
    "hin": ("hin", "hindi"),
    "malayalam": ("malayalam", "mal"),
    "mal": ("mal", "malayalam"),
    "kannada": ("kannada", "kan"),
    "kan": ("kan", "kannada"),
    "bengali": ("bengali", "bangla", "ben"),
    "bangla": ("bangla", "bengali", "ben"),
    "japanese": ("japanese", "jpn", "jp"),
    "jpn": ("jpn", "japanese", "jp"),
    "korean": ("korean", "kor"),
    "kor": ("kor", "korean"),
    "dubbed": ("dubbed", "dub"),
    "dub": ("dub", "dubbed"),
    "subbed": ("subbed", "sub"),
    "sub": ("sub", "subbed"),
}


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
    """Parse one ``index<TAB>id<TAB>live_status<TAB>title`` line.

    YouTube playlists keep slots for private and deleted uploads: yt-dlp
    reports their id but prints ``NA`` for the missing title, and a scheduled
    premiere arrives with ``live_status=is_upcoming``. Neither can be played,
    so both are dropped instead of offered as a nameless episode.
    """
    index_text, separator, rest = line.partition("\t")
    if not separator:
        return None
    video_id, second, rest = rest.partition("\t")
    live_status, third, title = rest.partition("\t")
    video_id = video_id.strip()
    if not second or not VIDEO_ID_RE.fullmatch(video_id):
        return None
    title = " ".join(title.split()) if third else ""
    if title.upper() in MISSING_VALUES or title in SKIP_TITLES:
        return None
    if live_status.strip().lower() == "is_upcoming":
        return None
    try:
        index = int(index_text.strip())
    except ValueError:
        index = 0
    return Episode(title, watch_url(video_id), referer, index, video_id)


def query_variants(query: str) -> list[str]:
    """Expand language words so "english" also matches "EN Sub" titles."""
    words = str(query or "").split()
    positions = [position for position, word in enumerate(words)
                 if word.casefold().strip(",.") in LANGUAGE_ALIASES]
    if not positions:
        return [query]
    variants = {tuple(words)}
    for position in positions:
        key = words[position].casefold().strip(",.")
        expanded = set()
        for variant in variants:
            for alias in LANGUAGE_ALIASES[key]:
                parts = list(variant)
                parts[position] = alias
                expanded.add(tuple(parts))
        variants |= expanded
    return [" ".join(parts) for parts in sorted(variants)]


# A promo keeps the language word but is not the series a language search is
# looking for, and its shorter title otherwise scores above a real dub.
PROMO_WORDS = frozenset({
    "pv", "trailer", "teaser", "promo", "preview", "recap",
})


def _is_promo(title: str) -> bool:
    return any(word in PROMO_WORDS for word in re.findall(r"[a-z]+", title.casefold()))


def rank_playlists(playlists: list[Playlist], query: str) -> list[Playlist]:
    """Keep playlists whose title matches the query, best match first."""
    variants = query_variants(query)
    scored: list[tuple[tuple[int, bool, float], int, Playlist]] = []
    for order, item in enumerate(playlists):
        best: tuple[int, float] | None = None
        for variant in variants:
            score = match_score(item.title, variant)
            if score is not None and (best is None or score > best):
                best = score
        if best is not None:
            scored.append(((best[0], _is_promo(item.title), best[1]), order, item))
    scored.sort(key=lambda entry: (-entry[0][0], entry[0][1], -entry[0][2], entry[1]))
    return [item for _, _, item in scored]


async def channel_playlists(channel: Channel, config: AnimeSettings,
                            *, timeout: float | None = None) -> list[Playlist]:
    """Enumerate every public playlist on one channel (no query filtering)."""
    referer = channel_playlists_url(channel.id)
    lines = await list_lines(
        [
            *_base_args(),
            *_cookie_args(config),
            "--playlist-end", str(config.playlist_scan),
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
    """Match every configured channel's playlists against the query.

    Returns ``(playlists, errors)``: one channel failing must not hide the
    other channel's results. Only an empty result with errors is raised by the
    caller. A year is treated as a hint: when no title carries it, the same
    catalogue is matched again without it instead of returning nothing.
    """
    config = settings(ctx)
    needle = validate_query(query, year)
    base = " ".join(str(query or "").split())
    if not config.channels:
        raise ExtensionError(
            "No anime channels configured. Set extensions.anime.channels in config.json."
        )
    effective = timeout if timeout is not None else config.search_timeout
    outcomes = await asyncio.gather(
        *(channel_playlists(channel, config, timeout=effective)
          for channel in config.channels),
        return_exceptions=True,
    )

    catalogue: list[Playlist] = []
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
            catalogue.append(item)

    ranked = rank_playlists(catalogue, needle)
    if not ranked and base and base != needle:
        ranked = rank_playlists(catalogue, base)
    return ranked, errors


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
    "channel_playlists",
    "episode_from_line",
    "playlist_episodes",
    "playlist_from_line",
    "query_variants",
    "rank_playlists",
    "search_all",
]
