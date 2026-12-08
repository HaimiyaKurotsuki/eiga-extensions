"""YTS settings, search-input validation and URL building."""

from __future__ import annotations

import re
from urllib.parse import quote_plus


def settings(ctx):
    s = ctx.settings
    domain = ((s.get("domains") or {}).get("site")) or "https://1moreseed.org"
    endpoints = s.get("endpoints") or {}
    search = endpoints.get("search", "/search?q={query}")
    if not isinstance(search, str) or not search.startswith("/"):
        search = "/search?q={query}"
    return domain.rstrip("/"), search


def validate_search(query: str | None, year: str | None) -> str:
    needle = " ".join((query or "").casefold().split())
    if not needle:
        raise ValueError("Enter a movie title.")
    if year and not re.fullmatch(r"(?:19|20)\d{2}", year):
        raise ValueError("Enter a four-digit release year.")
    if not year and not ("a" <= needle[0] <= "z"):
        raise ValueError("Add a release year for titles starting with a number or Tamil letter.")
    return needle


def search_url(domain: str, search_path: str, needle: str, year: str | None) -> str:
    if year and not re.search(rf"\b{re.escape(year)}\s*$", needle, re.I):
        needle = f"{needle} {year}"
    return domain + search_path.format(query=quote_plus(needle))
