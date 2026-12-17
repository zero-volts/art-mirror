"""Integrated mode policy tests with simulated time, capture and renderer."""

import unittest
from pathlib import Path

from art_mirror.capture import CaptureError, VideoFrame, PixelFormat
from art_mirror.gallery import Gallery
from art_mirror.interactive import InteractiveApplication, InteractiveQuit
from art_mirror.renderer import InvalidImageError, RendererError
from art_mirror.state_machine import Presence


class Clock:
    now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, delay):
        self.now += delay


class FakeRenderer:
    def __init__(self, clock):
        self.clock = clock
        self.art = []
        self.frames = []
        self.events = []
        self.black = []
        self.invalid = set()
        self.fail_video = False
        self.load_delay = 0

    def initialize(self):
        self.events.append("renderer_open")

    def present_image(self, path):
        if path in self.invalid:
            raise InvalidImageError("Artwork unavailable")
        self.clock.sleep(self.load_delay)
        self.art.append((path, self.clock()))

    def present_frame(self, frame):
        if self.fail_video:
            raise RendererError("Video presentation failed")
        self.frames.append(self.clock())

    def present_black(self):
        self.black.append(self.clock())

    def shutdown(self):
        self.events.append("renderer_close")


class FakeCapture:
    def __init__(self, clock, renderer):
        self.clock, self.renderer = clock, renderer
        self.opens = []
        self.closes = []
        self.open_error = False
        self.fail_at = float("inf")
        self.no_frames = False

    def initialize(self):
        self.opens.append(self.clock())
        if self.open_error:
            raise CaptureError("No camera")

    def read_frame(self):
        self.clock.sleep(0.095)
        if self.clock() >= self.fail_at:
            raise CaptureError("Disconnected")
        if self.no_frames:
            return None
        return VideoFrame(1, 1, PixelFormat.RGBA32, 4, bytes(4), 0)

    def shutdown(self):
        self.closes.append(self.clock())
        self.renderer.events.append("camera_close")


class InteractiveTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.paths = [Path("a.jpg"), Path("b.jpg"), Path("c.jpg")]
        self.gallery = Gallery(self.paths, order="sequential")
        self.renderer = FakeRenderer(self.clock)
        self.capture = FakeCapture(self.clock, self.renderer)
        self.windows = [(2, 7)]
        self.pump = lambda active: None

    def observe(self, elapsed):
        return Presence.PRESENT if any(a <= elapsed < b for a, b in self.windows) else Presence.ABSENT

    def run_session(self, duration=20, interval=5):
        app = InteractiveApplication(
            self.gallery, self.renderer, self.capture, interval,
            observe=self.observe, pump=self.pump, clock=self.clock, sleep=self.clock.sleep
        )
        return app.run(duration)

    def test_restore_same_artwork_restart_full_interval_and_keep_order(self):
        self.assertEqual(self.run_session(), 0)
        self.assertEqual([p for p, _ in self.renderer.art], self.paths[:1] * 2 + self.paths[1:2])
        first, restored, next_art = [t for _, t in self.renderer.art]
        self.assertEqual(first, 0)
        self.assertGreaterEqual(restored, 11)
        self.assertAlmostEqual(next_art - restored, 5, delta=0.11)
        self.assertTrue(self.renderer.frames)
        self.assertGreaterEqual(self.renderer.frames[0], 3)
        self.assertLess(self.renderer.frames[-1], restored)
        self.assertEqual(self.renderer.events, ["renderer_open", "camera_close", "renderer_close"])
        self.assertEqual(len(self.capture.opens), 1)

    def test_gallery_only_never_opens_camera(self):
        self.windows = []
        self.assertEqual(self.run_session(duration=12), 0)
        self.assertEqual(self.capture.opens, [])
        self.assertEqual(self.capture.closes, [])
        self.assertEqual([p for p, _ in self.renderer.art], self.paths)

    def test_short_presence_does_not_enter_mirror_or_reset_gallery(self):
        self.windows = [(2, 2.5)]
        self.assertEqual(self.run_session(duration=7), 0)
        self.assertEqual(self.renderer.frames, [])
        self.assertEqual([p for p, _ in self.renderer.art], self.paths[:2])
        self.assertAlmostEqual(self.renderer.art[1][1], 5, delta=0.11)
        self.assertEqual(len(self.capture.closes), 1)

    def test_camera_open_failure_latches_gallery_only(self):
        self.capture.open_error = True
        self.windows = [(2, 7), (10, 12)]
        with self.assertLogs("art_mirror.interactive", level="WARNING") as logs:
            self.assertEqual(self.run_session(duration=13), 0)
        self.assertIn("No camera", logs.output[0])
        self.assertEqual(len(self.capture.opens), 1)
        self.assertEqual(len(self.capture.closes), 1)
        self.assertEqual(self.renderer.frames, [])
        self.assertEqual([p for p, _ in self.renderer.art], self.paths)

    def test_camera_disconnection_restores_immediately_and_restarts_interval(self):
        self.capture.fail_at = 5
        self.assertEqual(self.run_session(duration=12), 0)
        self.assertEqual([p for p, _ in self.renderer.art], [self.paths[0], self.paths[0], self.paths[1]])
        restored = self.renderer.art[1][1]
        self.assertAlmostEqual(restored, 5, delta=0.2)
        self.assertAlmostEqual(self.renderer.art[2][1] - restored, 5, delta=0.11)
        self.assertEqual(len(self.capture.opens), 1)

    def test_camera_failure_from_event_pump_restores_gallery(self):
        def pump(active):
            if active and self.clock() >= 5:
                raise CaptureError("Selected camera disconnected")
        self.pump = pump
        self.assertEqual(self.run_session(duration=12), 0)
        self.assertAlmostEqual(self.renderer.art[1][1], 5, delta=0.2)
        self.assertEqual(self.renderer.art[1][0], self.paths[0])
        self.assertEqual(len(self.capture.opens), 1)

    def test_open_camera_without_frames_never_enters_mirror(self):
        self.capture.no_frames = True
        self.assertEqual(self.run_session(duration=12), 0)
        self.assertFalse(self.renderer.frames)
        self.assertEqual([p for p, _ in self.renderer.art], self.paths)
        self.assertEqual(len(self.capture.opens), 1)
        self.assertAlmostEqual(self.capture.closes[0] - self.capture.opens[0], 3, delta=0.2)

    def test_camera_stops_delivering_during_mirror(self):
        read = self.capture.read_frame
        def stop_frames():
            if self.clock() >= 5:
                self.capture.no_frames = True
            return read()
        self.capture.read_frame = stop_frames
        self.assertEqual(self.run_session(duration=14), 0)
        self.assertTrue(self.renderer.frames)
        self.assertEqual(self.renderer.art[1][0], self.paths[0])
        self.assertAlmostEqual(self.renderer.art[1][1], 8, delta=0.25)

    def test_multiple_normal_sessions_reopen_camera(self):
        self.windows = [(1, 3), (9, 11)]
        self.assertEqual(self.run_session(duration=18, interval=30), 0)
        self.assertEqual(len(self.capture.opens), 2)
        self.assertEqual(len(self.capture.closes), 2)
        self.assertEqual([p for p, _ in self.renderer.art], [self.paths[0]] * 3)

    def test_invalid_restored_artwork_is_discarded(self):
        def invalidate(active):
            if self.clock() >= 5:
                self.renderer.invalid.add(self.paths[0])
        self.pump = invalidate
        self.assertEqual(self.run_session(duration=18), 0)
        self.assertEqual([p for p, _ in self.renderer.art], self.paths)
        self.assertNotEqual(self.gallery.current, self.paths[0])

    def test_empty_gallery_restores_black(self):
        self.gallery = Gallery([])
        self.assertEqual(self.run_session(duration=13), 0)
        self.assertEqual(len(self.renderer.black), 2)
        self.assertTrue(self.renderer.frames)

    def test_single_image_stays_after_restore(self):
        self.gallery = Gallery(self.paths[:1])
        self.assertEqual(self.run_session(duration=25), 0)
        self.assertEqual([p for p, _ in self.renderer.art], self.paths[:1] * 2)

    def test_restored_artwork_timer_counts_from_completed_presentation(self):
        self.renderer.load_delay = 0.25
        self.assertEqual(self.run_session(duration=19), 0)
        self.assertAlmostEqual(self.renderer.art[2][1] - self.renderer.art[1][1], 5.25, delta=0.11)

    def test_quit_during_mirror_closes_camera_first(self):
        def quit_now(active):
            if self.clock() >= 5:
                raise InteractiveQuit()
        self.pump = quit_now
        self.assertEqual(self.run_session(), 0)
        self.assertEqual(self.renderer.events, ["renderer_open", "camera_close", "renderer_close"])

    def test_video_renderer_failure_is_fatal_not_camera_fallback(self):
        self.renderer.fail_video = True
        self.assertEqual(self.run_session(), 1)
        self.assertEqual(self.renderer.events, ["renderer_open", "camera_close", "renderer_close"])

    def test_interrupt_closes_camera_first(self):
        def interrupt(active):
            if active:
                raise KeyboardInterrupt()
        self.pump = interrupt
        self.assertEqual(self.run_session(), 130)
        self.assertEqual(self.renderer.events, ["renderer_open", "camera_close", "renderer_close"])


if __name__ == "__main__":
    unittest.main()
