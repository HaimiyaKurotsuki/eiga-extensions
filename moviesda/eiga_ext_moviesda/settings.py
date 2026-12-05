"""Moviesda domain, endpoint and catalogue-root helpers."""

from __future__ import annotations

from urllib.parse import urlsplit


def settings(ctx):
    s = ctx.settings
    domain = ((s.get("domains") or {}).get("site")) or "https://moviesda36.com"
    endpoints = s.get("endpoints") or {}
    return domain.rstrip("/"), endpoints, list(s.get("junk_titles") or [])


def endpoint(endpoints: dict, name: str, default: str, **values: str) -> str:
    template = endpoints.get(name, default)
    if not isinstance(template, str) or not template.startswith("/"):
        template = default
    try:
        return template.format(**values)
    except Exception:
        return template


async def catalogue_root(ctx, home_url: str, category: str) -> str:
    page = await ctx.scraper.fetch_page(ctx.http, home_url)
    for link in ctx.scraper.links(page, "a[href]"):
        if urlsplit(link.url).path == category:
            return link.url
    return page.url
