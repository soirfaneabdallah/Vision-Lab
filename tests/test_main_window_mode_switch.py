"""Tests du changement de mode sans mélange de sessions vidéo."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fishid.main_window import MainWindow


class MainWindowModeSwitchTests(unittest.TestCase):
    def _make_window_stub(self):
        return SimpleNamespace(
            app_settings={"mode": "fish"},
            video_handler=SimpleNamespace(
                current_mode="fish",
                new_session=Mock(return_value=True),
            ),
            detections_panel=Mock(),
            viewer=Mock(),
            _current_model_class_names=Mock(return_value=["Poisson"]),
            app_status=Mock(),
            _log_event=Mock(),
        )

    def test_mode_switch_saves_old_session_before_changing_pipeline(self):
        window = self._make_window_stub()

        def close_old_session():
            self.assertEqual(window.app_settings["mode"], "fish")
            self.assertEqual(window.video_handler.current_mode, "fish")
            return True

        window.video_handler.new_session.side_effect = close_old_session

        with patch("fishid.main_window.save_settings") as save_settings:
            MainWindow._set_mode(window, "Déchets")

        self.assertEqual(window.app_settings["mode"], "waste")
        self.assertEqual(window.video_handler.current_mode, "waste")
        window.video_handler.new_session.assert_called_once()
        window.detections_panel.set_mode.assert_called_once_with("waste")
        window.viewer.set_class_names.assert_called_once_with(["Poisson"])
        save_settings.assert_called_once_with(window.app_settings)

    def test_mode_switch_is_cancelled_if_old_session_cannot_be_saved(self):
        window = self._make_window_stub()
        window.video_handler.new_session.return_value = False

        with patch("fishid.main_window.save_settings") as save_settings:
            MainWindow._set_mode(window, "waste")

        self.assertEqual(window.app_settings["mode"], "fish")
        self.assertEqual(window.video_handler.current_mode, "fish")
        window.detections_panel.set_mode.assert_not_called()
        window.viewer.set_class_names.assert_not_called()
        save_settings.assert_not_called()
        window.app_status.set_ready.assert_called_once()


if __name__ == "__main__":
    unittest.main()
