"""Tests du journal local d'événements Vision Lab."""
import csv
import logging
import tempfile
import unittest
from pathlib import Path

from fishid.core.event_log import EventLogHandler, EventLogStore


class EventLogStoreTests(unittest.TestCase):
    def test_append_read_filter_and_csv_export(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = EventLogStore(temporary)
            store.append("INFO", "visionlab.video", "Vidéo chargée", {"frame_count": 12})
            store.append("ERROR", "visionlab.model", "Échec modèle", {"model": "detector"})
            errors = store.read(level="ERROR")
            self.assertEqual(len(errors), 1)
            self.assertEqual(errors[0]["message"], "Échec modèle")
            self.assertEqual(len(store.read(search="VIDÉO")), 1)

            destination = Path(temporary) / "events.csv"
            store.export_csv(destination, errors)
            with destination.open("r", encoding="utf-8-sig", newline="") as stream:
                row = next(csv.DictReader(stream))
            self.assertEqual(row["level"], "ERROR")
            self.assertIn("detector", row["context"])

    def test_error_filter_includes_critical_events(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = EventLogStore(temporary)
            store.append("ERROR", "test", "Erreur")
            store.append("CRITICAL", "test", "Erreur critique")
            self.assertEqual(
                {event["level"] for event in store.read(level="ERROR")},
                {"ERROR", "CRITICAL"},
            )

    def test_malformed_lines_are_ignored(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = EventLogStore(temporary)
            store.path.write_text("{bad json}\n", encoding="utf-8")
            store.append("WARNING", "visionlab", "Avertissement")
            self.assertEqual([item["message"] for item in store.read()], ["Avertissement"])

    def test_rotation_keeps_bounded_history(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = EventLogStore(temporary, max_bytes=1024, backups=2)
            for index in range(30):
                store.append("INFO", "test", f"event-{index}-" + "x" * 120)
            self.assertTrue(store.path.exists())
            self.assertTrue(store.path.with_name("events.jsonl.1").exists())
            self.assertLessEqual(len(store.read(limit=100)), 30)

    def test_standard_logging_warnings_are_forwarded(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = EventLogStore(temporary)
            handler = EventLogHandler(store)
            logger = logging.getLogger(f"test.eventlog.{id(self)}")
            logger.setLevel(logging.WARNING)
            logger.addHandler(handler)
            try:
                logger.warning("Avertissement capturé")
            finally:
                logger.removeHandler(handler)
                handler.close()
            events = store.read()
            self.assertEqual(events[0]["level"], "WARNING")
            self.assertEqual(events[0]["message"], "Avertissement capturé")


if __name__ == "__main__":
    unittest.main()
