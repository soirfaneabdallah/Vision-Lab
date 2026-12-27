"""Tests for uncertainty ranking and active-learning review queues."""
import csv
import tempfile
import unittest
from pathlib import Path

from fishid.core.active_learning import export_review_queue, rank_uncertain_samples


class ActiveLearningTests(unittest.TestCase):
    def test_least_confidence_ranks_low_confidence_first_and_skips_invalid(self):
        result = rank_uncertain_samples([
            {"image": "a.jpg", "confidence": 0.95, "y_pred": "fish"},
            {"image": "b.jpg", "confidence": 0.40, "y_pred": "coral"},
            {"image": "c.jpg", "confidence": 1.4},
            {"image": "d.jpg"},
        ])
        self.assertEqual([item["image"] for item in result["selected"]], ["b.jpg", "a.jpg"])
        self.assertEqual(result["candidate_count"], 2)
        self.assertEqual(result["skipped_count"], 2)

    def test_entropy_uses_probability_distribution(self):
        result = rank_uncertain_samples([
            {"sample_id": "certain", "probabilities": [0.99, 0.01]},
            {"sample_id": "uncertain", "probabilities": [0.5, 0.5]},
        ], strategy="entropy")
        self.assertEqual(result["selected"][0]["sample_id"], "uncertain")
        self.assertAlmostEqual(result["selected"][0]["uncertainty_score"], 1.0)


    def test_abstentions_are_ranked_as_maximally_uncertain(self):
        result = rank_uncertain_samples([
            {"sample_id": "known", "confidence": 0.5, "y_pred": "fish"},
            {"sample_id": "abstain", "y_pred": "__abstain__"},
        ])
        self.assertEqual(result["selected"][0]["sample_id"], "abstain")
        self.assertEqual(result["selected"][0]["uncertainty_score"], 1.0)

    def test_duplicate_samples_are_selected_only_once(self):
        result = rank_uncertain_samples([
            {"sample_id": "same", "confidence": 0.3},
            {"sample_id": "same", "confidence": 0.1},
        ])
        self.assertEqual(len(result["selected"]), 1)
        self.assertEqual(result["skipped_count"], 1)

    def test_diversity_selects_different_embedding_regions(self):
        result = rank_uncertain_samples([
            {"sample_id": "a", "confidence": 0.2, "embedding": [1.0, 0.0]},
            {"sample_id": "b", "confidence": 0.21, "embedding": [0.99, 0.01]},
            {"sample_id": "c", "confidence": 0.3, "embedding": [-1.0, 0.0]},
        ], limit=2, diversity_weight=0.8)
        self.assertTrue(result["diversity_applied"])
        self.assertEqual([item["sample_id"] for item in result["selected"]], ["a", "c"])

    def test_diversity_is_disabled_when_embeddings_are_incomplete(self):
        result = rank_uncertain_samples([
            {"sample_id": "a", "confidence": 0.2, "embedding": [1.0, 0.0]},
            {"sample_id": "b", "confidence": 0.3},
        ], diversity_weight=0.5)
        self.assertFalse(result["diversity_applied"])
        self.assertEqual(result["selected"][0]["sample_id"], "a")

    def test_review_queue_is_written_as_utf8_csv(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "review.csv"
            export_review_queue(path, [{
                "rank": 1, "sample_id": "image-1", "image": "poisson.jpg",
                "predicted_class": "Poisson", "confidence": 0.4,
                "uncertainty_score": 0.6, "strategy": "least_confidence",
                "selection_reason": "À vérifier",
            }])
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                row = next(csv.DictReader(stream))
            self.assertEqual(row["selection_reason"], "À vérifier")
            self.assertEqual(row["image"], "poisson.jpg")

    def test_invalid_parameters_are_rejected(self):
        with self.assertRaises(ValueError):
            rank_uncertain_samples([], strategy="unknown")
        with self.assertRaises(ValueError):
            rank_uncertain_samples([], diversity_weight=1.5)
        with self.assertRaises(ValueError):
            rank_uncertain_samples([], limit=0)


if __name__ == "__main__":
    unittest.main()
