"""Browser-player discovery, liveness checks and stream fallback."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from InquirerPy import inquirer
from InquirerPy.base import Choice

from eiga_cli.api import Link
from eiga_cli.api.errors import NoResultsError

from .models import StreamCandidate, StreamLink
from .parsing import srv_servers


def player_candidates(text: str, page_url: str, season: int | None = None,
                      episode: int | None = None) -> list[StreamCandidate]:
    ranked: list[tuple[tuple[int, int, int, int], StreamCandidate]] = []
    own_host = urlsplit(page_url).hostname
    for index, server in enumerate(srv_servers(text)):
        raw = server.get("t") or server.get("u") or ""
        if not isinstance(raw, str) or not raw.startswith("https://"):
            continue
        if urlsplit(raw).hostname == own_host:
            continue
        if server.get("test") is True or str(server.get("test")).lower() == "true":
            continue
        if "{season}" in raw or "{episode}" in raw:
            if season is None or episode is None:
                continue
            raw = raw.replace("{season}", str(season)).replace("{episode}", str(episode))
        if "{" in raw or "}" in raw:
            continue
        name = str(server.get("n") or "Browser player")
        ads = server.get("ads") is True or str(server.get("ads")).lower() == "true"
        rank = (1 if ads else 0,
                0 if server.get("st") == "ok" else 1,
                0 if name == "VidSrc VIP" else 1,
                index)
        ranked.append((rank, StreamCandidate(name, raw, ads)))
    ranked.sort(key=lambda item: item[0])
    return [candidate for _, candidate in ranked]


def vidsrc_api(url: str, season: int | None, episode: int | None) -> str | None:
    parts = urlsplit(url)
    if "vidsrc" not in (parts.hostname or ""):
        return None
    match = re.search(r"/(movie|tv)/(\d+)", parts.path)
    if match is None:
        return None
    kind, tmdb = match.groups()
    api = f"https://data.vidsrc.sh/api.php?type={kind}&tmdb={tmdb}"
    if kind == "tv" and season is not None and episode is not None:
        api += f"&season={season}&episode={episode}"
    return api


async def vidsrc_dead(ctx, candidate: StreamCandidate, season: int | None,
                      episode: int | None) -> bool:
    api = vidsrc_api(candidate.url, season, episode)
    if api is None:
        return False
    try:
        response = await ctx.http.get(api)
        if not response.is_success:
            return False
        data = response.json()
    except Exception:
        return False
    status = data.get("status_code") if isinstance(data, dict) else None
    return status is not None and str(status) != "200"


def stream_link(candidate: StreamCandidate, page_url: str,
                fallbacks: tuple[str, ...] = ()) -> StreamLink:
    return StreamLink(candidate.name, candidate.url, page_url, fallbacks)


async def choose_stream() -> str:
    try:
        return await inquirer.select(
            message="How do you want to play this?",
            choices=[Choice(value="web", name="Play via web stream (browser player)"),
                     Choice(value="magnet", name="Play via magnet/torrent")],
            default="web",
        ).execute_async()
    except (KeyboardInterrupt, EOFError) as exc:
        from eiga_cli.api import SelectionCancelled

        raise SelectionCancelled("Playback cancelled.") from exc


async def stream_fallback(ctx, soup, page_url: str, packs: list | None = None,
                          season: int | None = None, episode: int | None = None,
                          *, choose_link, console) -> list[Link]:
    packs = packs or []
    candidates = player_candidates(str(soup), page_url, season, episode)
    clean = [candidate for candidate in candidates if not candidate.ads]
    working: list[StreamCandidate] = []
    for candidate in clean:
        if not await vidsrc_dead(ctx, candidate, season, episode):
            working.append(candidate)
    if working:
        extras = tuple(item.url for item in working[1:])
        return [stream_link(working[0], page_url, extras)]

    console.print("[yellow]No working ad-free stream was found.[/yellow]")
    ads = [candidate for candidate in candidates if candidate.ads]
    if not packs and not ads:
        raise NoResultsError("No playable stream is available for this title.")
    if packs and not ads:
        return packs

    choices = []
    if packs:
        choices.append(Choice(value="packs", name="Use a season/whole-show pack magnet"))
    choices.append(Choice(value="ads", name="Try other servers (may contain ads)"))
    choices.append(Choice(value="cancel", name="Cancel"))
    try:
        action = await inquirer.select(
            message="Which option do you want?",
            choices=choices,
            default="cancel",
        ).execute_async()
    except (KeyboardInterrupt, EOFError) as exc:
        from eiga_cli.api import SelectionCancelled

        raise SelectionCancelled("Playback cancelled.") from exc
    if action == "packs" and packs:
        return packs
    if action == "ads":
        links = [stream_link(candidate, page_url, tuple(item.url for item in ads[index + 1:]))
                 for index, candidate in enumerate(ads)]
        return [await choose_link("Choose another server (may contain ads):", links)]
    raise NoResultsError("No playable stream was selected.")
