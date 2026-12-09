"""Offline tests for the Anime (YouTube) extension.

Nothing here runs ``yt-dlp``: the subprocess helper is mocked, so CI never
needs the downloader installed.
"""

import argparse
import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
for directory in [ROOT / "moviesda", ROOT / "isaidub", ROOT / "dubbed",
                  ROOT / "yts", ROOT / "anime"]:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from eiga_cli.api import MediaRequest, SearchResult

import eiga_ext_anime as anime
from eiga_ext_anime.models import Episode, Playlist
from eiga_ext_anime.provider import episode_labels, media_title
from eiga_ext_anime.search import (channel_playlists, episode_from_line,
                                   playlist_episodes, playlist_from_line,
                                   query_variants, rank_playlists, search_all)
from eiga_ext_anime.settings import (AnimeSettings, Channel, _channels,
                                     channel_playlists_url, playlist_url,
                                     settings, validate_query)
from eiga_ext_anime.ytdlp import (YtDlpError, YtDlpMissing, _clean_env,
                                  _reason, command_prefix, list_lines)

MUSE = Channel("UCYYhAzgWuxPauRXdPpLAX3Q", "Muse India")
ANIONE = Channel("UC67pLBZ_z4Gd46t6mW7uHjA", "Ani-One India")
REMOW = Channel("UCsj_CYajUSQ2ca8bYCMan9g", "It's Anime powered by REMOW")


def run(coro):
    return asyncio.run(coro)


def context(**overrides):
    ctx = Mock()
    ctx.settings = dict(overrides)
    ctx.console = Mock()
    return ctx


def settings_for(**overrides):
    return AnimeSettings(channels=(MUSE, ANIONE), **overrides)


class SettingsTests(unittest.TestCase):
    def test_defaults_have_all_channels(self):
        config = settings(context())
        self.assertEqual([c.id for c in config.channels],
                         ["UCYYhAzgWuxPauRXdPpLAX3Q", "UC67pLBZ_z4Gd46t6mW7uHjA",
                          "UCsj_CYajUSQ2ca8bYCMan9g"])
        self.assertEqual(config.playlist_scan, 1000)

    def test_bad_channel_entries_are_dropped(self):
        channels = _channels([
            "not-a-channel-id",
            {"id": "UCYYhAzgWuxPauRXdPpLAX3Q", "name": "Muse India"},
            {"id": "UCYYhAzgWuxPauRXdPpLAX3Q", "name": "Duplicate"},
            {"channel_id": "UC67pLBZ_z4Gd46t6mW7uHjA"},
        ])
        self.assertEqual(len(channels), 2)
        self.assertEqual(channels[0].name, "Muse India")
        self.assertEqual(channels[1].name, "UC67pLBZ_z4Gd46t6mW7uHjA")

    def test_numbers_are_clamped(self):
        config = settings(context(playlist_scan=999_999, search_timeout=999,
                                  episode_limit=0, command_timeout=-5))
        self.assertEqual(config.playlist_scan, 10_000)
        self.assertEqual(config.search_timeout, 18.0)
        self.assertEqual(config.episode_limit, 1)
        self.assertEqual(config.command_timeout, 1.0)
        self.assertEqual(settings(context(playlist_scan=0)).playlist_scan, 1)

    def test_query_validation(self):
        self.assertEqual(validate_query("  blue   lock ", "2022"), "blue lock 2022")
        from eiga_cli.api.errors import NoResultsError
        with self.assertRaises(NoResultsError):
            validate_query("   ")

    def test_url_builders(self):
        self.assertEqual(
            channel_playlists_url(MUSE.id),
            "https://www.youtube.com/channel/UCYYhAzgWuxPauRXdPpLAX3Q/playlists",
        )
        self.assertEqual(playlist_url("PLx"), "https://www.youtube.com/playlist?list=PLx")


