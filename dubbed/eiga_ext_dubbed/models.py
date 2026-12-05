"""Shared models for the combined dubbed extension."""

from __future__ import annotations

from dataclasses import dataclass

from eiga_cli.api import Link


@dataclass(frozen=True)
class TaggedLink(Link):
    source: str = ""
