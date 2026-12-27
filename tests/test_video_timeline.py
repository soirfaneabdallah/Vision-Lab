"""Tests des conversions temporelles et de navigation image par image."""
import unittest

from fishid.controllers.video_timeline import (
    frame_to_milliseconds,
    milliseconds_to_frame,
)


class VideoTimelineConversionTests(unittest.TestCase):
    def test_frame_conversion_round_trips_fractional_frame_rates(self):
        for fps in (23.976, 29.97, 59.94):
            for frame_index in (0, 1, 2, 100, 1000, 10000):
                timestamp = frame_to_milliseconds(frame_index, fps)
                self.assertLessEqual(abs(milliseconds_to_frame(timestamp, fps) - frame_index), 1)

    def test_frame_to_milliseconds_uses_rounding_not_truncation(self):
        self.assertEqual(frame_to_milliseconds(1, 30.0), 33)
        self.assertEqual(frame_to_milliseconds(2, 30.0), 67)

    def test_invalid_frame_rate_is_rejected(self):
        with self.assertRaises(ValueError):
            frame_to_milliseconds(1, 0)
        with self.assertRaises(ValueError):
            milliseconds_to_frame(10, -1)

    def test_negative_inputs_are_clamped(self):
        self.assertEqual(frame_to_milliseconds(-5, 25.0), 0)
        self.assertEqual(milliseconds_to_frame(-100, 25.0), 0)


class FrameStepPauseTests(unittest.TestCase):
    def test_frame_step_pauses_active_playback(self):
        from fishid.controllers.video_timeline import _pause_playback_for_frame_step

        class Handler:
            is_playing = True

            def pause_processing(self):
                self.is_playing = False
                return True

        handler = Handler()
        self.assertTrue(_pause_playback_for_frame_step(handler))
        self.assertFalse(handler.is_playing)

    def test_frame_step_does_not_pause_an_already_paused_handler(self):
        from fishid.controllers.video_timeline import _pause_playback_for_frame_step

        class Handler:
            is_playing = False

            def pause_processing(self):
                raise AssertionError("pause_processing ne doit pas être appelé")

        self.assertTrue(_pause_playback_for_frame_step(Handler()))

    def test_frame_step_aborts_when_pause_fails(self):
        from fishid.controllers.video_timeline import _pause_playback_for_frame_step

        class Handler:
            is_playing = True

            def pause_processing(self):
                return False

        self.assertFalse(_pause_playback_for_frame_step(Handler()))


if __name__ == "__main__":
    unittest.main()