class LineParsingTests(unittest.TestCase):
    def test_playlist_line_keeps_playlists_only(self):
        reference = "https://www.youtube.com/channel/x/search"
        playlist = playlist_from_line(
            "Blue Lock\thttps://www.youtube.com/playlist?list=PL0123456789",
            MUSE, reference)
        self.assertIsNotNone(playlist)
        self.assertEqual(playlist.title, "Blue Lock")
        self.assertEqual(playlist.playlist_id, "PL0123456789")
        self.assertEqual(playlist.channel, "Muse India")
        self.assertEqual(playlist.url, "https://www.youtube.com/playlist?list=PL0123456789")
        self.assertIsNone(playlist_from_line(
            "Episode 1\thttps://www.youtube.com/watch?v=u2DagDGS1uQ", MUSE, reference))
        self.assertIsNone(playlist_from_line("no tab here", MUSE, reference))

    def test_episode_line_parses_index_and_id(self):
        episode = episode_from_line(
            "2\t_0L18IQUMBg\tNA\tAo Haru Ride | Episode 2", "ref")
        self.assertIsNotNone(episode)
        self.assertEqual(episode.index, 2)
        self.assertEqual(episode.video_id, "_0L18IQUMBg")
        self.assertEqual(episode.title, "Ao Haru Ride | Episode 2")
        self.assertEqual(episode.url, "https://www.youtube.com/watch?v=_0L18IQUMBg")

    def test_tabs_inside_a_title_stay_on_one_line(self):
        episode = episode_from_line("2\t_0L18IQUMBg\tNA\tPart One\tPart Two", "ref")
        self.assertEqual(episode.title, "Part One Part Two")

    def test_unavailable_and_malformed_episodes_are_skipped(self):
        self.assertIsNone(episode_from_line("1\tbad\tNA\tTitle", "ref"))
        self.assertIsNone(episode_from_line(
            "3\tWdwoYpZdstk\tNA\t[Private video]", "ref"))
        self.assertIsNone(episode_from_line("no tab", "ref"))

    def test_private_slots_without_a_title_are_skipped(self):
        # YouTube keeps a slot for private/deleted uploads; yt-dlp prints "NA".
        self.assertIsNone(episode_from_line("19\ttSgiwYZN2gc\tNA\tNA", "ref"))
        self.assertIsNone(episode_from_line("20\tWdwoYpZdstk\tNA\t", "ref"))
        self.assertIsNone(episode_from_line("21\tWdwoYpZdstk\tNA\tNone", "ref"))

    def test_upcoming_premieres_are_skipped(self):
        self.assertIsNone(episode_from_line(
            "18\t_umvi7r10tc\tis_upcoming\tEpisode-18", "ref"))

    def test_live_and_finished_streams_are_kept(self):
        live = episode_from_line("4\tWdwoYpZdstk\tis_live\tLive episode", "ref")
        self.assertEqual(live.title, "Live episode")
        finished = episode_from_line(
            "5\tWdwoYpZdstk\twas_live\tFinished stream", "ref")
        self.assertEqual(finished.video_id, "WdwoYpZdstk")


