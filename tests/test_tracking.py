import math
import unittest
from types import SimpleNamespace as NS

from fishid.core.ecology import analyse
from fishid.core.track_registry import TrackRegistry, TrackStitcher, attach_tracks


def obs(key, name="A", ms=0):
    return NS(track_key=key, class_name=name, confidence=0.9, timestamp_ms=ms)


class TrackingTest(unittest.TestCase):
    def test_disappeared_tracks_stay_counted(self):
        registry = TrackRegistry()
        registry.add([obs(("v", 0, 1)), obs(("v", 0, 2), "B")], "v")
        registry.add([obs(("v", 0, 1))] , "v")
        registry.add([], "v")
        self.assertEqual((len(registry.tracks), len(registry.visible)), (2, 0))
        self.assertAlmostEqual(analyse(registry.summary()).shannon, math.log(2))

    def test_no_identifier_is_never_counted(self):
        registry = TrackRegistry()
        registry.add([obs(None)] * 5, "v")
        self.assertEqual((len(registry.tracks), registry.untracked), (0, 5))

    def test_identifiers_come_only_from_tracker(self):
        raw = [{"bbox": [0, 0, 10, 10]}, {"bbox": [50, 50, 60, 60]}]
        attach_tracks(raw, [{"bbox": [0, 0, 10, 10], "track_id": 7}])
        self.assertEqual([item["track_id"] for item in raw], [7, None])

    def test_brief_loss_keeps_identity(self):
        stitcher = TrackStitcher()
        for track_id, box, now, expected in ((1, [0, 0, 100, 60], 0, 1),
                                             (2, [20, 0, 120, 60], 500, 1),
                                             (3, [600, 300, 700, 360], 900, 3),
                                             (4, [600, 300, 700, 360], 9000, 4)):
            item = {"bbox": box, "track_id": track_id}
            stitcher.apply([item], now)
            self.assertEqual(item["track_id"], expected)


if __name__ == "__main__":
    unittest.main()
