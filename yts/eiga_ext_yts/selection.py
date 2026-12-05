"""Release grouping and selection prompts."""

from __future__ import annotations

from InquirerPy import inquirer
from InquirerPy.base import Choice

from eiga_cli.api import Link

from .models import Release


def group_releases(releases: list[Link]) -> dict[str, list[Link]]:
    groups: dict[str, list[Link]] = {}
    for release in releases:
        quality = release.quality if isinstance(release, Release) else "Stream"
        groups.setdefault(quality, []).append(release)
    for items in groups.values():
        items.sort(key=lambda item: getattr(item, "seeds", 0), reverse=True)
    return groups


async def choose_release(releases: list[Link], *, choose_link) -> Link:
    if len(releases) <= 1:
        return releases[0]
    groups = group_releases(releases)
    if len(groups) > 1:
        choice = await inquirer.select(
            message="Choose a quality:",
            choices=[Choice(value=quality, name=f"{quality} ({len(items)})")
                     for quality, items in groups.items()]
                    + [Choice(value="", name=f"All qualities ({len(releases)})")],
        ).execute_async()
        releases = groups.get(choice, releases)
    return await choose_link("Choose a release:", releases)
