"""Data models shared by the Anime extension modules."""

from __future__ import annotations

from dataclasses import dataclass

from eiga_cli.api import Link


@dataclass(frozen=True)
class Playlist(Link):
    """A YouTube playlist: one series or season on the channel."""

    channel: str = ""
    playlist_id: str = ""


@dataclass(frozen=True)
class Episode(Link):
    """One video inside a playlist, i.e. one episode."""

    index: int = 0
    video_id: str = ""
