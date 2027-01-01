import json
import unittest
from pathlib import Path

from crossword_engine.grid import build_grid
from crossword_engine.learning import calibration_loss, default_profile, interval_distance, update
from crossword_engine.player import audit_player_view, build_view


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "tests" / "fixtures" / "sample_puzzle.json"


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.puzzle = json.loads(SAMPLE.read_text(encoding="utf-8"))

    def test_target_interval_metric(self):
        self.assertEqual(interval_distance(5), 0)
        self.assertEqual(interval_distance(6), 0)
        self.assertEqual(interval_distance(4), 1)
        self.assertAlmostEqual(calibration_loss({"sports_fan": 5, "entertainment_fan": 6, "current_affairs_fan": 4}), 1 / 3)

    def test_smoothing_uses_attempts_only_and_is_bounded(self):
        profile = default_profile()
        updated, entry = update(profile, self.puzzle)
        self.assertEqual(updated["rounds_seen"], 1)
        self.assertIn("metric", entry)
        for values in updated["persona_topic_success"].values():
            self.assertTrue(all(0.10 <= value <= 0.90 for value in values.values()))

    def test_legitimate_news_text_and_revealed_crossing_are_allowed(self):
        view = build_view(self.puzzle, "sports_fan", {"2D"})
        view["words"][0]["headline"] = "A headline may contain TRAILER legitimately"
        audit_player_view(view, self.puzzle["words"], {"2D"})

    def test_grid_search_reproduces_eight_connected_runs(self):
        candidates = [{"answer": word["answer"], "topic": word["topic"], "source": word["source"],
                       "clue_basis": word["clue"]} for word in self.puzzle["words"]]
        layout = build_grid(candidates, max_nodes=500_000)
        self.assertEqual(len(layout["runs"]), 8)
        self.assertEqual(len(layout["grid"]), 9)

    def test_grid_search_preserves_learned_candidate_order(self):
        candidates = [{"answer": word["answer"], "topic": word["topic"],
                       "source": word["source"], "clue_basis": word["clue"]}
                      for word in self.puzzle["words"]]
        layout = build_grid(candidates, max_nodes=500_000)
        self.assertEqual(layout["placements"][0].candidate["answer"], candidates[0]["answer"])


if __name__ == "__main__":
    unittest.main()
