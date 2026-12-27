"""Tests de persistance et de mise à jour idempotente de l'historique."""
import json
import tempfile
import unittest
from pathlib import Path

from fishid.core.session_history import SessionHistory


class SessionHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.history = SessionHistory(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_same_source_session_updates_one_history_entry(self):
        first = self.history.add_session(
            "capture.mp4", {"total": 2}, {}, source_session_id="source-session-1"
        )
        second = self.history.add_session(
            "capture.mp4", {"total": 8}, {}, source_session_id="source-session-1"
        )
        entries = self.history.load()
        self.assertEqual(len(entries), 1)
        self.assertEqual(first["session_id"], second["session_id"])
        self.assertEqual(entries[0]["stats"]["total_detections"], 8)
        self.assertEqual(entries[0]["source_session_id"], "source-session-1")
        self.assertEqual(entries[0]["images_dir"], first["images_dir"])

    def test_explicit_analysis_mode_is_saved_and_normalized(self):
        fish = self.history.add_session(
            "fish.mp4", {"total": 1}, {}, mode="fish"
        )
        waste = self.history.add_session(
            "waste.mp4", {"total": 2}, {}, mode="Déchets"
        )

        self.assertEqual(fish["mode"], "fish")
        self.assertEqual(waste["mode"], "waste")

    def test_legacy_sessions_without_source_id_remain_append_only(self):
        self.history.add_session("old-a.mp4", {"total": 1}, {})
        self.history.add_session("old-b.mp4", {"total": 2}, {})
        self.assertEqual(len(self.history.load()), 2)
        self.assertTrue(all("source_session_id" not in item for item in self.history.load()))

    def test_corrupt_history_is_backed_up_before_new_entry(self):
        history_path = Path(self.history.history_path)
        history_path.write_text("{broken", encoding="utf-8")
        self.history.add_session("recovered.mp4", {"total": 1}, {})
        self.assertEqual(len(self.history.load()), 1)
        backups = list(history_path.parent.glob("session_history.json.corrupt_*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "{broken")


if __name__ == "__main__":
    unittest.main()
