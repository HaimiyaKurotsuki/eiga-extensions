"""Isaidub dubbed and English catalogue search."""

from __future__ import annotations

import re

from eiga_cli.api import ChoiceSelectors, CrawlSpec, collect_catalogue
from eiga_cli.api.errors import ScrapeError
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


async def list_dubbed(ctx, query: str | None, year: str | None):
    domain, endpoints, junk = settings(ctx)
    root = await catalogue_root(
        ctx, domain + "/", endpoint(endpoints, "atoz_dubbed", "/tamil-atoz-dubbed-movies/"))
    if query:
        needle = validate_search(query, year)
        path = (endpoint(endpoints, "by_year_dubbed", "/tamil-{year}-dubbed-movies/", year=year)
                if year else endpoint(endpoints, "by_letter_dubbed",
                                     "/tamil-atoz-dubbed-movies/{first}", first=needle[0]))
    else:
        path = endpoint(endpoints, "dubbed_movies", "/tamil-dubbed-movies/")
    start = secure_url(root, path)
    if start is None:
        raise ScrapeError(root, "invalid dubbed catalogue path")
    movies = await collect_catalogue(ctx.http, ctx.scraper, ctx.cache, start, query,
                                     _crawl_spec(ctx, junk), referer=root)
    return movies, junk


async def list_english(ctx, query: str | None, year: str | None):
    domain, endpoints, junk = settings(ctx)
    validate_search(query, year)
    path = endpoint(endpoints, "english_movies", "/movie/hollywood-movies-in-english/")
    root = await catalogue_root(ctx, domain + "/", path)
    start = secure_url(root, path)
    if start is None:
        raise ScrapeError(root, "invalid English catalogue path")
    movies = await collect_catalogue(ctx.http, ctx.scraper, ctx.cache, start, query,
                                     _crawl_spec(ctx, junk), referer=root)
    if year:
        pattern = re.compile(rf"(?<!\d){re.escape(year)}(?!\d)")
        movies = [link for link in movies if pattern.search(link.title)]
    return movies, junk
