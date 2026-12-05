import argparse
import asyncio
import unittest
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
for d in [ROOT/'moviesda', ROOT/'isaidub', ROOT/'dubbed', ROOT/'yts']:
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

from unittest.mock import AsyncMock, Mock, patch

from eiga_cli.api import Link
import eiga_ext_yts as yts


def run(coro):
    return asyncio.run(coro)


class YtsExtensionTests(unittest.TestCase):
    def test_registers_command(self):
        reg = Mock()
        yts.register(reg)
        kwargs = reg.add_command.call_args.kwargs
        self.assertEqual(kwargs["name"], "yts")

    def test_helpers(self):
        self.assertEqual(yts._seed_count("1,234"), 1234)
        self.assertEqual(yts._seed_count(""), 0)

    def test_run_returns_magnet_request(self):
        # minimal integration-style test by patching networked pieces
        ctx = Mock()
        ctx.settings = {"domains": {"site": "https://yts.example"}, "endpoints": {"search": "/search?q={query}"}}
        ctx.cache.load.return_value = [Link("Movie 2024", "https://yts.example/m")]
        args = argparse.Namespace(search=["Movie"], year="2024", play=False)
        page = Mock()
        page.soup = Mock()
        page.url = "https://yts.example/m"
        release = yts.Release("[1080p] Movie", "magnet:?xt=urn:btih:abc", "https://yts.example/m", "1080p", 10)
        with patch.object(yts, "choose_link", AsyncMock(return_value=Link("Movie 2024", "https://yts.example/m"))), \
             patch.object(ctx.scraper, "fetch_page", AsyncMock(return_value=page)), \
             patch.object(yts, "_alpine_json", return_value=None), \
             patch.object(yts, "_torrent_links", return_value=[release]), \
             patch.object(yts, "_choose_release", AsyncMock(return_value=release)):
            req = run(yts.run(ctx, args))
        self.assertEqual(req.url, "magnet:?xt=urn:btih:abc")
        self.assertEqual(req.kind, "media")


if __name__ == "__main__":
    unittest.main()
