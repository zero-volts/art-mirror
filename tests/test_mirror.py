"""Manual mirror loop contract tests without SDL or camera hardware."""

import unittest
from unittest.mock import Mock, patch

from art_mirror.capture import CaptureError, PixelFormat, VideoFrame
from art_mirror.mirror import MirrorApplication, MirrorQuit
from art_mirror.renderer import RendererError


class MirrorTests(unittest.TestCase):
    def setUp(self):
        self.capture, self.renderer = Mock(), Mock()
        self.frame = VideoFrame(2, 2, PixelFormat.RGBA32, 8, bytes(16), 0)
        self.app = MirrorApplication(self.capture, self.renderer)

    def test_one_frame_then_quit(self):
        self.capture.read_frame.side_effect = [self.frame, MirrorQuit()]
        report = self.app.run(10)
        self.assertEqual((report.frames, report.reason), (1, "window_closed"))
        self.renderer.present_frame.assert_called_once_with(self.frame)
        self.capture.shutdown.assert_called_once()
        self.renderer.shutdown.assert_called_once()

    def test_no_frame_then_quit(self):
        self.capture.read_frame.side_effect = [None, MirrorQuit()]
        with patch("art_mirror.mirror.time.sleep") as sleep:
            report = self.app.run(10)
        self.assertEqual(report.frames, 0)
        self.renderer.present_frame.assert_not_called()
        sleep.assert_called_once_with(0.005)

    def test_interrupt_keeps_report(self):
        self.capture.read_frame.side_effect = [self.frame, KeyboardInterrupt()]
        report = self.app.run(10)
        self.assertEqual((report.frames, report.reason), (1, "interrupted"))
        self.renderer.shutdown.assert_called_once()

    def test_failure_closes_both(self):
        self.capture.read_frame.side_effect = CaptureError("Camera disconnected")
        with self.assertRaisesRegex(CaptureError, "disconnected"):
            self.app.run(10)
        self.capture.shutdown.assert_called_once()
        self.renderer.shutdown.assert_called_once()

    def test_renderer_failure_closes_both(self):
        self.capture.read_frame.return_value = self.frame
        self.renderer.present_frame.side_effect = RendererError("Render failed")
        with self.assertRaisesRegex(RendererError, "Render failed"):
            self.app.run(10)
        self.capture.shutdown.assert_called_once()
        self.renderer.shutdown.assert_called_once()

    def test_partial_initialization_closes_both(self):
        self.capture.initialize.side_effect = CaptureError("Open failed")
        with self.assertRaises(CaptureError):
            self.app.run(10)
        self.capture.shutdown.assert_called_once()
        self.renderer.shutdown.assert_called_once()

    def test_no_frame_timeout(self):
        self.capture.read_frame.return_value = None
        with patch("art_mirror.mirror.time.monotonic", side_effect=[0, 0, 3, 3]):
            with self.assertRaisesRegex(CaptureError, "three seconds"):
                self.app.run(10)
        self.renderer.shutdown.assert_called_once()

    def test_duration_and_report(self):
        self.capture.read_frame.return_value = self.frame
        with patch("art_mirror.mirror.time.monotonic", side_effect=[0, 0, 1, 1, 2, 2]):
            report = self.app.run(2)
        self.assertEqual((report.frames, report.reason, report.elapsed_seconds),
                         (1, "duration_reached", 2))

    def test_relative_camera_delay_uses_deltas_not_epoch(self):
        later = VideoFrame(2, 2, PixelFormat.RGBA32, 8, bytes(16), 80_000_000)
        self.capture.read_frame.side_effect = [self.frame, later, MirrorQuit()]
        timestamps = Mock(side_effect=[100_000_000, 166_000_000])
        report = MirrorApplication(self.capture, self.renderer, camera_timestamp=timestamps).run(10)
        self.assertEqual(report.relative_capture_delay_ms, 14.0)
        self.assertEqual(report.max_relative_capture_delay_ms, 14.0)

    def test_invalid_camera_timestamps_disable_relative_metric(self):
        self.capture.read_frame.side_effect = [self.frame, self.frame, MirrorQuit()]
        timestamps = Mock(side_effect=[100, 0])
        report = MirrorApplication(self.capture, self.renderer, camera_timestamp=timestamps).run(10)
        self.assertIsNone(report.relative_capture_delay_ms)
        self.assertIsNone(report.max_relative_capture_delay_ms)

    def test_invalid_duration_does_not_initialize(self):
        with self.assertRaises(ValueError):
            self.app.run(0)
        self.renderer.initialize.assert_not_called()
