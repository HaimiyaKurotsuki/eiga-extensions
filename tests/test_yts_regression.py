import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from regression_support import html, make_context, quiet_console, site_settings

import eiga_ext_yts as yts
from eiga_cli.api.errors import NoResultsError


DOMAIN = "https://1moreseed.org"


SEARCH_HTML = """
<div class="card group" data-kind="series">
  <a class="block" title="JUJUTSU KAISEN (2020) · TV series"
     href="https://1moreseed.org/series/jujutsu-kaisen-2020"></a>
</div>
<div class="card group" data-kind="movies">
  <a class="block" title="Brand New Day (2026) · Movie"
     href="https://1moreseed.org/movies/brand-new-day-2026"></a>
</div>
"""

MOVIE_HTML = """
<section id="torrents"><div><section class="qbox qbox-1080">
<li data-src>
  <p class="rname">Brand.New.Day.2026.1080p.WEB <span>✓ Verified</span></p>
  <span class="rsize">1.2 GB</span>
  <div title="40 people sharing (seeds), 2 downloading (peers). More seeds = faster"></div>
  <a class="magnet-link" href="magnet:?xt=urn:btih:AAA&dn=brand">⇣ Magnet</a>
</li></section></div></section>
"""

GROUPED_MOVIE_HTML = """
<section id="torrents"><div>
  <section class="qbox qbox-4k"><li data-src>
    <p class="rname">Brand.New.Day.2026.2160p.HIGH.SEEDS</p>
    <span class="rsize">20 GB</span>
    <div title="2000 people sharing (seeds), 1 downloading (peers)"></div>
    <a class="magnet-link" href="magnet:?xt=urn:btih:UHD&dn=uhd">Magnet</a>
  </li></section>
  <section class="qbox qbox-1080"><li data-src>
    <p class="rname">Brand.New.Day.2026.1080p.FEW.SEEDS</p>
    <span class="rsize">2 GB</span>
    <div title="5 people sharing (seeds), 1 downloading (peers)"></div>
    <a class="magnet-link" href="magnet:?xt=urn:btih:LOW&dn=low">Magnet</a>
  </li><li data-src>
    <p class="rname">Brand.New.Day.2026.1080p.MOST.SEEDS</p>
    <span class="rsize">3 GB</span>
    <div title="1,405 people sharing (seeds), 1 downloading (peers)"></div>
    <a class="magnet-link" href="magnet:?xt=urn:btih:HIGH&dn=high">Magnet</a>
  </li></section>
</div></section>
"""

TORRENT_ROW = """
<section class="qbox qbox-1080"><li data-src>
  <p class="rname">Jujutsu Kaisen S01 1080p Batch <span>✓ Verified</span></p>
  <span class="rsize">6.4 GB</span>
  <div title="22 people sharing (seeds), 3 downloading (peers)"></div>
  <a class="magnet-link" href="magnet:?xt=urn:btih:PACK&dn=pack">⇣ Magnet</a>
</li></section>
"""


def alpine_json_literal(value) -> str:
    """Quote JSON like the site does: \\u0022 keeps HTML attributes intact."""
    return json.dumps(value).replace('"', "\\u0022")


def alpine(key: str, value) -> str:
    """Render the site's `key: JSON.parse('...')` Alpine expression."""
    return f"{key}: JSON.parse('{alpine_json_literal(value)}')"


SERIES_HTML = f"""
<div x-data="{{
  sid: 1031, ss: 1, cs: 1, ce: 1,
  {alpine('seasons', [[1, 'Season 1 · 2 ep']])},
  {alpine('eps', [{'e': 1, 'n': 'Pilot', 'a': True, 'f': False,
                   'u': 'https://1moreseed.org/episodes/jjk-season-1-episode-1'},
                  {'e': 2, 'n': 'Second', 'a': True, 'f': True,
                   'u': 'https://1moreseed.org/episodes/jjk-season-1-episode-2'}])}
}}"></div>
<section id="episodes">
  <div id="season-pack-files-1" class="fold">{TORRENT_ROW}</div>
</section>
"""

