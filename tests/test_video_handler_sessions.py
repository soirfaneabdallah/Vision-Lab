"""Tests de l'identité et de l'isolation des sessions vidéo."""
import unittest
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

    def test_reset_session_does_not_mutate_state_when_save_guard_fails(self):
        handler_stub = type(
            "HandlerStub", (), {"session_save_guard": staticmethod(lambda: False)}
        )()
        self.assertFalse(VideoHandler._reset_session(handler_stub))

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
