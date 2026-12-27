"""Tests de persistance des sessions lors des changements de stockage."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from fishid.core.session_persistence import persist_session_snapshot, session_signature


class SessionPersistenceTests(unittest.TestCase):

    def test_signature_changes_when_existing_tracks_receive_more_observations(self):
        registry = SimpleNamespace(
            tracks={"track-1": {"frames": 4, "votes": {"Poisson": [0.8]}}},
            untracked=0,
        )
        first = session_signature(registry, "session-1")
        registry.tracks["track-1"]["frames"] += 3
        second = session_signature(registry, "session-1")
        self.assertNotEqual(first, second)
        self.assertEqual(first[1], second[1])
        self.assertEqual(first[2], 4)
        self.assertEqual(second[2], 7)

    def test_signature_changes_when_untracked_observations_increase(self):
        registry = SimpleNamespace(tracks={}, untracked=1)
        first = session_signature(registry, "session-1")
        registry.untracked += 1
        second = session_signature(registry, "session-1")
        self.assertNotEqual(first, second)

    def test_persists_registry_and_registers_session_in_active_project(self):
        registry = SimpleNamespace(
            tracks={"track-1": object()}, source="capture.mp4",
            summary=Mock(return_value={"track_count": 1}),
        )
        history = Mock()
        projects = Mock()
        stats_builder = Mock(return_value={"count": 1})

        saved = persist_session_snapshot(
            registry=registry, session_prefix="session-123",
            session_history=history, active_project={"project_id": "project-123"},
            project_manager=projects, stats_builder=stats_builder, mode="waste",
        )

        self.assertTrue(saved)
        stats_builder.assert_called_once_with({"track_count": 1})
        history.add_session.assert_called_once_with(
            "capture.mp4", {"count": 1}, {}, source_session_id="session-123",
            mode="waste",
        )
        projects.register_resource.assert_called_once_with(
            "project-123", "sessions", "session-123",
            label="capture.mp4", verified=True,
        )

    def test_persists_legacy_session_without_active_project(self):
        registry = SimpleNamespace(
            tracks={"track-1": object()}, source="legacy.mp4",
            summary=lambda: {"track_count": 1},
        )
        history = Mock()
        projects = Mock()
        saved = persist_session_snapshot(
            registry=registry, session_prefix="session-legacy",
            session_history=history, active_project=None,
            project_manager=projects,
            stats_builder=lambda summary: {"count": summary["track_count"]},
        )
        self.assertTrue(saved)
        history.add_session.assert_called_once()
        projects.register_resource.assert_not_called()

    def test_empty_registry_does_not_create_empty_session(self):
        registry = SimpleNamespace(tracks={}, source="", summary=Mock())
        history = Mock()
        projects = Mock()
        stats_builder = Mock()
        saved = persist_session_snapshot(
            registry=registry, session_prefix="",
            session_history=history, active_project={"project_id": "project-123"},
            project_manager=projects, stats_builder=stats_builder,
        )
        self.assertFalse(saved)
        history.add_session.assert_not_called()
        projects.register_resource.assert_not_called()
        stats_builder.assert_not_called()

    def test_persistence_errors_propagate_to_prevent_storage_switch(self):
        registry = SimpleNamespace(
            tracks={"track-1": object()}, source="capture.mp4",
            summary=lambda: {"track_count": 1},
        )
        history = Mock()
        history.add_session.side_effect = OSError("disk full")
        with self.assertRaisesRegex(OSError, "disk full"):
            persist_session_snapshot(
                registry=registry, session_prefix="session-123",
                session_history=history, active_project=None,
                project_manager=Mock(), stats_builder=lambda summary: {"count": 1},
            )


if __name__ == "__main__":
    unittest.main()
