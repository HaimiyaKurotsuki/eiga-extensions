"""Non-interactive search provider and episode resolve hook."""

from __future__ import annotations

import sys

from eiga_cli.api import MediaRequest, SearchResult, choose_link
from eiga_cli.api.errors import ExtensionError, NoResultsError

from .models import Episode
from .search import playlist_episodes, search_all
from .settings import settings


def media_title(playlist_title: str, episode: Episode) -> str:
    """Keep the series name in the filename when the episode omits it."""
    series = " ".join(str(playlist_title or "").split())
    title = " ".join(str(episode.title or "").split())
    if not title:
        return series or "Episode"
    if series and series.casefold() not in title.casefold():
        return f"{series} - {title}"
    return title


def episode_labels(episodes: list[Episode]) -> list[str]:
    labels = []
    for position, episode in enumerate(episodes, start=1):
        index = episode.index or position
        labels.append(f"{index:02d}. {episode.title}")
    return labels


async def search(ctx, query: str | None, year: str | None) -> list[SearchResult]:
    """Return playlist hits without prompting."""
    playlists, errors = await search_all(ctx, query, year)
    if not playlists:
        if errors:
            raise ExtensionError("; ".join(errors))
        return []
    return [
        SearchResult(title=item.title, url=item.url, source=item.channel,
                     referer=item.referer)
        for item in playlists
    ]


async def resolve(ctx, result: SearchResult) -> MediaRequest | None:
    """List the picked playlist's episodes and choose one."""
    config = settings(ctx)
    episodes = await playlist_episodes(result.url, config, timeout=config.episode_timeout)
    if not episodes:
        raise NoResultsError("No playable episodes found in that playlist.")
    if sys.stdin.isatty():
        chosen = await choose_link("Select an episode (type to filter):",
                                   episodes, labels=episode_labels(episodes))
    else:
        chosen = episodes[0]
    return MediaRequest(chosen.url, media_title(result.title, chosen), kind="media")


__all__ = ["episode_labels", "media_title", "resolve", "search"]
