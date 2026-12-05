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
from eiga_cli.api.errors import NoResultsError
import eiga_ext_moviesda as moviesda


def run(coro):
    return asyncio.run(coro)


class MoviesdaExtensionTests(unittest.TestCase):
    def test_registers_command(self):
        reg = Mock()
        moviesda.register(reg)
        reg.add_command.assert_called_once()
        kwargs = reg.add_command.call_args.kwargs
        self.assertEqual(kwargs["name"], "moviesda")
        self.assertIn("tamil", kwargs["aliases"])

    def test_run_selects_and_resolves(self):
        ctx = Mock()
        ctx.settings = {"domains": {"site": "https://moviesda.example"}, "endpoints": {}, "junk_titles": []}
        args = argparse.Namespace(search=["Leo"], year="2023", latest=False)
        movie = Link("Leo", "https://moviesda.example/movie")
        media = Link("Leo 720p", "https://cdn.example/leo.mp4", "https://moviesda.example/movie")
        with patch.object(moviesda, "_list_movies", AsyncMock(return_value=([movie], [], "https://moviesda.example/"))), \
             patch.object(moviesda, "choose_link", AsyncMock(return_value=movie)) as choose, \
             patch.object(moviesda, "resolve_chain", AsyncMock(return_value=media)):
            req = run(moviesda.run(ctx, args))
        choose.assert_awaited_once()
        self.assertEqual(req.url, "https://cdn.example/leo.mp4")
        self.assertEqual(req.title, "Leo")

    def test_no_results_raises(self):
        ctx = Mock()
        ctx.settings = {"domains": {"site": "https://moviesda.example"}, "endpoints": {}, "junk_titles": []}
        args = argparse.Namespace(search=["Missing"], year="2023", latest=False)
        with patch.object(moviesda, "_list_movies", AsyncMock(return_value=([], [], "https://moviesda.example/"))):
            with self.assertRaises(NoResultsError):
                run(moviesda.run(ctx, args))


if __name__ == "__main__":
    unittest.main()
