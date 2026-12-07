"""Non-interactive Moviesda search provider for core explore fan-out."""

from __future__ import annotations

from eiga_cli.api import SearchResult

from .search import list_movies


async def search(ctx, query: str | None, year: str | None) -> list[SearchResult]:
    """Return catalogue hits without prompting.

    Numeric/Tamil-first titles require a year; ``list_movies`` raises a clear
    ``ValueError`` in that case and the fan-out engine reports it per source
    instead of aborting the whole search.
    """
    movies, _junk, _root = await list_movies(ctx, query, year, False)
    return [
        SearchResult(title=link.title, url=link.url, source="Moviesda",
                     referer=link.referer)
        for link in movies
    ]
