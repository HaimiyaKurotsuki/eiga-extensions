"""Non-interactive YTS search provider for core explore fan-out."""

from __future__ import annotations

from eiga_cli.api import MediaRequest, SearchResult
from eiga_cli.api.errors import NoResultsError, ScrapeError

from . import (_alpine_json, _choose_release, _choose_stream, _player_candidates,
               _series_releases, _stream_fallback, _torrent_links, console)
from .search import find_titles
from .settings import search_url, settings, validate_search
from .models import StreamLink


async def search(ctx, query: str | None, year: str | None) -> list[SearchResult]:
    """Return result-page hits without prompting.

    Validation errors (for example a numeric title with no year) propagate to
    the fan-out engine, which records them as a per-source error.
    """
    domain, search_path = settings(ctx)
    needle = validate_search(query, year)
    start = search_url(domain, search_path, needle, year)
    movies = await find_titles(ctx, start)
    return [
        SearchResult(title=link.title, url=link.url, source="YTS", referer=link.referer)
        for link in movies
    ]


async def resolve(ctx, result: SearchResult) -> MediaRequest | None:
    """Reuse the existing release/stream flow for a picked result."""
    download = bool(getattr(ctx, "download", True))
    domain, _search_path = settings(ctx)
    page = await ctx.scraper.fetch_page(ctx.http, result.url, result.referer)
    if page.soup is None:
        raise ScrapeError(page.url, "detail page has no HTML")
    text = str(page.soup)

    if _alpine_json(text, "seasons") is not None:
        releases = await _series_releases(ctx, domain, page, text, download)
    else:
        releases = _torrent_links(page.soup, "#torrents", page.url)
        if not releases:
            console.print("[yellow]\\[watch only] No download available; opening Web stream.[/yellow]")
            releases = await _stream_fallback(ctx, page.soup, page.url)
        elif (not download and _player_candidates(text, page.url)
              and await _choose_stream() == "web"):
            try:
                releases = await _stream_fallback(ctx, page.soup, page.url)
            except NoResultsError as exc:
                console.print(f"[yellow]{exc} Offering the torrent instead.[/yellow]")
    if not releases:
        raise NoResultsError("No download or stream option found on that page.")

    selected = await _choose_release(releases)
    kind = "stream" if isinstance(selected, StreamLink) else "media"
    if kind == "stream":
        console.print("[yellow]This opens a stream page in the player, not a torrent download.[/yellow]")
    fallbacks = selected.fallbacks if kind == "stream" else ()
    return MediaRequest(selected.url, result.title or selected.title,
                        selected.referer or page.url, kind, fallbacks)