SERVERS = [
    {"n": "LightServ", "st": "ok", "ads": False,
     "t": "https://1moreseed.org/lightserv/tv/95479/{season}/{episode}"},
    {"n": "VidSrc VIP", "st": "ok", "ads": False,
     "t": "https://embed.vidsrc.si/embed/tv/95479/{season}/{episode}?autoplay=1&ds_lang=en"},
]
SERVER_JS = "srvMixin(JSON.parse('" + alpine_json_literal(SERVERS) + "'))"

MOVIE_SERVERS = [
    {"n": "LightServ", "st": "ok", "ads": False,
     "t": "https://1moreseed.org/lightserv/movie/1458300"},
    {"n": "VidSrc VIP", "st": "ok", "ads": False,
     "t": "https://embed.vidsrc.si/embed/movie/1458300?autoplay=1&ds_lang=en"},
]
MOVIE_SERVER_JS = "srvMixin(JSON.parse('" + alpine_json_literal(MOVIE_SERVERS) + "'))"

MOVIE_WATCH_ONLY_HTML = f"""
<section id="torrents"></section>
<div x-data="{{ {MOVIE_SERVER_JS} }}"></div>
"""

MOVIE_FALLBACK_HTML = f"""
<section id="torrents"></section>
<div x-data="{{ srvMixin(JSON.parse('{alpine_json_literal([
    {"n": "VidSrc", "st": "ok", "ads": False,
     "t": "https://embed.vidsrc.to/embed/movie/1458300"},
    MOVIE_SERVERS[1],
])}')) }}"></div>
"""

MOVIE_WITH_FILE_HTML = MOVIE_HTML + f"""
<div x-data="{{ {MOVIE_SERVER_JS} }}"></div>
"""

GROUPED_MOVIE_WITH_FILE_HTML = GROUPED_MOVIE_HTML + f"""
<div x-data="{{ {MOVIE_SERVER_JS} }}"></div>
"""

MOVIE_DEAD_SERVER_HTML = MOVIE_HTML + f"""
<div x-data="{{ srvMixin(JSON.parse('{alpine_json_literal([
    MOVIE_SERVERS[1],
    {"n": "Clean player", "st": "ok", "ads": False,
     "t": "https://embed.example/movie/1458300"},
])}')) }}"></div>
"""

MOVIE_DEAD_ONLY_HTML = MOVIE_HTML + f"""
<div x-data="{{ srvMixin(JSON.parse('{alpine_json_literal([MOVIE_SERVERS[1]])}')) }}"></div>
"""

EPISODE_WATCH_ONLY_HTML = f"""
<div x-data="{{ cs: 1, ce: 1, {SERVER_JS} }}"></div>
<section id="torrents"></section>
"""

EPISODE_NO_SERVERS_HTML = """
<div x-data="{ cs: 1, ce: 1 }"></div>
<section id="torrents"></section>
"""

EPISODE_WITH_FILE_HTML = f"""
<div x-data="{{ cs: 1, ce: 2, {SERVER_JS} }}"></div>
<section id="torrents"><div>{TORRENT_ROW.replace('PACK', 'FILE')}</div></section>
"""

DEAD_SERVERS = [
    {"n": "LightServ", "st": "ok", "ads": False,
     "t": "https://1moreseed.org/lightserv/tv/95479/{season}/{episode}"},
    {"n": "VidSrc VIP", "st": "ok", "ads": False,
     "t": "https://embed.vidsrc.si/embed/tv/95479/{season}/{episode}?autoplay=1&ds_lang=en"},
    {"n": "111movies", "st": "ok", "ads": True,
     "t": "https://111movies.net/tv/95479/{season}/{episode}"},
    {"n": "Hidden test", "st": "ok", "ads": True, "test": True,
     "t": "https://test.example/tv/95479/{season}/{episode}"},
]
DEAD_SERVER_JS = "srvMixin(JSON.parse('" + alpine_json_literal(DEAD_SERVERS) + "'))"

EPISODE_DEAD_SERVER_HTML = f"""
<div x-data="{{ cs: 1, ce: 1, {DEAD_SERVER_JS} }}"></div>
<section id="torrents"></section>
"""

SERIES_UNAVAILABLE_HTML = f"""
<div x-data="{{
  sid: 1031, ss: 1, cs: 1, ce: 1,
  {alpine('seasons', [[1, 'Season 1 · 1 ep']])},
  {alpine('eps', [{'e': 1, 'n': 'Unavailable', 'a': False, 'f': False,
                   'u': 'https://1moreseed.org/episodes/jjk-season-1-episode-1'}])}
}}"></div>
<section id="episodes">
  <div id="season-pack-files-1" class="fold">{TORRENT_ROW}</div>
</section>
"""


