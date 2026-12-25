"""Tests du filtrage de classes pour les détecteurs génériques."""

import unittest

from fishid.core.model_compatibility import filter_generic_detections


class TestGenericDetectorFiltering(unittest.TestCase):
    def setUp(self):
        self.detections = [
            {"class_name": "person", "class_id": 0},
            {"class_name": "fish", "class_id": 1},
            {"class_name": "bottle", "class_id": 2},
            {"class_name": "dog", "class_id": 3},
            {"class_name": "banana", "class_id": 4},
            {"class_name": "wine glass", "class_id": 5},
        ]

    def test_fish_mode_keeps_only_fish_detections(self):
        result = filter_generic_detections(self.detections, "fish")
        self.assertEqual([item["class_name"] for item in result], ["fish"])

    def test_waste_mode_keeps_only_relevant_generic_candidates(self):
        result = filter_generic_detections(self.detections, "waste")
        self.assertEqual(
            [item["class_name"] for item in result],
            ["bottle", "banana", "wine glass"],
        )

    def test_french_mode_aliases_are_supported(self):
        fish = filter_generic_detections(self.detections, "poissons")
        waste = filter_generic_detections(self.detections, "déchets")
        self.assertEqual([item["class_name"] for item in fish], ["fish"])
        self.assertEqual(len(waste), 3)

    def test_unknown_mode_returns_no_generic_detections(self):
        self.assertEqual(
            filter_generic_detections(self.detections, "unknown"),
            [],
        )

    def test_invalid_detection_entries_are_ignored(self):
        result = filter_generic_detections(
            [None, "fish", {"class_name": "Fish"}],
            "fish",
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["class_name"], "Fish")


if __name__ == "__main__":
    unittest.main()
