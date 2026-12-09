"""Anime (YouTube) extension entrypoint.

Every configured YouTube channel is browsed through its ``/playlists`` tab by
yt-dlp: a playlist is a series/season and each video inside it is an episode.
"""

from __future__ import annotations

import argparse
import sys

from eiga_cli.api import MediaRequest, add_search_args, choose_link
from eiga_cli.api.errors import NoResultsError

from .provider import episode_labels, media_title
from .search import playlist_episodes, search_all
from .settings import settings


def _warn(ctx, message: str) -> None:
    console = getattr(ctx, "console", None)
    if console is not None:
        console.print(f"[yellow]{message}[/yellow]")


async def _pick(items, message: str, labels: list[str]):
    """Prompt when interactive; take the first item in pipes/print-url runs."""
    if not items:
        raise NoResultsError("Nothing to select.")
    if not sys.stdin.isatty():
        return items[0]
    return await choose_link(message, items, labels=labels)


async def run(ctx, args) -> MediaRequest:
    query = " ".join(args.search) if args.search else None
    config = settings(ctx)
    playlists, errors = await search_all(ctx, query, args.year,
                                         timeout=config.command_timeout)
    for error in errors:
        _warn(ctx, f"Skipped a channel: {error}")
    if not playlists:
        raise NoResultsError("No anime playlists found. Try another title.")

    chosen = await _pick(playlists, "Select a series (type to filter):",
                         [item.title for item in playlists])
    episodes = await playlist_episodes(chosen.url, config, timeout=config.episode_timeout)
    if not episodes:
        raise NoResultsError("No episodes found in that playlist.")
    episode = await _pick(episodes, "Select an episode (type to filter):",
                          episode_labels(episodes))
    return MediaRequest(episode.url, media_title(chosen.title, episode), kind="media")


def configure_parser(parser: argparse.ArgumentParser) -> None:
    add_search_args(parser)


def register(registry) -> None:
    registry.add_command(
        name="anime", aliases=("ani",),
        help="Search anime playlists on YouTube channels",
        configure=configure_parser, handler=run,
        description="Browse Muse India, Ani-One India and REMOW series and episodes via yt-dlp.",
    )
    from .provider import resolve as resolve_provider
    from .provider import search as search_provider
    registry.add_search_provider(
        id="anime", search=search_provider, supports=("query", "year"),
        year_mode="text", resolve=resolve_provider,
    )


__all__ = ["configure_parser", "register", "run"]