def ns(search, year=None, play=False):
    return type("Args", (), {"search": search, "year": year, "play": play})()


def picker(movie_title="Brand New Day", episode_index=0, release_index=0, server_index=0):
    async def choose(message, links, labels=None):
        if message.startswith("Select a movie or series"):
            if movie_title is None:
                return links[0]
            return next(link for link in links if movie_title in link.title)
        if message.startswith("Choose an episode"):
            return links[episode_index]
        if message.startswith("Choose another server"):
            return links[server_index]
        return links[release_index]
    return choose


def select_mock(*values):
    mock = MagicMock()
    mock.return_value.execute_async = AsyncMock(side_effect=list(values))
    return mock


def call_with_message(mock, prefix):
    return next(call for call in mock.await_args_list
                if call.args and call.args[0].startswith(prefix))


class YtsRegressionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.cache_dir = Path(self.temporary.name) / "cache"
        self.settings = site_settings(DOMAIN, {"search": "/search?q={query}"})

    def tearDown(self):
        self.temporary.cleanup()

    def test_search_validation_normalizes_and_rejects_bad_input(self):
        self.assertEqual("jjk", yts._validate_search("  JJK  ", "2020"))
        with self.assertRaisesRegex(ValueError, "Enter a movie title"):
            yts._validate_search("   ", None)
        with self.assertRaisesRegex(ValueError, "four-digit"):
            yts._validate_search("jjk", "20")
        with self.assertRaisesRegex(ValueError, "Add a release year"):
            yts._validate_search("1917", None)

    async def test_search_appends_year_only_when_missing(self):
        urls = []

        def handler(request):
            urls.append(str(request.url))
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(MOVIE_HTML)

        with patch.object(yts, "console", quiet_console()):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir / "first")
                choose = AsyncMock(side_effect=picker("JUJUTSU KAISEN"))
                with patch.object(yts, "choose_link", choose):
                    await yts.run(ctx, ns(["jjk", "2020"], "2020"))
                ctx = make_context(client, self.settings, self.cache_dir / "second")
                choose = AsyncMock(side_effect=picker("Brand New Day"))
                with patch.object(yts, "choose_link", choose):
                    await yts.run(ctx, ns(["brand", "new", "day"], "2026"))

        self.assertEqual("https://1moreseed.org/search?q=jjk+2020", urls[0])
        self.assertEqual("https://1moreseed.org/search?q=brand+new+day+2026", urls[2])
        search_choices = call_with_message(choose, "Select a movie or series").args[1]
        self.assertEqual(2, len(search_choices))

    async def test_empty_search_results_raise_no_results(self):
        def handler(request):
            return html("<html></html>")

        with patch.object(yts, "console", quiet_console()):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                with self.assertRaisesRegex(NoResultsError, "No YTSRS results"):
                    await yts.run(ctx, ns(["missing"], "2026"))

    async def test_single_release_returns_raw_magnet_without_extra_prompt(self):
        def handler(request):
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(MOVIE_HTML)

        select = select_mock()
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                choose = AsyncMock(side_effect=picker("Brand New Day"))
                with patch.object(yts, "choose_link", choose):
                    request = await yts.run(ctx, ns(["brand", "new", "day"], "2026"))

        self.assertTrue(request.url.startswith("magnet:"))
        self.assertEqual("Brand New Day (2026) · Movie", request.title)
        self.assertEqual("https://1moreseed.org/movies/brand-new-day-2026", request.referer)
        self.assertEqual("media", request.kind)
        select.assert_not_called()

    async def test_release_picker_groups_by_quality_and_sorts_by_seeds(self):
        def handler(request):
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(GROUPED_MOVIE_HTML)

        select = select_mock("1080p")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                choose = AsyncMock(side_effect=picker("Brand New Day"))
                with patch.object(yts, "choose_link", choose):
                    request = await yts.run(ctx, ns(["brand", "new", "day"], "2026"))

        self.assertIn("btih:HIGH", request.url)
        self.assertEqual("Choose a quality:", select.call_args.kwargs["message"])
        self.assertEqual(["2160p (1)", "1080p (2)", "All qualities (3)"],
                         [choice.name for choice in select.call_args.kwargs["choices"]])
        releases = call_with_message(choose, "Choose a release").args[1]
        self.assertIn("MOST.SEEDS", releases[0].title)
        self.assertIn("FEW.SEEDS", releases[1].title)

    async def test_download_intent_skips_stream_preflight(self):
        api_urls = []

        def handler(request):
            if request.url.host == "data.vidsrc.sh":
                api_urls.append(str(request.url))
                return httpx.Response(200, json={"status_code": "200"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(GROUPED_MOVIE_WITH_FILE_HTML)

        select = select_mock("1080p")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                choose = AsyncMock(side_effect=picker("Brand New Day"))
                with patch.object(yts, "choose_link", choose):
                    request = await yts.run(ctx, ns(["brand", "new", "day"], "2026"))

        self.assertEqual("media", request.kind)
        self.assertIn("btih:HIGH", request.url)
        self.assertEqual([], api_urls)
        self.assertEqual("Choose a quality:", select.call_args.kwargs["message"])

    async def test_watch_only_movie_uses_dedicated_player(self):
        api_urls = []

        def handler(request):
            if request.url.host == "data.vidsrc.sh":
                api_urls.append(str(request.url))
                return httpx.Response(200, json={"status_code": "200"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(MOVIE_WATCH_ONLY_HTML)

        select = select_mock()
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                choose = AsyncMock(side_effect=picker("Brand New Day"))
                with patch.object(yts, "choose_link", choose):
                    request = await yts.run(ctx, ns(["brand", "new", "day"], "2026"))

        self.assertEqual(
            "https://embed.vidsrc.si/embed/movie/1458300?autoplay=1&ds_lang=en",
            request.url)
        self.assertEqual("stream", request.kind)
        self.assertNotIn("en.ytsrs.bz", request.url)
        self.assertTrue(api_urls)
        select.assert_not_called()

    async def test_extra_ad_free_embeds_become_player_fallbacks(self):
        def handler(request):
            if request.url.host == "data.vidsrc.sh":
                return httpx.Response(200, json={"status_code": "200"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(MOVIE_FALLBACK_HTML)

        with patch.object(yts, "console", quiet_console()):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                with patch.object(yts, "choose_link", AsyncMock(side_effect=picker("Brand New Day"))):
                    request = await yts.run(ctx, ns(["brand", "new", "day"], "2026"))

        self.assertEqual("stream", request.kind)
        self.assertEqual(
            "https://embed.vidsrc.si/embed/movie/1458300?autoplay=1&ds_lang=en",
            request.url)
        self.assertEqual(("https://embed.vidsrc.to/embed/movie/1458300",),
                         request.fallbacks)

    async def test_movie_watch_offers_magnet_or_web_and_uses_stream(self):
        def handler(request):
            if request.url.host == "data.vidsrc.sh":
                return httpx.Response(200, json={"status_code": "200"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(MOVIE_WITH_FILE_HTML)

        select = select_mock("web")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir, download=False)
                with patch.object(yts, "choose_link", AsyncMock(side_effect=picker("Brand New Day"))):
                    request = await yts.run(ctx, ns(["brand", "new", "day"], "2026", play=True))

        self.assertEqual("stream", request.kind)
        self.assertEqual(["How do you want to play this?"],
                         [call.kwargs["message"] for call in select.call_args_list])
        self.assertEqual(["Play via web stream (browser player)", "Play via magnet/torrent"],
                         [choice.name for choice in select.call_args_list[0].kwargs["choices"]])

    async def test_movie_watch_can_keep_the_magnet(self):
        api_urls = []

        def handler(request):
            if request.url.host == "data.vidsrc.sh":
                api_urls.append(str(request.url))
                return httpx.Response(200, json={"status_code": "200"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(MOVIE_WITH_FILE_HTML)

        select = select_mock("magnet")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir, download=False)
                with patch.object(yts, "choose_link", AsyncMock(side_effect=picker("Brand New Day"))):
                    request = await yts.run(ctx, ns(["brand", "new", "day"], "2026", play=True))

        self.assertEqual("media", request.kind)
        self.assertTrue(request.url.startswith("magnet:"))
        self.assertEqual([], api_urls)

    async def test_movie_watch_skips_dead_server_for_next_clean_embed(self):
        def handler(request):
            if request.url.host == "data.vidsrc.sh":
                return httpx.Response(200, json={"status_code": "404"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(MOVIE_DEAD_SERVER_HTML)

        select = select_mock("web")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir, download=False)
                with patch.object(yts, "choose_link", AsyncMock(side_effect=picker("Brand New Day"))):
                    request = await yts.run(ctx, ns(["brand", "new", "day"], "2026", play=True))

        self.assertEqual("https://embed.example/movie/1458300", request.url)
        self.assertEqual("stream", request.kind)

    async def test_movie_watch_with_no_working_stream_keeps_the_magnet(self):
        def handler(request):
            if request.url.host == "data.vidsrc.sh":
                return httpx.Response(200, json={"status_code": "404"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(MOVIE_DEAD_ONLY_HTML)

        select = select_mock("web")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir, download=False)
                with patch.object(yts, "choose_link", AsyncMock(side_effect=picker("Brand New Day"))):
                    request = await yts.run(ctx, ns(["brand", "new", "day"], "2026", play=True))

        self.assertEqual("media", request.kind)
        self.assertTrue(request.url.startswith("magnet:"))

    async def test_series_packs_branch_returns_pack_magnet(self):
        def handler(request):
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(SERIES_HTML)

        select = select_mock("packs")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                with patch.object(yts, "choose_link", AsyncMock(side_effect=picker("JUJUTSU KAISEN"))):
                    request = await yts.run(ctx, ns(["jjk"], "2020"))

        self.assertTrue(request.url.startswith("magnet:?xt=urn:btih:PACK"))
        self.assertEqual("media", request.kind)
        self.assertEqual("This is a series. What do you want?",
                         select.call_args.kwargs["message"])
        self.assertEqual(["Season / whole-show packs", "Individual episodes"],
                         [choice.name for choice in select.call_args.kwargs["choices"]])

    async def test_watch_only_episode_uses_player_and_labels_episode(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.url.host == "data.vidsrc.sh":
                return httpx.Response(200, json={"status_code": "200"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            if request.url.path == "/series/jujutsu-kaisen-2020":
                return html(SERIES_HTML)
            return html(EPISODE_WATCH_ONLY_HTML)

        select = select_mock("episodes")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                choose = AsyncMock(side_effect=picker("JUJUTSU KAISEN"))
                with patch.object(yts, "choose_link", choose):
                    request = await yts.run(ctx, ns(["jjk"], "2020"))

        self.assertEqual(
            "https://embed.vidsrc.si/embed/tv/95479/1/1?autoplay=1&ds_lang=en",
            request.url)
        self.assertEqual("stream", request.kind)
        self.assertNotIn("en.ytsrs.bz", request.url)
        self.assertIn("/episodes/jjk-season-1-episode-1", paths)
        episode_call = call_with_message(choose, "Choose an episode")
        self.assertEqual(["S01E01 · Pilot [watch only]", "S01E02 · Second"],
                         [link.title for link in episode_call.args[1]])
        self.assertEqual(["This is a series. What do you want?"],
                         [call.kwargs["message"] for call in select.call_args_list])

    async def test_watch_only_episode_without_servers_uses_pack_magnet(self):
        def handler(request):
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            if request.url.path == "/series/jujutsu-kaisen-2020":
                return html(SERIES_HTML)
            return html(EPISODE_NO_SERVERS_HTML)

        select = select_mock("episodes")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                with patch.object(yts, "choose_link", AsyncMock(side_effect=picker("JUJUTSU KAISEN"))):
                    request = await yts.run(ctx, ns(["jjk"], "2020"))

        self.assertTrue(request.url.startswith("magnet:?xt=urn:btih:PACK"))
        self.assertNotIn("#watch", request.url)
        self.assertEqual("media", request.kind)

    async def test_unavailable_episode_offers_pack_without_opening_episode_page(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            return html(SERIES_UNAVAILABLE_HTML)

        select = select_mock("episodes")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                choose = AsyncMock(side_effect=picker("JUJUTSU KAISEN"))
                with patch.object(yts, "choose_link", choose):
                    request = await yts.run(ctx, ns(["jjk"], "2020"))

        self.assertTrue(request.url.startswith("magnet:?xt=urn:btih:PACK"))
        self.assertNotIn("#watch", request.url)
        self.assertFalse(any(path.startswith("/episodes/") for path in paths))
        episode_call = call_with_message(choose, "Choose an episode")
        self.assertEqual(["S01E01 · Unavailable"],
                         [link.title for link in episode_call.args[1]])

    async def test_dead_vidsrc_server_falls_back_to_pack_magnet(self):
        api_urls = []

        def handler(request):
            if request.url.host == "data.vidsrc.sh":
                api_urls.append(str(request.url))
                return httpx.Response(200, json={"status_code": "404"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            if request.url.path == "/series/jujutsu-kaisen-2020":
                return html(SERIES_HTML)
            return html(EPISODE_DEAD_SERVER_HTML)

        select = select_mock("episodes", "packs")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                with patch.object(yts, "choose_link", AsyncMock(side_effect=picker("JUJUTSU KAISEN"))):
                    request = await yts.run(ctx, ns(["jjk"], "2020"))

        self.assertTrue(api_urls)
        self.assertIn("tmdb=95479", api_urls[0])
        self.assertTrue(request.url.startswith("magnet:?xt=urn:btih:PACK"))
        self.assertNotIn("#watch", request.url)

    async def test_dead_vidsrc_server_can_opt_in_to_advertised_server(self):
        def handler(request):
            if request.url.host == "data.vidsrc.sh":
                return httpx.Response(200, json={"status_code": "404"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            if request.url.path == "/series/jujutsu-kaisen-2020":
                return html(SERIES_HTML)
            return html(EPISODE_DEAD_SERVER_HTML)

        select = select_mock("episodes", "ads")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                choose = AsyncMock(side_effect=picker("JUJUTSU KAISEN"))
                with patch.object(yts, "choose_link", choose):
                    request = await yts.run(ctx, ns(["jjk"], "2020"))

        self.assertEqual("https://111movies.net/tv/95479/1/1", request.url)
        self.assertEqual("stream", request.kind)
        self.assertNotIn("#watch", request.url)
        server_call = call_with_message(choose, "Choose another server")
        titles = [link.title for link in server_call.args[1]]
        self.assertEqual(["111movies"], titles)
        self.assertFalse(any("Hidden test" in title for title in titles))

    async def test_episode_with_file_returns_standalone_magnet(self):
        def handler(request):
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            if request.url.path == "/series/jujutsu-kaisen-2020":
                return html(SERIES_HTML)
            return html(EPISODE_WITH_FILE_HTML)

        select = select_mock("episodes")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir)
                with patch.object(yts, "choose_link",
                                  AsyncMock(side_effect=picker("JUJUTSU KAISEN", episode_index=1))):
                    request = await yts.run(ctx, ns(["jjk"], "2020"))

        self.assertTrue(request.url.startswith("magnet:?xt=urn:btih:FILE"))
        self.assertEqual("media", request.kind)
        self.assertEqual(["This is a series. What do you want?"],
                         [call.kwargs["message"] for call in select.call_args_list])

    async def test_episode_with_file_can_watch_in_browser(self):
        def handler(request):
            if request.url.host == "data.vidsrc.sh":
                return httpx.Response(200, json={"status_code": "200"})
            if request.url.path == "/search":
                return html(SEARCH_HTML)
            if request.url.path == "/series/jujutsu-kaisen-2020":
                return html(SERIES_HTML)
            return html(EPISODE_WITH_FILE_HTML)

        select = select_mock("episodes", "web")
        with patch.object(yts, "console", quiet_console()), \
             patch.object(yts.inquirer, "select", select):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ctx = make_context(client, self.settings, self.cache_dir, download=False)
                with patch.object(yts, "choose_link",
                                  AsyncMock(side_effect=picker("JUJUTSU KAISEN", episode_index=1))):
                    request = await yts.run(ctx, ns(["jjk"], "2020", play=True))

        self.assertEqual(
            "https://embed.vidsrc.si/embed/tv/95479/1/2?autoplay=1&ds_lang=en",
            request.url)
        self.assertEqual("stream", request.kind)


if __name__ == "__main__":
    unittest.main()
