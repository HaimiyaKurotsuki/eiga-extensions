import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from regression_support import html, make_context, media, site_settings

import eiga_ext_moviesda as moviesda
from eiga_cli.api.errors import ScrapeError


DOMAIN = "https://moviesda.test"


class MoviesdaRegressionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.cache_dir = Path(self.temporary.name) / "cache"

    def tearDown(self):
        self.temporary.cleanup()

    def test_search_validation_rejects_missing_query_bad_year_and_ambiguous_letter(self):
        self.assertEqual("leo", moviesda._validate_search("  Leo  ", "2023"))
        with self.assertRaisesRegex(ValueError, "Enter a movie title"):
            moviesda._validate_search(None, None)
        with self.assertRaisesRegex(ValueError, "four-digit"):
            moviesda._validate_search("leo", "23")
        with self.assertRaisesRegex(ValueError, "Add a release year"):
            moviesda._validate_search("1917", None)

    async def test_year_search_uses_year_catalogue_and_filters_by_title(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            if request.url.path == "/home.html":
                return html('<a href="/tamil-atoz-movies/">A-Z</a>')
            if request.url.path == "/tamil-2023-movies/":
                return html('<div class="f"><a href="/leo/">Leo (2023)</a>'
                            '<a href="/other/">Other (2023)</a></div>')
            raise AssertionError(f"unexpected URL: {request.url}")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            result = await moviesda._list_movies(ctx, "Leo", "2023", False)

        movies, junk, root = result
        self.assertEqual(["https://moviesda.test/leo/"], [movie.url for movie in movies])
        self.assertEqual([], junk)
        self.assertEqual("https://moviesda.test/tamil-atoz-movies/", root)
        self.assertIn("https://moviesda.test/tamil-2023-movies/", calls)

    async def test_letter_search_uses_atoz_letter_path(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            if request.url.path == "/home.html":
                return html('<a href="/tamil-atoz-movies/">A-Z</a>')
            if request.url.path == "/tamil-movies/l/":
                return html('<div class="f"><a href="/leo/">Leo</a></div>')
            raise AssertionError(f"unexpected URL: {request.url}")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            movies, _junk, _root = await moviesda._list_movies(ctx, "Leo", None, False)

        self.assertEqual(["https://moviesda.test/leo/"], [movie.url for movie in movies])
        self.assertIn("https://moviesda.test/tamil-movies/l/", calls)

    async def test_latest_listing_reads_home_endpoint_only(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            return html("""
                <div class="latest"><strong>New Release</strong>
                  <a class="green" href="/new-release/">Download Now</a></div>
            """)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            movies, _junk, root = await moviesda._list_movies(ctx, None, None, latest=True)

        self.assertEqual(["New Release"], [movie.title for movie in movies])
        self.assertEqual("https://moviesda.test/new-release/", movies[0].url)
        self.assertEqual("https://moviesda.test/home.html", root)
        self.assertEqual(["https://moviesda.test/home.html"], calls)

    async def test_catalogue_crawl_follows_pagination_and_reuses_complete_cache(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            if request.url.path == "/home.html":
                return html('<a href="/tamil-atoz-movies/">A-Z</a>')
            if request.url.path == "/tamil-2023-movies/" and not request.url.query:
                return html('<div class="f"><a href="/leo/">Leo (2023)</a></div>'
                            '<div class="pagination"><a href="?page=2">2</a></div>')
            if request.url.path == "/tamil-2023-movies/" and request.url.query:
                return html('<div class="f"><a href="/leo-2/">Leo Part 2 (2023)</a></div>')
            raise AssertionError(f"unexpected URL: {request.url}")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            first, _junk, _root = await moviesda._list_movies(ctx, "Leo", "2023", False)
            second, _junk, _root = await moviesda._list_movies(ctx, "Leo", "2023", False)

        self.assertEqual(["https://moviesda.test/leo/", "https://moviesda.test/leo-2/"],
                         [movie.url for movie in first])
        self.assertEqual([movie.url for movie in first], [movie.url for movie in second])
        self.assertIn("https://moviesda.test/tamil-2023-movies/?page=2", calls)
        self.assertEqual(1, calls.count("https://moviesda.test/tamil-2023-movies/?page=2"))
        self.assertEqual(1, calls.count("https://moviesda.test/tamil-2023-movies/"))

    async def test_first_catalogue_page_failure_propagates(self):
        def handler(request):
            if request.url.path == "/home.html":
                return html('<a href="/tamil-atoz-movies/">A-Z</a>')
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            with self.assertRaises(ScrapeError):
                await moviesda._list_movies(ctx, "Leo", "2023", False)

    async def test_configured_year_endpoint_is_used(self):
        calls = []
        settings = site_settings(DOMAIN, {"by_year": "/custom/{year}/"})

        def handler(request):
            calls.append(str(request.url))
            if request.url.path == "/home.html":
                return html('<a href="/tamil-atoz-movies/">A-Z</a>')
            if request.url.path == "/custom/2023/":
                return html('<div class="f"><a href="/leo/">Leo (2023)</a></div>')
            raise AssertionError(f"unexpected URL: {request.url}")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, settings, self.cache_dir)
            movies, _junk, _root = await moviesda._list_movies(ctx, "Leo", "2023", False)

        self.assertEqual(["https://moviesda.test/leo/"], [movie.url for movie in movies])
        self.assertIn("https://moviesda.test/custom/2023/", calls)

    async def test_run_resolves_selected_movie_to_media_request(self):
        def handler(request):
            if request.url.path == "/home.html":
                return html('<a href="/tamil-atoz-movies/">A-Z</a>')
            if request.url.path == "/tamil-2023-movies/":
                return html('<div class="f"><a href="/leo/">Leo (2023)</a></div>')
            if request.url.path == "/leo/":
                return html('<div class="dlink"><a href="/file">Download Server 1</a></div>')
            if request.url.path == "/file":
                return media("https://cdn.example/leo.mp4")
            raise AssertionError(f"unexpected URL: {request.url}")

        ctx_args = type("Args", (), {"search": ["Leo"], "year": "2023", "latest": False})()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ctx = make_context(client, site_settings(DOMAIN), self.cache_dir)
            choose = AsyncMock(side_effect=lambda _message, links: links[0])
            with patch.object(moviesda, "choose_link", choose):
                request = await moviesda.run(ctx, ctx_args)

        self.assertEqual("https://cdn.example/leo.mp4", request.url)
        self.assertEqual("Leo (2023)", request.title)
        self.assertEqual("media", request.kind)
        self.assertEqual("https://moviesda.test/leo/", request.referer)
        choose.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
