"""YTS search result discovery and caching."""

from __future__ import annotations

from eiga_cli.api import Link
from eiga_cli.api.errors import ScrapeError


async def find_titles(ctx, url: str) -> list[Link]:
    cached = ctx.cache.load(url)
    if cached is not None:
        return cached

    page = await ctx.scraper.fetch_page(ctx.http, url)
    if page.soup is None:
        raise ScrapeError(page.url, "search page has no HTML")
    found: dict[str, Link] = {}
    for card in page.soup.select("div.card.group"):
        anchor = card.select_one("a.block[href][title]")
        if anchor is None:
            continue
        title = f"{anchor['title']}"
        found.setdefault(anchor["href"], Link(title, anchor["href"], page.url))
    movies = list(found.values())
    ctx.cache.save(url, movies)
    return movies
