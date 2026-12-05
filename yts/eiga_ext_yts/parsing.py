"""HTML and Alpine-attribute parsing for YTS pages."""

from __future__ import annotations

import copy
import html
import json
import re

from bs4 import BeautifulSoup

from .models import QUALITY_LABELS, Release


def srv_servers(text: str) -> list[dict]:
    prefix = "srvMixin(JSON.parse('"
    start = text.find(prefix)
    if start < 0:
        return []
    start += len(prefix)
    end = text.find("}]')", start)
    if end < 0:
        return []
    try:
        raw = html.unescape(text[start:end + 2])
        servers = json.loads(json.loads('"' + raw + '"'))
    except (TypeError, ValueError):
        return []
    return servers if isinstance(servers, list) else []


def alpine_json(text: str, key: str):
    match = re.search(rf"\b{re.escape(key)}:\s*JSON\.parse\('(.*?)'\)", text, re.S)
    if not match:
        return None
    try:
        return json.loads(json.loads('"' + match.group(1) + '"'))
    except (TypeError, ValueError):
        return None


def release_name(row) -> str:
    paragraph = row.select_one("p.rname")
    if paragraph is None:
        return "Release"
    clone = copy.copy(paragraph)
    for span in clone.select("span"):
        span.decompose()
    return " ".join(clone.get_text(" ", strip=True).split())


def row_size(row) -> str:
    size = row.select_one("span.rsize")
    return size.get_text(" ", strip=True) if size else ""


def row_seeds(row) -> str:
    for div in row.select("div[title]"):
        match = re.search(r"([\d,]+)[^\d]{0,40}\(seeds\)", div.get("title", ""), re.I)
        if match:
            return match.group(1)
    return ""


def seed_count(text: str) -> int:
    try:
        return int(text.replace(",", ""))
    except ValueError:
        return 0


def quality(qbox) -> str:
    for cls in qbox.get("class", []):
        if cls.startswith("qbox-"):
            return QUALITY_LABELS.get(cls, cls[5:])
    return "?"


def torrent_links(soup: BeautifulSoup, scope: str, page_url: str) -> list[Release]:
    roots = soup.select(scope) if scope else [soup]
    found: dict[str, Release] = {}
    for qbox in (q for root in roots for q in root.select("section.qbox[class*=qbox-]")):
        label_quality = quality(qbox)
        for row in qbox.select("li[data-src]"):
            magnet = row.select_one('a.magnet-link[href^="magnet:"]')
            if magnet is None:
                continue
            seeds = row_seeds(row)
            extras = " · ".join(part for part in (
                row_size(row),
                f"{seeds} seeds" if seeds else "",
            ) if part)
            label = f"[{label_quality}] {release_name(row)}"
            if extras:
                label += f"  ({extras})"
            found.setdefault(magnet["href"], Release(
                label, magnet["href"], page_url, label_quality, seed_count(seeds)))
    return list(found.values())
