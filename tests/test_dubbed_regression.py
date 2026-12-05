import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from rich.console import Console

sys.path.insert(0, str(Path(__file__).resolve().parent))
from regression_support import quiet_console

import eiga_ext_dubbed as dubbed
from eiga_cli.api import Link
from eiga_cli.api.errors import NoResultsError
from eiga_cli.extensions.context import ExtensionAccess


def args(query="dub", year=None):
    return type("Args", (), {"search": [query], "year": year})()


def extension_context(moviesda=None, isaidub=None):
    modules = {"moviesda": moviesda, "isaidub": isaidub}
    return SimpleNamespace(extensions=ExtensionAccess(modules), console=quiet_console(),
                           http=object(), scraper=object(), cache=object())


def source(dubbed_movies=None, failure=None, source_movies=None, source_failure=None):
    module = Mock()
    module._dubbed_movies = AsyncMock(return_value=dubbed_movies or [], side_effect=failure)
    module.list_dubbed_for_dependency = AsyncMock(
        return_value=source_movies or [], side_effect=source_failure)
    return module


class DubbedRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_merges_sources_and_labels_each_result(self):
        moviesda = source(dubbed_movies=[Link("Indian Dub", "https://moviesda.test/indian/")])
        isaidub = source(source_movies=[Link("Overseas Dub", "https://isaidub.test/overseas/")])
        ctx = extension_context(moviesda, isaidub)
        choose = AsyncMock(side_effect=lambda _message, links, labels=None: links[0])
        with patch.object(dubbed, "choose_link", choose), \
             patch.object(dubbed, "resolve_chain", AsyncMock(
                 return_value=Link("Indian Dub", "https://cdn.example/indian.mp4"))):
            request = await dubbed.run(ctx, args())

        self.assertEqual(["[Moviesda] Indian Dub", "[Isaidub] Overseas Dub"],
                         choose.await_args.kwargs["labels"])
        self.assertEqual("https://cdn.example/indian.mp4", request.url)

    async def test_duplicate_titles_from_both_sources_are_preserved(self):
        moviesda = source(dubbed_movies=[Link("Virus", "https://moviesda.test/virus/")])
        isaidub = source(source_movies=[Link("Virus", "https://isaidub.test/virus/")])
        ctx = extension_context(moviesda, isaidub)
        choose = AsyncMock(side_effect=lambda _message, links, labels=None: links[0])
        with patch.object(dubbed, "choose_link", choose), \
             patch.object(dubbed, "resolve_chain", AsyncMock(
                 return_value=Link("Virus", "https://cdn.example/virus.mp4"))):
            await dubbed.run(ctx, args("virus"))

        self.assertEqual(["[Moviesda] Virus", "[Isaidub] Virus"],
                         choose.await_args.kwargs["labels"])

    async def test_partial_source_failure_warns_and_keeps_working_source(self):
        moviesda = source(failure=RuntimeError("offline"))
        isaidub = source(source_movies=[Link("Avatar", "https://isaidub.test/avatar/")])
        output = io.StringIO()
        ctx = extension_context(moviesda, isaidub)
        ctx.console = Console(file=output, force_terminal=False, width=200)
        choose = AsyncMock(side_effect=lambda _message, links, labels=None: links[0])
        with patch.object(dubbed, "choose_link", choose), \
             patch.object(dubbed, "resolve_chain", AsyncMock(
                 return_value=Link("Avatar", "https://cdn.example/avatar.mp4"))):
            request = await dubbed.run(ctx, args("avatar"))

        self.assertEqual(["[Isaidub] Avatar"], choose.await_args.kwargs["labels"])
        self.assertEqual("https://cdn.example/avatar.mp4", request.url)
        self.assertIn("Moviesda", output.getvalue())
        self.assertIn("offline", output.getvalue())

    async def test_no_results_from_either_source_raises(self):
        ctx = extension_context(source(), source())
        with self.assertRaisesRegex(NoResultsError, "No dubbed movies found"):
            await dubbed.run(ctx, args())

    async def test_both_sources_failing_raises_no_results(self):
        ctx = extension_context(source(failure=RuntimeError("moviesda down")),
                                source(source_failure=RuntimeError("isaidub down")))
        with self.assertRaisesRegex(NoResultsError, "No dubbed movies found"):
            await dubbed.run(ctx, args())

    async def test_missing_dependency_raises_clear_error(self):
        ctx = SimpleNamespace(extensions=ExtensionAccess({}), console=quiet_console(),
                              http=object(), scraper=object(), cache=object())
        with self.assertRaisesRegex(NoResultsError, "requires moviesda and isaidub"):
            await dubbed.run(ctx, args())

    async def test_search_query_is_required(self):
        ctx = extension_context(source(), source())
        with self.assertRaisesRegex(ValueError, "Enter a movie title"):
            await dubbed.run(ctx, args(""))


if __name__ == "__main__":
    unittest.main()
