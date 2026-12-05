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
import eiga_ext_isaidub as isaidub


def run(coro):
    return asyncio.run(coro)


class IsaidubExtensionTests(unittest.TestCase):
    def test_registers_command(self):
        reg = Mock()
        isaidub.register(reg)
        kwargs = reg.add_command.call_args.kwargs
        self.assertEqual(kwargs["name"], "isaidub")
        self.assertIn("english", kwargs["aliases"])

    def test_english_mode_uses_english_list(self):
        ctx = Mock()
        ctx.settings = {"domains": {"site": "https://isaidub.example"}, "endpoints": {}, "junk_titles": []}
        args = argparse.Namespace(search=["Avatar"], year="2009", english=True, dubbed=False)
        movie = Link("Avatar", "https://isaidub.example/movie")
        media = Link("Avatar 720p", "https://cdn.example/avatar.mp4", "https://isaidub.example/movie")
        with patch.object(isaidub, "_list_english", AsyncMock(return_value=([movie], []))) as listed, \
             patch.object(isaidub, "choose_link", AsyncMock(return_value=movie)), \
             patch.object(isaidub, "resolve_chain", AsyncMock(return_value=media)):
            req = run(isaidub.run(ctx, args))
        listed.assert_awaited_once()
        self.assertEqual(req.url, "https://cdn.example/avatar.mp4")


if __name__ == "__main__":
    unittest.main()
