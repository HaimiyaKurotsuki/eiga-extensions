import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from regression_support import html, make_context, site_settings

import eiga_ext_isaidub as isaidub
from eiga_cli.api import Link


DOMAIN = "https://isaidub.test"


class IsaidubRegressionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.cache_dir = Path(self.temporary.name) / "cache"

    def tearDown(self):
        self.temporary.cleanup()

    def test_search_validation_rejects_missing_query_bad_year_and_ambiguous_letter(self):
        self.assertEqual("avatar", isaidub._validate_search("  Avatar ", "2009"))
        with self.assertRaisesRegex(ValueError, "Enter a movie title"):
            isaidub._validate_search(None, None)
        with self.assertRaisesRegex(ValueError, "four-digit"):
            isaidub._validate_search("avatar", "09")
        with self.assertRaisesRegex(ValueError, "Add a release year"):
            isaidub._validate_search("2012", None)

    async def test_dubbed_mode_without_query_lists_dubbed_endpoint(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            if request.url.path == "/":
                return html('<a href="/tamil-atoz-dubbed-movies/">A-Z</a>')
            return html('<div class="f"><a href="/movie/">Dubbed Movie</a></div>')

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            movies, _junk = await isaidub._list_dubbed(ctx, None, None)

        self.assertEqual(["https://isaidub.test/movie/"], [movie.url for movie in movies])
        self.assertIn("https://isaidub.test/tamil-dubbed-movies/", calls)

    async def test_dubbed_letter_search_uses_letter_path_and_filters(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            if request.url.path == "/":
                return html('<a href="/tamil-atoz-dubbed-movies/">A-Z</a>')
            if request.url.path == "/tamil-atoz-dubbed-movies/v":
                return html('<div class="f"><a href="/virus/">Virus (1999)</a>'
                            '<a href="/other/">Other (1999)</a></div>')
            raise AssertionError(f"unexpected URL: {request.url}")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            movies, _junk = await isaidub._list_dubbed(ctx, "virus", None)

        self.assertEqual(["https://isaidub.test/virus/"], [movie.url for movie in movies])
        self.assertIn("https://isaidub.test/tamil-atoz-dubbed-movies/v", calls)

    async def test_dubbed_year_search_uses_year_path(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            if request.url.path == "/":
                return html('<a href="/tamil-atoz-dubbed-movies/">A-Z</a>')
            if request.url.path == "/tamil-2009-dubbed-movies/":
                return html('<div class="f"><a href="/avatar/">Avatar (2009)</a></div>')
            raise AssertionError(f"unexpected URL: {request.url}")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            movies, _junk = await isaidub._list_dubbed(ctx, "avatar", "2009")

        self.assertEqual(["https://isaidub.test/avatar/"], [movie.url for movie in movies])
        self.assertIn("https://isaidub.test/tamil-2009-dubbed-movies/", calls)

    async def test_english_search_follows_catalogue_host_and_verifies_year(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            if request.url.host == "isaidub.test":
                return html('<a href="https://catalogue.example/movie/hollywood-movies-in-english/">'
                            'English Movies</a>')
            if request.url.query:
                return html('<div class="f"><a href="/avatar-2009-hd/">Avatar (2009) HD</a></div>')
            return html('<div class="f"><a href="/avatar-2022/">Avatar (2022)</a>'
                        '<a href="/avatar-2009/">Avatar (2009)</a></div>'
                        '<div class="pagination"><a href="?page=2">2</a></div>')

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            movies, _junk = await isaidub._list_english(ctx, "avatar", "2009")

        self.assertEqual(["https://catalogue.example/avatar-2009/",
                          "https://catalogue.example/avatar-2009-hd/"],
                         [movie.url for movie in movies])
        self.assertIn("https://catalogue.example/movie/hollywood-movies-in-english/", calls)
        self.assertIn("https://catalogue.example/movie/hollywood-movies-in-english/?page=2", calls)

    async def test_english_catalogue_path_comes_from_settings(self):
        calls = []
        settings = site_settings(DOMAIN, {"english_movies": "/english/hollywood/"})

        def handler(request):
            calls.append(str(request.url))
            if request.url.path == "/":
                return html("<html></html>")
            return html('<div class="f"><a href="/avatar/">Avatar</a></div>')

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, settings, self.cache_dir)
            movies, _junk = await isaidub._list_english(ctx, "avatar", None)

        self.assertIn("https://isaidub.test/english/hollywood/", calls)
        self.assertEqual(["https://isaidub.test/avatar/"], [movie.url for movie in movies])

    async def test_english_search_rejects_missing_query_before_network(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            return html("<html></html>")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            with self.assertRaisesRegex(ValueError, "Enter a movie title"):
                await isaidub._list_english(ctx, None, None)
            with self.assertRaisesRegex(ValueError, "four-digit"):
                await isaidub._list_english(ctx, "avatar", "9")

        self.assertEqual([], calls)

    async def test_run_defaults_to_dubbed_mode(self):
        ctx_args = type("Args", (), {"search": ["virus"], "year": None,
                                     "english": False, "dubbed": True})()
        movie = Link("Virus", "https://isaidub.test/virus/")
        resolved = Link("Virus 720p", "https://cdn.example/virus.mp4", movie.url)
        ctx = type("Ctx", (), {"http": object(), "scraper": object(), "cache": object()})()
        with patch.object(isaidub, "_list_dubbed", AsyncMock(return_value=([movie], []))) as dubbed, \
             patch.object(isaidub, "_list_english", AsyncMock()) as english, \
             patch.object(isaidub, "choose_link", AsyncMock(return_value=movie)), \
             patch.object(isaidub, "resolve_chain", AsyncMock(return_value=resolved)):
            request = await isaidub.run(ctx, ctx_args)

        dubbed.assert_awaited_once()
        english.assert_not_awaited()
        self.assertEqual("https://cdn.example/virus.mp4", request.url)
        self.assertEqual("Virus", request.title)


if __name__ == "__main__":
    unittest.main()
