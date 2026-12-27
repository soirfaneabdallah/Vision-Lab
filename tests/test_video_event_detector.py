"""Tests for tracked-object lifecycle event detection."""
import unittest
from types import SimpleNamespace

from fishid.core.video_event_detector import TrackEventDetector


class TrackEventDetectorTests(unittest.TestCase):
    def test_emits_entry_then_confirmed_exit_after_missing_threshold(self):
        detector = TrackEventDetector(max_missing_observations=3)
        observation = SimpleNamespace(
            track_id=12, class_name="Poisson", bbox=[10, 20, 40, 60],
        )
        entered = detector.update([observation], 10, 400, segment=0)
        self.assertEqual([event["event_type"] for event in entered], ["track_entered"])
        self.assertEqual(entered[0]["track_id"], "12")

        self.assertEqual(detector.update([], 11, 440, segment=0), [])
        self.assertEqual(detector.update([], 12, 480, segment=0), [])
        exited = detector.update([], 13, 520, segment=0)
        self.assertEqual([event["event_type"] for event in exited], ["track_exited"])
        self.assertEqual(exited[0]["reason"], "missing_track")
        self.assertEqual(exited[0]["last_seen_frame"], 10)
        self.assertEqual(exited[0]["last_seen_timestamp_ms"], 400)

    def test_emits_classification_when_track_label_becomes_known(self):
        detector = TrackEventDetector()
        detector.update([{"track_id": 1, "class_name": "?", "bbox": [0, 0, 10, 10]}], 1, 40)
        events = detector.update(
            [{"track_id": 1, "class_name": "Thon", "bbox": [1, 1, 11, 11]}], 2, 80,
        )
        self.assertEqual([event["event_type"] for event in events], ["track_classified"])
        self.assertEqual(events[0]["previous_class"], "?")
        self.assertEqual(events[0]["class_name"], "Thon")

    def test_segment_change_resets_without_false_exit(self):
        detector = TrackEventDetector()
        detector.update([{"track_id": 1, "class_name": "Poisson"}], 10, 400, segment=0)
        events = detector.update([{"track_id": 2, "class_name": "Raie"}], 0, 0, segment=1)
        self.assertEqual([event["event_type"] for event in events], ["track_entered"])
        self.assertEqual(events[0]["track_id"], "2")

    def test_flush_closes_active_tracks_at_end_of_source(self):
        detector = TrackEventDetector()
        detector.update([{"track_id": 4, "class_name": "Poisson"}], 1, 40)
        events = detector.flush(20, 800, reason="video_end")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["reason"], "video_end")
        self.assertEqual(detector.flush(21, 840), [])

    def test_untracked_detections_do_not_generate_lifecycle_events(self):
        detector = TrackEventDetector()
        events = detector.update([{"class_name": "Poisson", "bbox": [1, 2, 3, 4]}], 1, 40)
        self.assertEqual(events, [])


if __name__ == "__main__":
    unittest.main()
