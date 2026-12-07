"""YTSRS movie and series extension entrypoint."""

from __future__ import annotations

import argparse

from rich.console import Console

from InquirerPy import inquirer

from eiga_cli.api import MediaRequest, add_search_args, choose_link
from eiga_cli.api.errors import NoResultsError, ScrapeError

from .models import Episode, QUALITY_LABELS, Release, StreamCandidate, StreamLink
from .parsing import alpine_json as _alpine_json
from .parsing import quality as _quality
from .parsing import release_name as _release_name
from .parsing import row_seeds as _row_seeds
from .parsing import row_size as _row_size
from .parsing import seed_count as _seed_count
from .parsing import srv_servers as _srv_servers
from .parsing import torrent_links as _torrent_links
from .search import find_titles
from .selection import choose_release as choose_release_impl
from .selection import group_releases as _group_releases
from .series import pack_releases as _pack_releases
from .series import series_releases as series_releases_impl
from .settings import search_url
from .settings import settings as _settings
from .settings import validate_search as _validate_search
from .streams import choose_stream as _choose_stream
from .streams import player_candidates as _player_candidates
from .streams import stream_fallback as stream_fallback_impl
from .streams import stream_link as _stream_link
from .streams import vidsrc_api as _vidsrc_api
from .streams import vidsrc_dead as _vidsrc_dead

console = Console()


async def _choose_release(releases):
    return await choose_release_impl(releases, choose_link=choose_link)


async def _stream_fallback(ctx, soup, page_url, packs=None, season=None, episode=None):
    return await stream_fallback_impl(
        ctx, soup, page_url, packs, season, episode,
        choose_link=choose_link, console=console)


async def _series_releases(ctx, domain, page, text, download=True):
    return await series_releases_impl(
        ctx, domain, page, text, download,
        alpine_json=_alpine_json, choose_link=choose_link, choose_stream=_choose_stream,
        torrent_links=_torrent_links, stream_fallback=_stream_fallback, console=console)


async def run(ctx, args) -> MediaRequest:
    query = " ".join(args.search) if args.search else None
    year = args.year
    # Play/download is controlled by eiga-cli core (ctx.download).
    download = bool(getattr(ctx, "download", not getattr(args, "play", False)))
    domain, search_path = _settings(ctx)
    needle = _validate_search(query, year)
    start = search_url(domain, search_path, needle, year)
    movies = await find_titles(ctx, start)

    if not movies:
        raise NoResultsError("No YTSRS results. Try another title or year.")
    chosen = await choose_link("Select a movie or series:", movies,
                               labels=[f"[YTS] {link.title}" for link in movies])
    page = await ctx.scraper.fetch_page(ctx.http, chosen.url, chosen.referer)
    if page.soup is None:
        raise ScrapeError(page.url, "detail page has no HTML")
    text = str(page.soup)

    if _alpine_json(text, "seasons") is not None:
        releases = await _series_releases(ctx, domain, page, text, download)
    else:
        releases = _torrent_links(page.soup, "#torrents", page.url)
        if not releases:
            console.print("[yellow]\\[watch only] No download available; opening Web stream.[/yellow]")
            releases = await _stream_fallback(ctx, page.soup, page.url)
        elif (not download and _player_candidates(text, page.url)
              and await _choose_stream() == "web"):
            try:
                releases = await _stream_fallback(ctx, page.soup, page.url)
            except NoResultsError as exc:
                console.print(f"[yellow]{exc} Offering the torrent instead.[/yellow]")
    if not releases:
        raise NoResultsError("No download or stream option found on that page.")

    selected = await _choose_release(releases)
    kind = "stream" if isinstance(selected, StreamLink) else "media"
    if kind == "stream":
        console.print("[yellow]This opens a stream page in the player, not a torrent download.[/yellow]")
    fallbacks = selected.fallbacks if kind == "stream" else ()
    # Magnet links stay kind=media; kind=stream is used for web stream pages.
    return MediaRequest(selected.url, chosen.title, selected.referer or page.url, kind, fallbacks)


def configure_parser(parser: argparse.ArgumentParser) -> None:
    add_search_args(parser)


def register(registry) -> None:
    registry.add_command(name="yts", aliases=(), help="Search YTSRS movies and series",
                         configure=configure_parser, handler=run,
                         description="Search YTSRS and resolve magnet or web-stream links.")
    from .provider import resolve as resolve_provider
    from .provider import search as search_provider
    registry.add_search_provider(
        id="yts", search=search_provider, supports=("query", "year"),
        year_mode="text", resolve=resolve_provider,
    )