class SearchTests(unittest.TestCase):
    def test_channel_catalogue_dedupes_and_keeps_playlists_only(self):
        lines = [
            "Blue Lock\thttps://www.youtube.com/playlist?list=PL0123456789",
            "Blue Lock again\thttps://www.youtube.com/playlist?list=PL0123456789",
            "Episode 1\thttps://www.youtube.com/watch?v=u2DagDGS1uQ",
        ]
        with patch("eiga_ext_anime.search.list_lines", AsyncMock(return_value=lines)):
            found = run(channel_playlists(MUSE, settings_for()))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].playlist_id, "PL0123456789")
        self.assertEqual(found[0].channel, "Muse India")

    def test_channel_catalogue_reads_the_playlists_tab(self):
        seen = {}

        async def fake(args, *, timeout, prefix=None):
            seen["args"] = args
            seen["timeout"] = timeout
            return []

        config = settings_for(playlist_scan=250, search_timeout=7)
        with patch("eiga_ext_anime.search.list_lines", side_effect=fake):
            run(channel_playlists(MUSE, config))
        self.assertIn(channel_playlists_url(MUSE.id), seen["args"])
        self.assertNotIn("search?query=", " ".join(seen["args"]))
        position = seen["args"].index("--playlist-end")
        self.assertEqual(seen["args"][position + 1], "250")
        self.assertEqual(seen["timeout"], 7)

    def test_language_words_expand_to_title_abbreviations(self):
        variants = query_variants("classroom of the elite english")
        self.assertIn("classroom of the elite english", variants)
        self.assertIn("classroom of the elite en", variants)
        self.assertIn("classroom of the elite eng", variants)
        self.assertEqual(query_variants("blue lock"), ["blue lock"])

    def test_ranking_keeps_every_dub_and_prefers_the_closest_title(self):
        catalogue = [
            Playlist("[Hindi Dub] Classroom of the Elite | Muse IN",
                     playlist_url("PLH"), "ref", "Muse India", "PLH"),
            Playlist("[Tamil Dub] Classroom of the Elite | Muse IN",
                     playlist_url("PLT"), "ref", "Muse India", "PLT"),
            Playlist("[Telugu Dub] Classroom of the Elite | Muse IN",
                     playlist_url("PLE"), "ref", "Muse India", "PLE"),
            Playlist("Blue Lock", playlist_url("PLB"), "ref", "Muse India", "PLB"),
        ]
        ranked = rank_playlists(catalogue, "classroom of the elite")
        self.assertEqual([p.playlist_id for p in ranked], ["PLH", "PLT", "PLE"])

        tamil = rank_playlists(catalogue, "classroom of the elite tamil")
        self.assertEqual([p.playlist_id for p in tamil], ["PLT"])
        self.assertEqual(
            [p.playlist_id for p in rank_playlists(catalogue, "blue lock")], ["PLB"])

    def test_trailer_playlists_rank_below_the_series(self):
        catalogue = [
            Playlist("⟪HINDI PV Reveal⟫", playlist_url("PLPV"),
                     "ref", "Ani-One India", "PLPV"),
            Playlist("⟪HINDI DUB⟫ ⟪BLUE LOCK⟫", playlist_url("PLD"),
                     "ref", "Ani-One India", "PLD"),
        ]
        ranked = rank_playlists(catalogue, "hindi")
        self.assertEqual([p.playlist_id for p in ranked], ["PLD", "PLPV"])

    def test_abbreviated_dub_matches_the_spelled_language(self):
        catalogue = [
            Playlist("[EN Sub] Classroom of the Elite | Muse IN",
                     playlist_url("PL1"), "ref", "Muse India", "PL1"),
        ]
        self.assertEqual(
            [p.playlist_id for p in rank_playlists(catalogue, "english")], ["PL1"])

    def test_search_all_collects_every_channel_catalogue(self):
        shared = Playlist("Blue Lock", playlist_url("PL1"), "ref", "Muse India", "PL1")
        other = Playlist("Blue Lock S2", playlist_url("PL2"), "ref", "Ani-One India", "PL2")

        async def fake(channel, config, *, timeout=None):
            return [shared] if channel.id == MUSE.id else [shared, other]

        with patch("eiga_ext_anime.search.channel_playlists", side_effect=fake):
            playlists, errors = run(search_all(context(), "blue lock"))
        self.assertEqual([p.playlist_id for p in playlists], ["PL1", "PL2"])
        self.assertEqual(errors, [])

    def test_search_all_survives_one_failing_channel(self):
        async def fake(channel, config, *, timeout=None):
            if channel.id == ANIONE.id:
                raise YtDlpError("yt-dlp timed out after 15s")
            return [Playlist("Blue Lock", playlist_url("PL1"), "ref", "Muse India", "PL1")]

        with patch("eiga_ext_anime.search.channel_playlists", side_effect=fake):
            playlists, errors = run(search_all(context(), "blue lock"))
        self.assertEqual(len(playlists), 1)
        self.assertEqual(len(errors), 1)
        self.assertIn("Ani-One India", errors[0])

    def test_year_falls_back_to_the_title_when_no_playlist_carries_it(self):
        async def fake(channel, config, *, timeout=None):
            return [Playlist("Blue Lock", playlist_url("PL1"), "ref", "Muse India", "PL1")]

        with patch("eiga_ext_anime.search.channel_playlists", side_effect=fake):
            playlists, errors = run(search_all(context(), "blue lock", "2022"))
        self.assertEqual([p.playlist_id for p in playlists], ["PL1"])
        self.assertEqual(errors, [])

    def test_playlist_episodes_skips_unavailable(self):
        lines = [
            "1\tWdwoYpZdstk\tNA\tEpisode 1",
            "2\t_0L18IQUMBg\tNA\tEpisode 2",
            "2\t_0L18IQUMBg\tNA\tDuplicate",
            "3\tJOxMtsyaqdw\tNA\tNA",
            "4\tJOxMtsyaqdw\tNA\t[Deleted video]",
            "5\tJOxMtsyaqdw\tis_upcoming\tPremiere",
        ]
        with patch("eiga_ext_anime.search.list_lines", AsyncMock(return_value=lines)):
            episodes = run(playlist_episodes(playlist_url("PL1"), settings_for()))
        self.assertEqual([e.index for e in episodes], [1, 2])


