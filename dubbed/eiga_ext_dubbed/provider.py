"""Non-interactive aggregate search provider (skipped by global fan-out)."""

from __future__ import annotations

from eiga_cli.api import SearchResult
from eiga_cli.api.errors import NoResultsError

from .search import collect


async def search(ctx, query: str | None, year: str | None) -> list[SearchResult]:
    moviesda = ctx.extensions.get("moviesda")
    isaidub = ctx.extensions.get("isaidub")
    if moviesda is None or isaidub is None:
        raise NoResultsError("This extension requires its source extensions to be loaded.")
    movies = await collect(ctx, moviesda, isaidub, query, year)
    return [
        SearchResult(title=movie.title, url=movie.url, source=movie.source,
                     referer=movie.referer)
        for movie in movies
    ]
