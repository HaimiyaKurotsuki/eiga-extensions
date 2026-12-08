"""Combined Moviesda + Isaidub dubbed search entrypoint."""

from __future__ import annotations

import argparse

from eiga_cli.api import (ChoiceSelectors, MediaRequest, ResolveSpec,
                          add_search_args, choose_link, resolve_chain)
from eiga_cli.api.errors import NoResultsError

from .models import TaggedLink
from .search import collect, validate_search as _validate_search

# Source-specific selectors kept in the extension (core stays source-neutral).
CHOICE_SELECTORS = ChoiceSelectors(
    downloads=".dlink a[href], a.coral[href]",
    entries=".f a[href], .folder a[href]",
    watch_title_pattern=r"watch|play online",
)


async def run(ctx, args) -> MediaRequest:
    query = " ".join(args.search) if args.search else None
    _validate_search(query)
    moviesda = ctx.extensions.get("moviesda")
    isaidub = ctx.extensions.get("isaidub")
    if moviesda is None or isaidub is None:
        raise NoResultsError("Dubbed extension requires moviesda and isaidub extensions to be loaded.")

    movies = await collect(ctx, moviesda, isaidub, query, args.year)
    if not movies:
        raise NoResultsError("No dubbed movies found. Try another title, year or source.")
    labels = [f"[{m.source}] {m.title}" for m in movies]
    chosen = await choose_link("Select a movie (type to filter):", movies, labels=labels)
    spec = ResolveSpec(choice_selectors=CHOICE_SELECTORS)
    media = await resolve_chain(ctx.http, ctx.scraper, ctx.cache, chosen, spec)
    return MediaRequest(url=media.url, title=chosen.title, referer=media.referer, kind="media")


def configure_parser(parser: argparse.ArgumentParser) -> None:
    add_search_args(parser)


def register(registry) -> None:
    registry.add_command(name="dubbed", aliases=(), help="Search combined dubbed catalogues",
                         configure=configure_parser, handler=run,
                         description="Search both Moviesda and Isaidub dubbed catalogues.")
    from .provider import search as search_provider
    registry.add_search_provider(
        id="dubbed", search=search_provider, supports=("query", "year"),
        year_mode="catalogue", aggregate=True,
    )
