import argparse
import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
for directory in [ROOT / "moviesda", ROOT / "isaidub", ROOT / "dubbed", ROOT / "yts",
                  ROOT / "anime"]:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from eiga_cli.api import Link, MediaRequest, SearchResult

import eiga_ext_anime as anime
import eiga_ext_dubbed as dubbed
import eiga_ext_isaidub as isaidub
import eiga_ext_moviesda as moviesda
import eiga_ext_yts as yts
from eiga_ext_dubbed.models import TaggedLink
from eiga_ext_yts.models import Release


def run(coro):
    return asyncio.run(coro)


def registry_mock():
    registry = Mock()
    registry.add_command = Mock()
    registry.add_search_provider = Mock()
    return registry


class ProviderRegistrationTests(unittest.TestCase):
    def test_yts_registers_search_and_resolve(self):
        registry = registry_mock()
        yts.register(registry)
        kwargs = registry.add_search_provider.call_args.kwargs
        self.assertEqual(kwargs["id"], "yts")
        self.assertEqual(kwargs["supports"], ("query", "year"))
        self.assertEqual(kwargs["year_mode"], "text")
        self.assertTrue(callable(kwargs["resolve"]))

    def test_moviesda_declares_catalogue_year_mode(self):
        registry = registry_mock()
        moviesda.register(registry)
        kwargs = registry.add_search_provider.call_args.kwargs
        self.assertEqual(kwargs["id"], "moviesda")
        self.assertEqual(kwargs["year_mode"], "catalogue")
        self.assertTrue(callable(kwargs.get("resolve")))

    def test_isaidub_declares_dubbed_default(self):
        registry = registry_mock()
        isaidub.register(registry)
        kwargs = registry.add_search_provider.call_args.kwargs
        self.assertEqual(kwargs["id"], "isaidub")
        self.assertEqual(kwargs["defaults"], {"mode": "dubbed"})
        self.assertTrue(callable(kwargs.get("resolve")))

    def test_dubbed_is_aggregate(self):
        registry = registry_mock()
        dubbed.register(registry)
        kwargs = registry.add_search_provider.call_args.kwargs
        self.assertEqual(kwargs["id"], "dubbed")
        self.assertTrue(kwargs["aggregate"])

    def test_anime_registers_search_and_resolve(self):
        registry = registry_mock()
        anime.register(registry)
        kwargs = registry.add_search_provider.call_args.kwargs
        self.assertEqual(kwargs["id"], "anime")
        self.assertEqual(kwargs["supports"], ("query", "year"))
        self.assertEqual(kwargs["year_mode"], "text")
        self.assertTrue(callable(kwargs["resolve"]))
        command = registry.add_command.call_args.kwargs
        self.assertEqual(command["name"], "anime")
        self.assertEqual(command["aliases"], ("ani",))


class YtsProviderTests(unittest.TestCase):
    def test_search_returns_results_without_prompting(self):
        ctx = Mock()
        ctx.settings = {"domains": {"site": "https://yts.example"},
                        "endpoints": {"search": "/search?q={query}"}}
        from eiga_ext_yts import provider
        with patch.object(provider, "find_titles",
                          AsyncMock(return_value=[Link("Spider Man", "https://yts.example/m",
                                                       "https://yts.example/search")])):
            results = run(provider.search(ctx, "spider", "2002"))
        self.assertEqual(len(results), 1)
        self.assertIsInstance(results[0], SearchResult)
        self.assertEqual(results[0].source, "YTS")
        self.assertEqual(results[0].url, "https://yts.example/m")

    def test_search_year_validation_error_propagates_to_fan_out(self):
        ctx = Mock()
        ctx.settings = {}
        from eiga_ext_yts import provider
        with self.assertRaises(ValueError):
            run(provider.search(ctx, "123 movie", None))

    def test_resolve_reuses_release_flow(self):
        ctx = Mock()
        ctx.download = True
        ctx.settings = {"domains": {"site": "https://yts.example"},
                        "endpoints": {"search": "/search?q={query}"}}
        page = Mock()
        page.soup = Mock()
        page.url = "https://yts.example/m"
        release = Release("[1080p] Spider Man", "magnet:?xt=urn:btih:abc",
                          "https://yts.example/m", "1080p", 10)
        from eiga_ext_yts import provider
        with patch.object(ctx.scraper, "fetch_page", AsyncMock(return_value=page)), \
             patch.object(provider, "_alpine_json", return_value=None), \
             patch.object(provider, "_torrent_links", return_value=[release]), \
             patch.object(provider, "_choose_release", AsyncMock(return_value=release)):
            request = run(provider.resolve(ctx, SearchResult(
                "Spider Man", "https://yts.example/m", "YTS", "https://yts.example/")))
        self.assertIsInstance(request, MediaRequest)
        self.assertEqual(request.url, "magnet:?xt=urn:btih:abc")
        self.assertEqual(request.kind, "media")


class CatalogueProviderTests(unittest.TestCase):
    def test_moviesda_search(self):
        ctx = Mock()
        from eiga_ext_moviesda import provider
        with patch.object(provider, "list_movies",
                          AsyncMock(return_value=([Link("Leo", "https://m.example/leo")], [], "root"))):
            results = run(provider.search(ctx, "leo", "2023"))
        self.assertEqual(results[0].source, "Moviesda")
        self.assertEqual(results[0].title, "Leo")

    def test_moviesda_year_required_is_a_per_source_error(self):
        ctx = Mock()
        from eiga_ext_moviesda import provider
        with patch.object(provider, "list_movies",
                          AsyncMock(side_effect=ValueError("Add a release year"))):
            with self.assertRaises(ValueError):
                run(provider.search(ctx, "123 movie", None))

    def test_isaidub_defaults_to_dubbed(self):
        ctx = Mock()
        ctx.settings = {}
        from eiga_ext_isaidub import provider
        dubbed_mock = AsyncMock(return_value=([Link("Avatar", "https://i.example/a")], []))
        english_mock = AsyncMock(return_value=([], []))
        with patch.object(provider, "list_dubbed", dubbed_mock), \
             patch.object(provider, "list_english", english_mock):
            results = run(provider.search(ctx, "avatar", None))
        dubbed_mock.assert_awaited_once()
        english_mock.assert_not_called()
        self.assertEqual(results[0].source, "Isaidub")

    def test_isaidub_english_mode_switch(self):
        ctx = Mock()
        ctx.settings = {"mode": "english"}
        from eiga_ext_isaidub import provider
        dubbed_mock = AsyncMock(return_value=([], []))
        english_mock = AsyncMock(return_value=([Link("Avatar", "https://i.example/a")], []))
        with patch.object(provider, "list_dubbed", dubbed_mock), \
             patch.object(provider, "list_english", english_mock):
            results = run(provider.search(ctx, "avatar", "2009"))
        english_mock.assert_awaited_once()
        dubbed_mock.assert_not_called()
        self.assertEqual(results[0].title, "Avatar")

    def test_dubbed_search_tags_sources(self):
        ctx = Mock()
        modules = {"moviesda": Mock(), "isaidub": Mock()}
        ctx.extensions.get.side_effect = modules.get
        from eiga_ext_dubbed import provider
        tagged = [TaggedLink("Avatar", "https://i.example/a", "", "Isaidub")]
        with patch.object(provider, "collect", AsyncMock(return_value=tagged)):
            results = run(provider.search(ctx, "avatar", None))
        self.assertEqual(results[0].source, "Isaidub")


if __name__ == "__main__":
    unittest.main()
