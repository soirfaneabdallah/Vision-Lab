"""Tests d'interface du journal des événements et de la navigation vidéo."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from fishid.ui.event_log_dialog import EventLogDialog


class FakeEventStore:
    def __init__(self, events):
        self.events = events

    def read(self, limit=1000, level=None, search=""):
        result = list(reversed(self.events))
        if level == "ERROR":
            result = [item for item in result if item.get("level") in {"ERROR", "CRITICAL"}]
        elif level:
            result = [item for item in result if item.get("level") == level]
        if search:
            needle = search.casefold()
            result = [
                item for item in result
                if needle in item.get("message", "").casefold()
                or needle in item.get("logger", "").casefold()
                or needle in str(item.get("context", {})).casefold()
            ]
        return result[:limit]

    def export_csv(self, path, events=None):
        return str(path)


class EventLogDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_video_event_details_enable_explicit_navigation(self):
        event = {
            "timestamp": "2026-12-28T00:00:00+00:00",
            "level": "INFO",
            "logger": "visionlab.application",
            "message": "Objet suivi disparu [track_exited]",
            "context": {
                "event_type": "track_exited",
                "track_id": "12",
                "last_seen_frame": 42,
                "last_seen_timestamp_ms": 1680,
                "session_prefix": "session-1",
            },
        }
        activated = []
        dialog = EventLogDialog(None, FakeEventStore([event]), activated.append)
        try:
            self.assertEqual(dialog.table.columnCount(), 6)
            self.assertEqual(dialog.table.horizontalHeaderItem(2).text(), "Type")
            self.assertEqual(dialog.table.item(0, 2).text(), "track_exited")
            self.assertEqual(dialog.table.item(0, 4).text(), "42")
            self.assertIn("session-1", dialog.details_view.toPlainText())
            self.assertTrue(dialog.navigate_button.isEnabled())

            dialog.navigate_button.click()
            self.assertEqual(activated, [event])
        finally:
            dialog.close()

    def test_non_video_log_does_not_offer_video_navigation(self):
        event = {
            "timestamp": "2026-12-28T00:00:00+00:00",
            "level": "ERROR",
            "logger": "visionlab.model",
            "message": "Échec du chargement du modèle",
            "context": {"model": "detector.onnx"},
        }
        dialog = EventLogDialog(None, FakeEventStore([event]), lambda _event: None)
        try:
            self.assertFalse(dialog.navigate_button.isEnabled())
            self.assertIn("detector.onnx", dialog.details_view.toPlainText())
        finally:
            dialog.close()


if __name__ == "__main__":
    unittest.main()
