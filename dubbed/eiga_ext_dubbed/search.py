"""Combined dubbed catalogue gathering."""

from __future__ import annotations

import asyncio

from eiga_cli.utils import normalized

from .models import TaggedLink


def validate_search(query: str | None) -> str:
    needle = normalized(query or "")
    if not needle:
        raise ValueError("Enter a movie title.")
    return needle


async def collect(ctx, moviesda, isaidub, query: str | None, year: str | None) -> list[TaggedLink]:
    results = await asyncio.gather(
        moviesda._dubbed_movies(ctx, query, year),
        isaidub.list_dubbed_for_dependency(ctx, query, year),
        return_exceptions=True,
    )
    movies: list[TaggedLink] = []
    for source, result in zip(("Moviesda", "Isaidub"), results):
        if isinstance(result, Exception):
            ctx.console.print(f"[yellow]{source} dubbed catalogue could not be loaded: {result}[/yellow]")
            continue
        for link in result:
            movies.append(TaggedLink(link.title, link.url, link.referer, source))
    return movies
