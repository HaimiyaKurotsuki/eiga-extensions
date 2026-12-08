"""Isaidub catalogues extension entrypoint."""

from __future__ import annotations

import argparse

from eiga_cli.api import (ChoiceSelectors, MediaRequest, ResolveSpec,
                          add_search_args, choose_link, resolve_chain)
from eiga_cli.api.errors import NoResultsError

from .search import CHOICE_SELECTORS, list_dubbed as _list_dubbed
from .search import list_english as _list_english
from .search import validate_search as _validate_search
from .settings import catalogue_root as _catalogue_root
from .settings import endpoint as _endpoint
from .settings import settings as _settings


async def run(ctx, args) -> MediaRequest:
    query = " ".join(args.search) if args.search else None
    if args.english:
        movies, junk = await _list_english(ctx, query, args.year)
    else:
        movies, junk = await _list_dubbed(ctx, query, args.year)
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


async def list_dubbed_for_dependency(ctx, query: str | None, year: str | None):
    movies, _junk = await _list_dubbed(ctx, query, year)
    return movies


def configure_parser(parser: argparse.ArgumentParser) -> None:
    add_search_args(parser)
    parser.add_argument("--english", action="store_true", help="Search the English catalogue")
    parser.add_argument("--dubbed", action="store_true", help="Search the dubbed catalogue (default)")


def register(registry) -> None:
    registry.add_command(name="isaidub", aliases=("english",), help="Search Isaidub catalogues",
                         configure=configure_parser, handler=run,
                         description="Search Isaidub dubbed or English catalogues.")
    from .provider import resolve as resolve_provider
    from .provider import search as search_provider
    registry.add_search_provider(
        id="isaidub", search=search_provider, supports=("query", "year"),
        year_mode="catalogue", defaults={"mode": "dubbed"},
        resolve=resolve_provider,
    )
