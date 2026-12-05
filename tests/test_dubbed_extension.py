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
import eiga_ext_dubbed as dubbed


def run(coro):
    return asyncio.run(coro)


class DubbedExtensionTests(unittest.TestCase):
    def test_combines_sources_and_resolves_selected(self):
        moviesda = Mock()
        moviesda._dubbed_movies = AsyncMock(return_value=[Link("Leo", "https://m.example/leo")])
        isaidub = Mock()
        isaidub.list_dubbed_for_dependency = AsyncMock(return_value=[Link("Avatar", "https://i.example/avatar")])
        ctx = Mock()
        ctx.extensions.get.side_effect = lambda name: {"moviesda": moviesda, "isaidub": isaidub}.get(name)
        args = argparse.Namespace(search=["a"], year=None)
        selected = Link("Leo", "https://m.example/leo")
        media = Link("Leo 720p", "https://cdn.example/leo.mp4", "https://m.example/leo")
        with patch.object(dubbed, "choose_link", AsyncMock(return_value=selected)) as choose, \
             patch.object(dubbed, "resolve_chain", AsyncMock(return_value=media)):
            req = run(dubbed.run(ctx, args))
        labels = choose.await_args.kwargs["labels"]
        self.assertIn("[Moviesda] Leo", labels)
        self.assertIn("[Isaidub] Avatar", labels)
        self.assertEqual(req.url, "https://cdn.example/leo.mp4")

    def test_registers_command(self):
        reg = Mock()
        dubbed.register(reg)
        kwargs = reg.add_command.call_args.kwargs
        self.assertEqual(kwargs["name"], "dubbed")
        self.assertEqual(kwargs["aliases"], ())


    def test_partial_failure_still_returns_other_source(self):
        moviesda = Mock()
        moviesda._dubbed_movies = AsyncMock(side_effect=RuntimeError("boom"))
        isaidub = Mock()
        isaidub.list_dubbed_for_dependency = AsyncMock(return_value=[Link("Avatar", "https://i.example/avatar")])
        ctx = Mock()
        ctx.extensions.get.side_effect = lambda name: {"moviesda": moviesda, "isaidub": isaidub}.get(name)
        args = argparse.Namespace(search=["avatar"], year=None)
        selected = Link("Avatar", "https://i.example/avatar")
        media = Link("Avatar 720p", "https://cdn.example/avatar.mp4", "https://i.example/avatar")
        with patch.object(dubbed, "choose_link", AsyncMock(return_value=selected)) as choose, \
             patch.object(dubbed, "resolve_chain", AsyncMock(return_value=media)):
            req = run(dubbed.run(ctx, args))
        labels = choose.await_args.kwargs["labels"]
        self.assertEqual(labels, ["[Isaidub] Avatar"])
        self.assertEqual(req.url, "https://cdn.example/avatar.mp4")


if __name__ == "__main__":
    unittest.main()
