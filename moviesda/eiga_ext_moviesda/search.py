"""Moviesda catalogue search and validation."""

from __future__ import annotations

import re

from eiga_cli.api import ChoiceSelectors, CrawlSpec, collect_catalogue
from eiga_cli.api.errors import ScrapeError
from eiga_cli.api.source import LatestSelectors
from eiga_cli.utils import normalized, secure_url

from .settings import catalogue_root, endpoint, settings

# Source-specific selectors kept in the extension (core stays source-neutral).
ENTRY_SELECTOR = ".f a[href], .folder a[href]"
PAGINATION_SELECTOR = ".pagination a[href], .pagecontent a[href], a[rel=next]"
CHOICE_SELECTORS = ChoiceSelectors(
    downloads=".dlink a[href], a.coral[href]",
    entries=ENTRY_SELECTOR,
    watch_title_pattern=r"watch|play online",
)
LATEST_SELECTORS = LatestSelectors(
    card="div.latest",
    title="strong",
    link="a.green, a",
    link_text="Download Now",
)


def _crawl_spec(ctx, junk):
    """Build a CrawlSpec that works with older and newer core API versions."""
    from dataclasses import fields

    supported = {f.name for f in fields(CrawlSpec)}
    config = getattr(ctx, "config", None)
    kwargs = {
        "junk_titles": junk,
        "entry_selector": ENTRY_SELECTOR,
        "pagination_selector": PAGINATION_SELECTOR,
    }
    if "match_mode" in supported:
        kwargs["match_mode"] = getattr(config, "search_match_mode", "smart")
    if "concurrency" in supported:
        kwargs["concurrency"] = getattr(config, "search_crawl_concurrency", 4)
    return CrawlSpec(**{k: v for k, v in kwargs.items() if k in supported})


def validate_search(query: str | None, year: str | None) -> str:
    needle = normalized(query or "")
    if not needle:
        raise ValueError("Enter a movie title.")
    if year and not re.fullmatch(r"(?:19|20)\d{2}", year):
        raise ValueError("Enter a four-digit release year.")
    if not year and not ("a" <= needle[0] <= "z"):
        raise ValueError("Add a release year for titles starting with a number or Tamil letter.")
    return needle


async def list_movies(ctx, query: str | None, year: str | None, latest: bool):
    domain, endpoints, junk = settings(ctx)
    home = domain + endpoint(endpoints, "home", "/home.html")
    if latest:
        page = await ctx.scraper.fetch_page(ctx.http, home)
        return ctx.scraper.latest(page, LATEST_SELECTORS), junk, home
    needle = validate_search(query, year)
    atoz = endpoint(endpoints, "atoz", "/tamil-atoz-movies/")
    root = await catalogue_root(ctx, home, atoz)
    path = (endpoint(endpoints, "by_year", "/tamil-{year}-movies/", year=year)
            if year else endpoint(endpoints, "by_letter", "/tamil-movies/{first}/", first=needle[0]))
    start = secure_url(root, path)
    if start is None:
        raise ScrapeError(root, "invalid catalogue path")
    movies = await collect_catalogue(ctx.http, ctx.scraper, ctx.cache, start, query,
                                     _crawl_spec(ctx, junk), referer=root)
    return movies, junk, root


async def dubbed_movies(ctx, query: str | None, year: str | None):
    """Dubbed catalogue used by the combined ``dubbed`` extension."""
    domain, endpoints, junk = settings(ctx)
    validate_search(query, year)
    home = domain + endpoint(endpoints, "home", "/home.html")
    atoz = endpoint(endpoints, "atoz", "/tamil-atoz-movies/")
    root = await catalogue_root(ctx, home, atoz)
    start = secure_url(root, endpoint(endpoints, "dubbed_movies", "/tamil-dubbed-movies/"))
    if start is None:
        raise ScrapeError(root, "invalid dubbed catalogue path")
    return await collect_catalogue(ctx.http, ctx.scraper, ctx.cache, start, query,
                                   _crawl_spec(ctx, junk), referer=root)
