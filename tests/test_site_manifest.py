import tempfile
import unittest
from pathlib import Path

from tools.build_site_manifest import _real_source_urls, build_manifest


class SiteManifestTests(unittest.TestCase):
    def test_missing_experiment_is_blocked_without_seed_puzzles(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "docs"
            manifest = build_manifest(root, site)
            self.assertEqual(manifest["experiment"]["status"], "blocked")
            self.assertEqual(manifest["puzzles"], [])
            self.assertIsNone(manifest["baseline_results"])
            self.assertTrue(manifest["experiment"]["errors"])
            self.assertNotIn("sample", str(manifest))

    def test_placeholder_article_urls_are_rejected_for_public_data(self):
        errors = []
        puzzle = {"words": [{"id": "1A", "source": {"url": "https://example.com/story"}}]}
        _real_source_urls(puzzle, errors, "fixture")
        self.assertTrue(any("illustrative example.com" in error for error in errors))

    def test_real_article_url_shape_is_accepted(self):
        errors = []
        puzzle = {"words": [{"id": "1A", "source": {"url": "https://www.bbc.com/news/example-story"}}]}
        _real_source_urls(puzzle, errors, "fixture")
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()

