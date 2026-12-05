"""YTS series, season and episode flow."""

from __future__ import annotations

import re

from InquirerPy import inquirer
from InquirerPy.base import Choice

from eiga_cli.api import Link
from eiga_cli.api.errors import NoResultsError, ScrapeError

from .models import Episode, Release
from .parsing import torrent_links as _torrent_links


def pack_releases(soup, page_url: str) -> list[Release]:
    return _torrent_links(soup, "#episodes div.fold[id]", page_url)


async def series_releases(ctx, domain: str, page, text: str, download: bool = True, *,
                          alpine_json, choose_link, choose_stream,
                          torrent_links, stream_fallback, console) -> list[Link]:
    packs = pack_releases(page.soup, page.url)
    mode = await inquirer.select(
        message="This is a series. What do you want?",
        choices=[Choice(value="packs", name="Season / whole-show packs"),
                 Choice(value="episodes", name="Individual episodes")],
    ).execute_async()
    if mode == "packs":
        if not packs:
            raise NoResultsError("No season or whole-show packs found for this series.")
        return packs

    sid = re.search(r"\bsid:\s*(\d+)", text)
    seasons = alpine_json(text, "seasons") or []
    if not sid or not seasons:
        raise NoResultsError("Could not read the season list for this series.")
    current = re.search(r"\bss:\s*(\d+)", text)
    embedded = alpine_json(text, "eps")

    episodes: list[Link] = []
    for number, name in seasons:
        strip = embedded if int(number) == (int(current.group(1)) if current else None) else None
        if strip is None:
            url = f"{domain}/ajax/series/{sid.group(1)}/season/{number}/strip"
            response = await ctx.http.get(url, headers={"Accept": "application/json"})
            if response.is_success:
                try:
                    strip = response.json()
                except ValueError:
                    strip = None
        for item in strip or []:
            episode_no = item.get("e")
            title = item.get("n") or f"Episode {episode_no}"
            has_file = bool(item.get("f"))
            available = bool(item.get("a", True))
            label = f"S{int(number):02d}E{int(episode_no):02d} · {title}"
            if not has_file and available:
                label += " [watch only]"
            episodes.append(Episode(label, item.get("u", ""), page.url,
                                    has_file, available))
    if not episodes:
        raise NoResultsError("No episodes found for this series.")
    chosen = await choose_link("Choose an episode:", episodes)
    if not chosen.url:
        raise NoResultsError("That episode has no page link.")
    if not getattr(chosen, "available", True):
        if not packs:
            raise NoResultsError("That episode is not available and no pack magnets were found.")
        console.print("[yellow]That episode is not available for streaming; offering pack magnets.[/yellow]")
        return packs

    episode_page = await ctx.scraper.fetch_page(ctx.http, chosen.url, page.url)
    if episode_page.soup is None:
        raise ScrapeError(episode_page.url, "episode page has no HTML")
    episode_text = str(episode_page.soup)
    cs = re.search(r"\bcs:\s*(\d+)", episode_text)
    ce = re.search(r"\bce:\s*(\d+)", episode_text)
    season = int(cs.group(1)) if cs else None
    episode_no = int(ce.group(1)) if ce else None

    if (getattr(chosen, "has_file", False) and not download
            and await choose_stream() == "web"):
        return await stream_fallback(
            ctx, episode_page.soup, episode_page.url, packs=packs,
            season=season, episode=episode_no)

    releases = torrent_links(episode_page.soup, "#torrents", episode_page.url)
    if not releases:
        console.print("[yellow]\\[watch only] No download available; opening Web stream.[/yellow]")
        return await stream_fallback(
            ctx, episode_page.soup, episode_page.url, packs=packs,
            season=season, episode=episode_no)
    return releases
