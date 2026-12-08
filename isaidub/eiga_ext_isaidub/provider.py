"""Isaidub search/resolve provider for core global search."""

from __future__ import annotations

from eiga_cli.api import ChoiceSelectors, Link, MediaRequest, ResolveSpec, SearchResult, resolve_chain

from .search import CHOICE_SELECTORS, list_dubbed, list_english


def _spec(junk) -> ResolveSpec:
    return ResolveSpec(choice_selectors=ChoiceSelectors(
        downloads=CHOICE_SELECTORS.downloads,
        entries=CHOICE_SELECTORS.entries,
        generic_links=CHOICE_SELECTORS.generic_links,
        junk_titles=junk,
        watch_title_pattern=CHOICE_SELECTORS.watch_title_pattern,
    ))


async def search(ctx, query: str | None, year: str | None) -> list[SearchResult]:
    """Return catalogue hits without prompting."""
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


async def resolve(ctx, result: SearchResult) -> MediaRequest:
    """Resolve a selected global-search result using Isaidub selectors."""
    junk = list(ctx.settings.get("junk_titles") or [])
    link = Link(title=result.title, url=result.url, referer=result.referer)
    media = await resolve_chain(ctx.http, ctx.scraper, ctx.cache, link, _spec(junk))
    return MediaRequest(url=media.url, title=result.title, referer=media.referer, kind="media")
