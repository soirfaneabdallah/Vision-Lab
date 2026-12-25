import math
import tempfile
import unittest
from types import SimpleNamespace as NS

from fishid.core.ecology import analyse, to_history_stats
from fishid.core.session_history import SessionHistory


def obs(track, name, conf=0.9):
    return NS(track_key=track, class_name=name, confidence=conf)


class EcologyTest(unittest.TestCase):
    def test_repeated_detections_count_once(self):
        report = analyse([obs(1, "A")] * 50 + [obs(2, "B")])
        self.assertEqual(report.counts, {"A": 1, "B": 1})
        self.assertAlmostEqual(report.shannon, math.log(2))
        self.assertAlmostEqual(report.pielou, 1.0)

    def test_empty_video(self):
        report = analyse([])
        self.assertEqual(report.total_tracks, 0)
        self.assertIsNone(report.shannon)

    def test_vote_and_unidentified(self):
        report = analyse([obs(1, "A", .4), obs(1, "B", .9), obs(2, "Inconnu")])
        self.assertEqual(report.counts, {"B": 1})
        self.assertEqual(report.unidentified_tracks, 1)
        self.assertIsNone(report.pielou)

    def test_persistence_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            stats = to_history_stats(analyse([obs(1, "A"), obs(2, "B")]))
            SessionHistory(folder).add_session("v.mp4", stats, {})
            saved = SessionHistory(folder).load()[0]["stats"]
            self.assertEqual(saved["total_detections"], 2)
            self.assertAlmostEqual(saved["shannon"], math.log(2))


if __name__ == "__main__":
    unittest.main()
