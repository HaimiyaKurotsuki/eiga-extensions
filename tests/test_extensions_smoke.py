import unittest
from pathlib import Path

from eiga_cli.extensions.loader import load_extensions


class ExtensionSmokeTests(unittest.TestCase):
    def test_repo_extensions_load(self):
        root = Path(__file__).resolve().parents[1]
        result = load_extensions(root)
        by_id = {e.manifest.id: e for e in result.extensions}
        for ext_id in ["moviesda", "isaidub", "dubbed", "yts", "anime"]:
            self.assertIn(ext_id, by_id)
            self.assertEqual(by_id[ext_id].status, "ok", by_id[ext_id].error)
        self.assertIn("moviesda", result.registry.commands)
        self.assertIn("isaidub", result.registry.commands)
        self.assertIn("dubbed", result.registry.commands)
        self.assertIn("yts", result.registry.commands)
        self.assertIn("anime", result.registry.commands)
        self.assertEqual(result.registry.aliases.get("tamil"), "moviesda")
        self.assertEqual(result.registry.aliases.get("english"), "isaidub")
        self.assertEqual(result.registry.aliases.get("ani"), "anime")
        for ext_id in ["moviesda", "isaidub", "dubbed", "yts", "anime"]:
            self.assertIn(ext_id, result.registry.search_providers)
        self.assertTrue(result.registry.search_providers["dubbed"].aggregate)
        self.assertEqual(result.registry.search_providers["yts"].year_mode, "text")
        anime_provider = result.registry.search_providers["anime"]
        self.assertEqual(anime_provider.year_mode, "text")
        self.assertTrue(callable(anime_provider.resolve))


if __name__ == "__main__":
    unittest.main()
