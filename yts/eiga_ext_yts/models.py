"""Data models shared by the YTS extension modules."""

from __future__ import annotations

from dataclasses import dataclass

from eiga_cli.api import Link

QUALITY_LABELS = {"qbox-4k": "2160p", "qbox-1080": "1080p", "qbox-720": "720p"}


@dataclass(frozen=True)
class Release(Link):
    quality: str = ""
    seeds: int = 0


@dataclass(frozen=True)
class Episode(Link):
    has_file: bool = False
    available: bool = True


@dataclass(frozen=True)
class StreamCandidate:
    name: str
    url: str
    ads: bool


@dataclass(frozen=True)
class StreamLink(Link):
    fallbacks: tuple[str, ...] = ()