class ProviderTests(unittest.TestCase):
    def test_search_maps_results_and_preserves_channel(self):
        playlists = [Playlist("Blue Lock", playlist_url("PL1"),
                              "https://example/search", "Ani-One India", "PL1")]
        with patch("eiga_ext_anime.provider.search_all",
                   AsyncMock(return_value=(playlists, []))):
            results = run(anime.provider.search(context(), "blue lock", None))
        self.assertEqual(len(results), 1)
        self.assertIsInstance(results[0], SearchResult)
        self.assertEqual(results[0].source, "Ani-One India")
        self.assertEqual(results[0].url, playlist_url("PL1"))

    def test_search_raises_only_when_a_channel_failed(self):
        with patch("eiga_ext_anime.provider.search_all",
                   AsyncMock(return_value=([], ["Muse India: boom"]))):
            with self.assertRaises(Exception) as caught:
                run(anime.provider.search(context(), "blue lock", None))
        self.assertIn("Muse India", str(caught.exception))

    def test_resolve_takes_first_episode_without_tty(self):
        episode = Episode("Episode 01", "https://www.youtube.com/watch?v=WdwoYpZdstk",
                          "ref", 1, "WdwoYpZdstk")
        result = SearchResult("Attack on Titan", playlist_url("PL1"), "Muse India", "ref")
        with patch("eiga_ext_anime.provider.playlist_episodes",
                   AsyncMock(return_value=[episode])), \
             patch("eiga_ext_anime.provider.sys.stdin") as stdin:
            stdin.isatty.return_value = False
            request = run(anime.provider.resolve(context(), result))
        self.assertIsInstance(request, MediaRequest)
        self.assertEqual(request.url, episode.url)
        self.assertEqual(request.kind, "media")
        self.assertEqual(request.title, "Attack on Titan - Episode 01")

    def test_media_title_keeps_series_when_episode_lacks_it(self):
        episode = Episode("Episode 04", "url", "ref", 4, "id")
        self.assertEqual(media_title("Blue Lock", episode), "Blue Lock - Episode 04")
        self.assertEqual(media_title("Blue Lock", Episode("Blue Lock Episode 4", "", "", 4, "id")),
                         "Blue Lock Episode 4")
        self.assertEqual(media_title("", episode), "Episode 04")

    def test_episode_labels_use_real_or_positional_index(self):
        labels = episode_labels([
            Episode("One", "u", "r", 0, "a"),
            Episode("Two", "u", "r", 9, "b"),
        ])
        self.assertEqual(labels, ["01. One", "09. Two"])


