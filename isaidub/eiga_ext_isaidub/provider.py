"""Non-interactive Isaidub search provider for core explore fan-out."""

from __future__ import annotations

from eiga_cli.api import SearchResult

from .search import list_dubbed, list_english


async def search(ctx, query: str | None, year: str | None) -> list[SearchResult]:
    """Return catalogue hits without prompting.

    The default mode is declared with the provider's ``defaults`` (``mode:
    dubbed``); core never branches on a source name. An operator can switch to
    the English catalogue via ``extensions.isaidub.mode = "english"``.
    """
    mode = str(ctx.settings.get("mode", "dubbed")).casefold()
    if mode == "english":
        movies, _junk = await list_english(ctx, query, year)
    else:
        movies, _junk = await list_dubbed(ctx, query, year)
    return [
        SearchResult(title=link.title, url=link.url, source="Isaidub",
                     referer=link.referer)
        for link in movies
    ]
