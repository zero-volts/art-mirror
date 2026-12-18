"""Test real-motion orchestration with deterministic capture and observations."""

import unittest
from unittest.mock import patch
from pathlib import Path

from art_mirror.capture import CaptureError, PixelFormat, VideoFrame
from art_mirror.detection import DetectorError, PresenceObservation
from art_mirror.gallery import Gallery
from art_mirror.interactive import InteractiveQuit
from art_mirror.motion_application import MotionApplication
from art_mirror.state_machine import Mode, Presence
from test_interactive import Clock, FakeRenderer


class FakeDetector:
    def __init__(self, clock):
        self.clock = clock
        self.resets = 0
        self.observe_presence = lambda mode: (
            Presence.PRESENT if 1 <= clock() < 3 else Presence.ABSENT
        )

    def reset(self):
        self.resets += 1

    def observe(self, frame, *, mode):
        presence = self.observe_presence(mode)
        return None if presence is None else PresenceObservation(presence, frame.received_at_ns)


class SessionCapture:
    def __init__(self, owner, mode):
        self.owner, self.mode = owner, mode
        self.active = False

    def initialize(self):
        assert self.owner.active is None, "Overlapping camera sessions"
        self.active = True
        self.owner.active = self
        self.owner.events.append(("open", self.mode, self.owner.clock()))
        if self.owner.fail_open(self.mode):
            raise CaptureError("Open failed")

    def read_frame(self):
        self.owner.clock.sleep(0.095)
        if self.owner.fail_read(self.mode):
            raise CaptureError("Disconnected")
        if self.owner.no_frames(self.mode):
            return None
        width = 1 if self.mode is Mode.GALLERY else 2
        return VideoFrame(width, 1, PixelFormat.RGBA32, width * 4,
                          bytes(width * 4), round(self.owner.clock() * 1e9))

    def shutdown(self):
        if self.active:
            self.active = False
            self.owner.active = None
            self.owner.events.append(("close", self.mode, self.owner.clock()))
            self.owner.renderer.events.append("camera_close")


class MotionApplicationTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.renderer = FakeRenderer(self.clock)
        self.detector = FakeDetector(self.clock)
        self.paths = [Path(name) for name in ("a.jpg", "b.jpg", "c.jpg")]
        self.gallery = Gallery(self.paths, order="sequential")
        self.events = []
        self.active = None
        self.fail_open = self.fail_read = self.no_frames = lambda mode: False
        self.pump = lambda _: None
        self.frame_widths = []
        present = self.renderer.present_frame

        def record(frame):
            self.frame_widths.append(frame.width)
            present(frame)

        self.renderer.present_frame = record

    def run_session(self, duration=14, interval=5, **kwargs):
        app = MotionApplication(
            self.gallery, self.renderer, lambda mode: SessionCapture(self, mode),
            self.detector, interval, pump=self.pump, clock=self.clock, sleep=self.clock.sleep, **kwargs,
        )
        return app.run(duration)

    def opened(self):
        return [mode for action, mode, _ in self.events if action == "open"]

    def test_switches_single_camera_and_restores_artwork_then_full_interval(self):
        self.assertEqual(self.run_session(), 0)
        self.assertEqual(self.opened(), [Mode.GALLERY, Mode.MIRROR, Mode.GALLERY])
        self.assertEqual([action for action, _, _ in self.events], ["open", "close"] * 3)
        self.assertEqual([p for p, _ in self.renderer.art], [self.paths[0], self.paths[0], self.paths[1]])
        restored, next_art = [t for _, t in self.renderer.art[1:]]
        self.assertAlmostEqual(restored, 7, delta=0.2)
        self.assertAlmostEqual(next_art - restored, 5, delta=0.11)
        self.assertTrue(self.frame_widths)
        self.assertEqual(set(self.frame_widths), {2})
        self.assertGreaterEqual(self.renderer.frames[0], 1.5)
        self.assertIsNone(self.active)
        self.assertEqual(self.renderer.events[-2:], ["camera_close", "renderer_close"])
        self.assertGreaterEqual(self.detector.resets, 4)

    def test_diagnostics_does_not_change_switches_and_summarizes_session(self):
        import json
        with self.assertLogs("art_mirror.motion_diagnostics", level="INFO") as logs:
            self.assertEqual(self.run_session(diagnostics=True), 0)
        self.assertEqual(self.opened(), [Mode.GALLERY, Mode.MIRROR, Mode.GALLERY])
        self.assertEqual([p for p, _ in self.renderer.art], [self.paths[0], self.paths[0], self.paths[1]])
        summary = json.loads(logs.output[-1].split("Motion diagnostics summary: ", 1)[1])
        self.assertEqual(summary["entries_confirmed"], 1)
        self.assertEqual(summary["entries_presented"], 1)
        self.assertIn("gallery", summary["phases"])
        self.assertIn("mirror", summary["phases"])
        self.assertIn("switch_to_mirror", summary["phases"])
        self.assertIn("switch_to_gallery", summary["phases"])

    def test_motion_in_mirror_restarts_absence_confirmation(self):
        self.detector.observe_presence = lambda mode: (
            Presence.PRESENT if 1 <= self.clock() < 3 or 6 <= self.clock() < 6.5 else Presence.ABSENT)
        self.assertEqual(self.run_session(duration=12), 0)
        self.assertAlmostEqual(self.renderer.art[1][1], 10.5, delta=0.2)

    def test_short_entry_does_not_switch_camera(self):
        self.detector.observe_presence = lambda mode: (
            Presence.PRESENT if 1 <= self.clock() < 1.3 else Presence.ABSENT)
        self.assertEqual(self.run_session(duration=6), 0)
        self.assertEqual(self.opened(), [Mode.GALLERY])
        self.assertFalse(self.renderer.frames)
        self.assertEqual([p for p, _ in self.renderer.art], self.paths[:2])

    def test_no_camera_at_start_keeps_gallery(self):
        self.fail_open = lambda mode: True
        self.assertEqual(self.run_session(duration=11), 0)
        self.assertEqual(self.opened(), [Mode.GALLERY])
        self.assertEqual([p for p, _ in self.renderer.art], self.paths)

    def test_failed_mirror_open_keeps_gallery_and_original_deadline(self):
        self.fail_open = lambda mode: mode is Mode.MIRROR
        self.assertEqual(self.run_session(duration=11), 0)
        self.assertEqual(self.opened(), [Mode.GALLERY, Mode.MIRROR])
        self.assertFalse(self.renderer.frames)
        self.assertEqual([p for p, _ in self.renderer.art], self.paths)
        self.assertAlmostEqual(self.renderer.art[1][1], 5, delta=0.11)

    def test_no_mirror_frame_keeps_gallery(self):
        self.no_frames = lambda mode: mode is Mode.MIRROR
        self.assertEqual(self.run_session(duration=11), 0)
        self.assertFalse(self.renderer.frames)
        self.assertEqual([p for p, _ in self.renderer.art], self.paths)

    def test_unplug_in_mirror_restores_then_continues_gallery(self):
        self.fail_read = lambda mode: mode is Mode.MIRROR and self.clock() >= 3
        self.assertEqual(self.run_session(duration=10), 0)
        self.assertEqual(self.opened(), [Mode.GALLERY, Mode.MIRROR])
        self.assertEqual([p for p, _ in self.renderer.art], [self.paths[0], self.paths[0], self.paths[1]])
        self.assertAlmostEqual(self.renderer.art[1][1], 3, delta=0.15)

    def test_detector_loss_in_mirror_without_fresh_evidence(self):
        for lost in (None, Presence.UNKNOWN):
            with self.subTest(lost=lost):
                self.setUp()
                self.detector.observe_presence = lambda mode: (
                    lost if self.clock() >= 3 else Presence.PRESENT)
                self.assertEqual(self.run_session(duration=10), 0)
                self.assertEqual(self.opened(), [Mode.GALLERY, Mode.MIRROR])
                self.assertEqual(self.renderer.art[1][0], self.paths[0])
                self.assertAlmostEqual(self.renderer.art[1][1], 6, delta=0.2)

    def test_detector_exception_falls_back(self):
        def fail(mode):
            raise DetectorError("Analysis failed")
        self.detector.observe_presence = fail
        self.assertEqual(self.run_session(duration=6), 0)
        self.assertEqual(self.opened(), [Mode.GALLERY])
        self.assertEqual([p for p, _ in self.renderer.art], self.paths[:2])

    def test_no_detector_never_opens_camera(self):
        self.detector = None
        self.assertEqual(self.run_session(duration=6), 0)
        self.assertEqual(self.opened(), [])
        self.assertEqual([p for p, _ in self.renderer.art], self.paths[:2])

    def test_quit_releases_camera_before_renderer(self):
        def quit_now(capture):
            if self.clock() >= 2:
                raise InteractiveQuit()
        self.pump = quit_now
        self.assertEqual(self.run_session(), 0)
        self.assertEqual(self.renderer.events[-2:], ["camera_close", "renderer_close"])

    def test_opencv_models_drive_real_gate_switches(self):
        from test_opencv_detector import HAS_OPENCV, scene
        from art_mirror.opencv_detector import OpenCVBackgroundDetector, OPENCV_DETECTORS
        if not HAS_OPENCV:
            self.skipTest("Optional OpenCV unavailable")

        def read(capture):
            self.clock.sleep(0.245)
            ms = round(self.clock() * 1000)
            foreground = (150 if (ms // 250) % 2 else 10) if 8000 <= ms < 11000 else 80
            width = 160 if capture.mode is Mode.GALLERY else 320
            height = 120 if capture.mode is Mode.GALLERY else 240
            return scene(ms, foreground=foreground, large=ms >= 9000, width=width, height=height)

        for backend in OPENCV_DETECTORS:
            with self.subTest(backend=backend):
                self.setUp()
                self.detector = OpenCVBackgroundDetector(backend=backend)
                with patch.object(SessionCapture, "read_frame", read):
                    self.assertEqual(self.run_session(duration=18, interval=30,
                                                     initial_detector_timeout_seconds=12), 0)
                self.assertEqual(self.opened(), [Mode.GALLERY, Mode.MIRROR, Mode.GALLERY])
                self.assertGreaterEqual(self.renderer.frames[0], 9.5)
                self.assertEqual(set(self.frame_widths), {320})
                self.assertEqual([p for p, _ in self.renderer.art], [self.paths[0]] * 2)

    def test_initial_calibration_grace_does_not_extend_no_frame_watchdog(self):
        self.no_frames = lambda mode: True
        self.assertEqual(self.run_session(duration=8, initial_detector_timeout_seconds=12), 0)
        closed = [t for action, _, t in self.events if action == "close"]
        self.assertAlmostEqual(closed[0], 3, delta=0.2)

    def test_initial_calibration_grace_expires_on_unknown(self):
        self.detector.observe_presence = lambda mode: Presence.UNKNOWN
        self.assertEqual(self.run_session(duration=15, initial_detector_timeout_seconds=12), 0)
        closed = [t for action, _, t in self.events if action == "close"]
        self.assertAlmostEqual(closed[0], 12, delta=0.2)

    def test_second_gallery_open_failure_does_not_restore_twice(self):
        self.fail_open = lambda mode: mode is Mode.GALLERY and self.opened().count(mode) > 1
        self.assertEqual(self.run_session(), 0)
        self.assertEqual(self.opened(), [Mode.GALLERY, Mode.MIRROR, Mode.GALLERY])
        self.assertEqual([p for p, _ in self.renderer.art], [self.paths[0], self.paths[0], self.paths[1]])

    def test_video_render_failure_remains_fatal(self):
        self.renderer.fail_video = True
        self.assertEqual(self.run_session(), 1)
        self.assertEqual(self.renderer.events[-2:], ["camera_close", "renderer_close"])


if __name__ == "__main__":
    unittest.main()