class YtDlpHelperTests(unittest.TestCase):
    def test_explicit_binary_wins(self):
        self.assertEqual(command_prefix("/opt/yt-dlp"), ["/opt/yt-dlp"])

    def test_frozen_build_uses_bundled_downloader(self):
        with patch("eiga_ext_anime.ytdlp.shutil.which", return_value=None), \
             patch.object(sys, "frozen", True, create=True), \
             patch.dict("os.environ", {}, clear=True), \
             patch.object(sys, "executable", "/opt/eiga-cli"):
            self.assertEqual(command_prefix(), ["/opt/eiga-cli", "--_yt-dlp"])

    def test_source_build_uses_the_installed_module(self):
        with patch("eiga_ext_anime.ytdlp.shutil.which", return_value=None), \
             patch("eiga_ext_anime.ytdlp._module_available", return_value=True), \
             patch.dict("os.environ", {}, clear=True):
            self.assertEqual(command_prefix(), [sys.executable, "-m", "yt_dlp"])

    def test_path_binary_wins_over_the_module(self):
        with patch("eiga_ext_anime.ytdlp.shutil.which",
                   return_value="/usr/bin/yt-dlp"), \
             patch.dict("os.environ", {}, clear=True):
            self.assertEqual(command_prefix(), ["/usr/bin/yt-dlp"])

    def test_missing_binary_is_a_clear_error(self):
        with patch("eiga_ext_anime.ytdlp.shutil.which", return_value=None), \
             patch("eiga_ext_anime.ytdlp._module_available", return_value=False), \
             patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(YtDlpMissing) as caught:
                command_prefix()
        self.assertIn("pip install yt-dlp", str(caught.exception))

    def test_error_reason_prefers_stderr(self):
        self.assertEqual(_reason("ERROR: Video unavailable\nmore", ""),
                         "Video unavailable")
        self.assertEqual(_reason("", "first line"), "first line")
        self.assertEqual(_reason("", ""), "no output")

    def test_error_reason_surfaces_traceback_exception(self):
        stderr = (
            "Traceback (most recent call last):\n"
            '  File "/bin/yt-dlp", line 5, in <module>\n'
            "    from yt_dlp import main\n"
            '  File "/usr/lib/yt_dlp/__init__.py", line 17, in <module>\n'
            "    import ssl\n"
            "ImportError: libcrypto.so.3: version `OPENSSL_3.3.0' not found\n"
        )
        self.assertIn("ImportError", _reason(stderr, ""))
        self.assertIn("OPENSSL_3.3.0", _reason(stderr, ""))

    def test_error_reason_prefers_error_line_over_traceback(self):
        stderr = (
            "Traceback (most recent call last):\n"
            "  File \"yt_dlp/__init__.py\", line 1, in <module>\n"
            "RuntimeError: ignored\n"
            "ERROR: [youtube] abc: Video unavailable\n"
        )
        self.assertEqual(_reason(stderr, ""), "[youtube] abc: Video unavailable")

    def test_clean_env_drops_frozen_bundle_paths(self):
        bundle = "/tmp/_MEI123456"
        environ = {
            "HOME": "/home/user",
            "LD_LIBRARY_PATH": f"{bundle}:/opt/lib",
            "LD_PRELOAD": f"{bundle}/libhook.so",
            "PYTHONHOME": bundle,
            "PYTHONPATH": bundle,
        }
        with patch.object(sys, "_MEIPASS", bundle, create=True), \
             patch.dict("os.environ", environ, clear=True):
            env = _clean_env()
        self.assertEqual(env["LD_LIBRARY_PATH"], "/opt/lib")
        self.assertNotIn("LD_PRELOAD", env)
        self.assertNotIn("PYTHONHOME", env)
        self.assertNotIn("PYTHONPATH", env)
        self.assertEqual(env["HOME"], "/home/user")

    def test_clean_env_is_untouched_outside_a_frozen_build(self):
        with patch.object(sys, "_MEIPASS", None, create=True), \
             patch.dict("os.environ", {"LD_LIBRARY_PATH": "/opt/lib"}, clear=True):
            env = _clean_env()
        self.assertEqual(env["LD_LIBRARY_PATH"], "/opt/lib")

    def test_list_lines_returns_stdout(self):
        lines = run(list_lines(["-c", "printf 'a\\nb\\n'"], timeout=5,
                               prefix="/bin/sh"))
        self.assertEqual(lines, ["a", "b"])

    def test_list_lines_reports_failure(self):
        with self.assertRaises(YtDlpError) as caught:
            run(list_lines(["-c", "echo 'ERROR: boom' >&2; exit 2"],
                           timeout=5, prefix="/bin/sh"))
        self.assertIn("boom", str(caught.exception))


class CommandTests(unittest.TestCase):
    def test_register_declares_command_alias_and_provider(self):
        registry = Mock()
        registry.add_command = Mock()
        registry.add_search_provider = Mock()
        anime.register(registry)

        command = registry.add_command.call_args.kwargs
        self.assertEqual(command["name"], "anime")
        self.assertEqual(command["aliases"], ("ani",))

        provider = registry.add_search_provider.call_args.kwargs
        self.assertEqual(provider["id"], "anime")
        self.assertEqual(provider["supports"], ("query", "year"))
        self.assertEqual(provider["year_mode"], "text")
        self.assertTrue(callable(provider["resolve"]))

    def test_run_warns_about_skipped_channel_and_picks_first(self):
        playlist = Playlist("Blue Lock", playlist_url("PL1"), "ref", "Muse India", "PL1")
        episode = Episode("Episode 01", "https://www.youtube.com/watch?v=WdwoYpZdstk",
                          "ref", 1, "WdwoYpZdstk")
        ctx = context()
        args = argparse.Namespace(search=["blue", "lock"], year=None)
        with patch("eiga_ext_anime.search_all",
                   AsyncMock(return_value=([playlist], ["Ani-One India: timed out"]))), \
             patch("eiga_ext_anime.playlist_episodes", AsyncMock(return_value=[episode])), \
             patch("eiga_ext_anime.sys.stdin") as stdin:
            stdin.isatty.return_value = False
            request = run(anime.run(ctx, args))
        self.assertEqual(request.url, episode.url)
        self.assertEqual(request.title, "Blue Lock - Episode 01")
        ctx.console.print.assert_called_once()
        self.assertIn("Ani-One India", ctx.console.print.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
