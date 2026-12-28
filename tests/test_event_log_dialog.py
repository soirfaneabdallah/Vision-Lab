"""Tests d'interface du journal des événements et de la navigation vidéo."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from fishid.ui.event_log_dialog import EventLogDialog


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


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


def test_video_event_details_enable_explicit_navigation(qapp):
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
        assert dialog.table.columnCount() == 6
        assert dialog.table.horizontalHeaderItem(2).text() == "Type"
        assert dialog.table.item(0, 2).text() == "track_exited"
        assert dialog.table.item(0, 4).text() == "42"
        assert "session-1" in dialog.details_view.toPlainText()
        assert dialog.navigate_button.isEnabled()

        dialog.navigate_button.click()
        assert activated == [event]
    finally:
        dialog.close()


def test_non_video_log_does_not_offer_video_navigation(qapp):
    event = {
        "timestamp": "2026-12-28T00:00:00+00:00",
        "level": "ERROR",
        "logger": "visionlab.model",
        "message": "Échec du chargement du modèle",
        "context": {"model": "detector.onnx"},
    }
    dialog = EventLogDialog(None, FakeEventStore([event]), lambda _event: None)
    try:
        assert not dialog.navigate_button.isEnabled()
        assert "detector.onnx" in dialog.details_view.toPlainText()
    finally:
        dialog.close()
