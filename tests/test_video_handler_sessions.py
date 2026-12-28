"""Tests de l'identité et de l'isolation des sessions vidéo."""
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from datetime import datetime as RealDateTime
from unittest.mock import patch

from fishid.controllers.video_handler import VideoHandler, _new_session_prefix


class VideoHandlerSessionIdentityTests(unittest.TestCase):
    def test_session_save_guard_accepts_missing_or_successful_callback(self):
        self.assertTrue(VideoHandler._session_save_allowed(
            type("HandlerStub", (), {"session_save_guard": None})()
        ))
        self.assertTrue(VideoHandler._session_save_allowed(
            type("HandlerStub", (), {"session_save_guard": staticmethod(lambda: True)})()
        ))

    def test_session_save_guard_rejects_failed_or_raising_callback(self):
        self.assertFalse(VideoHandler._session_save_allowed(
            type("HandlerStub", (), {"session_save_guard": staticmethod(lambda: False)})()
        ))
        def fail():
            raise OSError("disk full")
        self.assertFalse(VideoHandler._session_save_allowed(
            type("HandlerStub", (), {"session_save_guard": staticmethod(fail)})()
        ))

    def test_save_guard_reports_blocked_source_change(self):
        error_signal = Mock()
        handler_stub = SimpleNamespace(
            session_save_guard=lambda: False,
            error_occurred=error_signal,
        )
        self.assertFalse(VideoHandler._session_save_allowed(handler_stub))
        error_signal.emit.assert_called_once_with(
            "Changement de source annulé : la session actuelle n'a pas pu être sauvegardée."
        )

    def test_reset_session_does_not_mutate_state_when_save_guard_fails(self):
        handler_stub = type(
            "HandlerStub", (),
            {
                "session_save_guard": staticmethod(lambda: False),
                "_session_save_allowed": lambda self: False,
            },
        )()
        self.assertFalse(VideoHandler._reset_session(handler_stub))

    def test_session_reset_preserves_active_playback_state(self):
        registry = Mock()
        duplicate_checker = Mock()
        event_detector = Mock()
        handler_stub = SimpleNamespace(
            _session_save_allowed=lambda: True,
            session_ending=Mock(),
            registry=registry,
            _labels={"old": object()},
            _trails={"old": []},
            _overlay=[("old",)],
            _tracker=object(),
            _segment=4,
            event_detector=event_detector,
            _clock=0.0,
            detections_history=[object()],
            _last_detection_objects=[object()],
            _frame_counter=12,
            _session_started_at=None,
            session_prefix="old-session",
            duplicate_checker=duplicate_checker,
            save_mode="best",
            is_processing=True,
            is_playing=True,
        )

        self.assertTrue(VideoHandler._reset_session(handler_stub))

        registry.reset.assert_called_once()
        handler_stub.session_ending.emit.assert_called_once()
        event_detector.reset.assert_called_once_with(segment=0)
        self.assertEqual(handler_stub._labels, {})
        self.assertEqual(handler_stub._trails, {})
        self.assertEqual(handler_stub._overlay, [])
        self.assertIsNone(handler_stub._tracker)
        self.assertEqual(handler_stub._frame_counter, 0)
        self.assertNotEqual(handler_stub.session_prefix, "old-session")
        self.assertTrue(handler_stub.is_processing)
        self.assertTrue(handler_stub.is_playing)

    def test_load_video_does_not_close_current_source_when_session_save_fails(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as candidate:
            file_reader = Mock()
            handler_stub = SimpleNamespace(
                session_save_guard=lambda: False,
                _session_save_allowed=lambda: False,
                stop_processing=Mock(),
                video_reader_cam=Mock(),
                video_reader_file=file_reader,
                current_reader="existing-reader",
                current_source_name="existing-source",
                error_occurred=Mock(),
            )
            loaded = VideoHandler.load_video(handler_stub, candidate.name)

        self.assertFalse(loaded)
        handler_stub.stop_processing.assert_not_called()
        file_reader.close.assert_not_called()
        self.assertEqual(handler_stub.current_reader, "existing-reader")
        self.assertEqual(handler_stub.current_source_name, "existing-source")

    def test_process_single_image_restores_video_reader_when_analysis_fails(self):
        reader = object()
        error_signal = Mock()
        handler_stub = SimpleNamespace(
            current_reader=reader,
            current_source_name="video.mp4",
            _advance_tracking_segment=Mock(),
            _frame_counter=0,
            current_frame_idx=0,
            _analyse_frame=Mock(side_effect=RuntimeError("inference failed")),
            error_occurred=error_signal,
        )

        import numpy as np
        result = VideoHandler.process_single_image(
            handler_stub,
            np.zeros((8, 8, 3), dtype=np.uint8),
            "image.png",
        )

        self.assertEqual(result, [])
        self.assertIs(handler_stub.current_reader, reader)
        error_signal.emit.assert_called_once_with(
            "Erreur pendant l'analyse de l'image : inference failed"
        )

    def test_close_shuts_down_background_classification_executor(self):
        executor = Mock()
        handler_stub = SimpleNamespace(
            stop_processing=Mock(),
            video_reader_file=Mock(),
            video_reader_cam=Mock(),
            _executor=executor,
        )

        VideoHandler.close(handler_stub)

        handler_stub.stop_processing.assert_called_once_with()
        handler_stub.video_reader_file.close.assert_called_once_with()
        handler_stub.video_reader_cam.close.assert_called_once_with()
        executor.shutdown.assert_called_once_with(
            wait=False,
            cancel_futures=True,
        )

    def test_session_prefixes_are_unique_even_at_the_same_timestamp(self):
        fixed_time = RealDateTime(2026, 12, 27, 17, 0, 0, 123456)
        with patch("fishid.controllers.video_handler.datetime") as mocked_datetime:
            mocked_datetime.now.return_value = fixed_time
            first = _new_session_prefix()
            second = _new_session_prefix()

        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith("session_20261227_170000_123456_"))
        self.assertTrue(second.startswith("session_20261227_170000_123456_"))
        self.assertRegex(first, r"^session_[0-9]{8}_[0-9]{6}_[0-9]{6}_[0-9a-f]{8}$")
        self.assertRegex(second, r"^session_[0-9]{8}_[0-9]{6}_[0-9]{6}_[0-9a-f]{8}$")


if __name__ == "__main__":
    unittest.main()
