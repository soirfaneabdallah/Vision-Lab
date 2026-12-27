"""Tests du changement centralisé de dossier de sortie."""
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fishid.main_window import MainWindow


class OutputDirectorySwitchTests(unittest.TestCase):
    def _make_window_stub(self, current_dir):
        return SimpleNamespace(
            app_settings={
                "output_dir": current_dir,
                "active_project_id": "project-1",
            },
            _save_session=Mock(return_value=True),
            video_handler=SimpleNamespace(
                new_session=Mock(return_value=True),
                session_history="old-history",
            ),
            duplicate_checker=Mock(),
            experiment_store="old-experiments",
            annotation_store="old-annotations",
            session_history="old-history",
            history_handler="old-handler",
            shell=SimpleNamespace(history="old-history", refresh=Mock()),
            active_project={"project_id": "project-1"},
            _configure_event_log=Mock(),
            analysis_manager=SimpleNamespace(load_detections=Mock()),
            _refresh_views=Mock(),
            app_status=SimpleNamespace(set_ready=Mock()),
            _log_event=Mock(),
        )

    def test_switch_updates_all_stores_after_saving_current_session(self):
        with tempfile.TemporaryDirectory() as root:
            old_dir = os.path.join(root, "old")
            new_dir = os.path.join(root, "new")
            os.makedirs(old_dir)
            window = self._make_window_stub(old_dir)
            experiment_store = object()
            annotation_store = object()
            history = object()
            history_handler = object()

            with (
                patch("fishid.main_window.ExperimentStore", return_value=experiment_store),
                patch("fishid.main_window.AnnotationStore", return_value=annotation_store),
                patch("fishid.main_window.SessionHistory", return_value=history),
                patch("fishid.main_window.HistoryHandler", return_value=history_handler),
                patch("fishid.main_window.save_settings") as save_settings,
                patch("fishid.main_window.QMessageBox.warning") as warning,
            ):
                switched = MainWindow._apply_output_dir(window, new_dir)

            target = os.path.abspath(new_dir)
            self.assertTrue(switched)
            window._save_session.assert_called_once()
            window.video_handler.new_session.assert_called_once()
            window.duplicate_checker.set_output_dir.assert_called_once_with(target)
            self.assertEqual(window.experiment_store, experiment_store)
            self.assertEqual(window.annotation_store, annotation_store)
            self.assertEqual(window.session_history, history)
            self.assertEqual(window.video_handler.session_history, history)
            self.assertEqual(window.history_handler, history_handler)
            self.assertEqual(window.shell.history, history)
            self.assertIsNone(window.active_project)
            self.assertNotIn("active_project_id", window.app_settings)
            self.assertEqual(window.app_settings["output_dir"], target)
            window._configure_event_log.assert_called_once_with(target)
            window.analysis_manager.load_detections.assert_called_once_with(
                [], annotation_records={}
            )
            window._refresh_views.assert_called_once()
            window.shell.refresh.assert_called_once()
            save_settings.assert_called_once_with(window.app_settings)
            warning.assert_not_called()

    def test_same_directory_is_a_no_op(self):
        with tempfile.TemporaryDirectory() as root:
            window = self._make_window_stub(root)

            switched = MainWindow._apply_output_dir(window, root)

            self.assertTrue(switched)
            window._save_session.assert_not_called()
            window.video_handler.new_session.assert_not_called()
            window.duplicate_checker.set_output_dir.assert_not_called()

    def test_save_failure_keeps_existing_storage(self):
        with tempfile.TemporaryDirectory() as root:
            old_dir = os.path.join(root, "old")
            new_dir = os.path.join(root, "new")
            os.makedirs(old_dir)
            window = self._make_window_stub(old_dir)
            window._save_session.return_value = False

            with (
                patch("fishid.main_window.ExperimentStore", return_value=object()),
                patch("fishid.main_window.AnnotationStore", return_value=object()),
                patch("fishid.main_window.SessionHistory", return_value=object()),
                patch("fishid.main_window.QMessageBox.warning") as warning,
            ):
                switched = MainWindow._apply_output_dir(window, new_dir)

            self.assertFalse(switched)
            window.video_handler.new_session.assert_not_called()
            window.duplicate_checker.set_output_dir.assert_not_called()
            self.assertEqual(window.app_settings["output_dir"], old_dir)
            self.assertEqual(window.session_history, "old-history")
            warning.assert_called_once()


if __name__ == "__main__":
    unittest.main()
