"""Moviesda Tamil catalogue extension entrypoint."""

from __future__ import annotations

import argparse

from eiga_cli.api import (ChoiceSelectors, MediaRequest, ResolveSpec,
                          add_search_args, choose_link, resolve_chain)
from eiga_cli.api.errors import NoResultsError

from .search import CHOICE_SELECTORS, dubbed_movies as _dubbed_movies
from .search import list_movies as _list_movies
from .search import validate_search as _validate_search
from .settings import catalogue_root as _catalogue_root
from .settings import endpoint as _endpoint
from .settings import settings as _settings


async def run(ctx, args) -> MediaRequest:
    query = " ".join(args.search) if args.search else None
    movies, junk, _ = await _list_movies(ctx, query, args.year, args.latest)
    if not movies:
        raise NoResultsError("No movies found. Try another title, year or source.")
    chosen = await choose_link("Select a movie (type to filter):", movies)
    spec = ResolveSpec(choice_selectors=ChoiceSelectors(
        downloads=CHOICE_SELECTORS.downloads,
        entries=CHOICE_SELECTORS.entries,
        generic_links=CHOICE_SELECTORS.generic_links,
        junk_titles=junk,
        watch_title_pattern=CHOICE_SELECTORS.watch_title_pattern,
    ))
    media = await resolve_chain(ctx.http, ctx.scraper, ctx.cache, chosen, spec)
    return MediaRequest(url=media.url, title=chosen.title, referer=media.referer, kind="media")


async def run_dubbed_listing(ctx, args):
    # used by dubbed extension
    query = " ".join(args.search) if args.search else None
    return await _dubbed_movies(ctx, query, args.year)


def configure_parser(parser: argparse.ArgumentParser) -> None:
    add_search_args(parser)
    parser.add_argument("--latest", action="store_true", help="Show latest releases")


def register(registry) -> None:
    registry.add_command(name="moviesda", aliases=("tamil",), help="Search Moviesda Tamil catalogue",
                         configure=configure_parser, handler=run,
                         description="Search and resolve Moviesda Tamil releases.")
    from .provider import resolve as resolve_provider
    from .provider import search as search_provider
    registry.add_search_provider(
        id="moviesda", search=search_provider, supports=("query", "year"),
        year_mode="catalogue", resolve=resolve_provider,
    )
