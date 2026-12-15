import random
import unittest
from pathlib import Path

from art_mirror.app import Application
from art_mirror.config import Config
from art_mirror.gallery import Gallery
from art_mirror.renderer import InvalidImageError, RendererError, RendererEvent


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeRenderer:
    """Simulate presentations and event waits without SDL or real delays."""

    def __init__(self, clock, quit_at):
        self.clock = clock
        self.quit_at = quit_at
        self.attempts = []
        self.presentations = []
        self.black_count = 0
        self.waits = []
        self.initialize_count = 0
        self.shutdown_count = 0
        self.failures = {}
        self.load_seconds = 0.0
        self.max_wait_step = 0.25
        self.init_error = None
        self.wait_error = None
        self.shutdown_error = None
        self.visible = None

    def initialize(self):
        self.initialize_count += 1
        if self.init_error is not None:
            raise self.init_error

    def present_image(self, path):
        self.attempts.append((path, self.clock(), self.visible))
        self.clock.advance(self.load_seconds)
        if path in self.failures:
            raise self.failures[path]
        self.visible = path
        self.presentations.append((path, self.clock()))

    def present_black(self):
        self.black_count += 1
        self.visible = None

    def wait_event(self, timeout_ms):
        if not isinstance(timeout_ms, int) or not 0 <= timeout_ms <= 250:
            raise AssertionError(f"Invalid timeout: {timeout_ms}")
        self.waits.append(timeout_ms)
        if len(self.waits) > 5000:
            raise AssertionError("Event loop did not advance")
        if self.wait_error is not None:
            raise self.wait_error
        elapsed = min(timeout_ms / 1000, self.max_wait_step)
        if self.clock() + elapsed >= self.quit_at:
            self.clock.advance(max(0, self.quit_at - self.clock()))
            return RendererEvent.QUIT
        self.clock.advance(elapsed)
        return RendererEvent.NONE

    def shutdown(self):
        self.shutdown_count += 1
        if self.shutdown_error is not None:
            raise self.shutdown_error


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.paths = [Path(f"/images/painting_{i}.jpg") for i in range(3)]
        self.clock = FakeClock()

    def create_app(self, paths=None, interval=2.0, quit_at=6.1):
        self.gallery = Gallery(self.paths if paths is None else paths,
                               rng=random.Random(42))
        self.renderer = FakeRenderer(self.clock, quit_at)
        return Application(self.gallery, self.renderer, interval, clock=self.clock)

    def test_first_presentation_is_immediate_and_configured_interval_is_used(self):
        app = self.create_app(interval=2.125, quit_at=4.3)

        self.assertEqual(app.run(), 0)
        self.assertEqual([t for _, t in self.renderer.presentations],
                         [0.0, 2.125, 4.25])
        self.assertIn(125, self.renderer.waits)
        self.assertEqual(self.renderer.initialize_count, 1)
        self.assertEqual(self.renderer.shutdown_count, 1)

    def test_successful_presentations_log_each_actual_path_once(self):
        app = self.create_app(interval=1.0, quit_at=3.1)
        invalid = self.gallery.next_candidate()
        self.renderer.failures[invalid] = InvalidImageError("IMG_Load: malformed JPEG")

        with self.assertLogs("art_mirror.app", level="INFO") as logs:
            self.assertEqual(app.run(), 0)

        traces = [record.getMessage() for record in logs.records
                  if record.getMessage().startswith("Image presented:")]
        self.assertEqual(traces, [f"Image presented: {path}"
                                 for path, _ in self.renderer.presentations])
        self.assertGreaterEqual(len(traces), 3)
        self.assertTrue(all(str(invalid) not in trace for trace in traces))

    def test_default_interval_from_config_is_600_seconds(self):
        config = Config(images_directory=Path("/images"))
        app = self.create_app(interval=config.interval_seconds, quit_at=600.1)

        self.assertEqual(app.run(), 0)
        self.assertEqual([t for _, t in self.renderer.presentations], [0.0, 600.0])

    def test_deadline_starts_after_successful_presentation(self):
        app = self.create_app(interval=2.0, quit_at=5.1)
        self.renderer.load_seconds = 0.25

        self.assertEqual(app.run(), 0)
        self.assertEqual([t for _, t in self.renderer.presentations],
                         [0.25, 2.5, 4.75])

    def test_early_event_wakeups_do_not_shorten_image_duration(self):
        app = self.create_app(interval=1.125, quit_at=1.2)
        self.renderer.max_wait_step = 0.125

        self.assertEqual(app.run(), 0)
        self.assertEqual([t for _, t in self.renderer.presentations],
                         [0.0, 1.125])

    def test_large_finite_interval_does_not_overflow_timeout_conversion(self):
        app = self.create_app(interval=1e308, quit_at=0.5)

        self.assertEqual(app.run(), 0)
        self.assertEqual(self.renderer.waits, [250, 250])
        self.assertEqual(len(self.renderer.presentations), 1)

    def test_two_cycles_without_repetitions(self):
        app = self.create_app(interval=1.0, quit_at=5.1)

        self.assertEqual(app.run(), 0)
        shown = [path for path, _ in self.renderer.presentations]
        self.assertEqual(len(shown), 6)
        self.assertCountEqual(shown[:3], self.paths)
        self.assertCountEqual(shown[3:], self.paths)
        self.assertNotEqual(shown[2], shown[3])

    def test_quit_at_deadline_does_not_start_another_presentation(self):
        app = self.create_app(interval=2.0, quit_at=2.0)

        self.assertEqual(app.run(), 0)
        self.assertEqual(len(self.renderer.presentations), 1)
        self.assertEqual(self.renderer.shutdown_count, 1)

    def test_single_image_remains_visible_without_reloading(self):
        app = self.create_app(paths=self.paths[:1], quit_at=10.0)

        self.assertEqual(app.run(), 0)
        self.assertEqual(len(self.renderer.attempts), 1)
        self.assertEqual(self.renderer.black_count, 0)
        self.assertEqual(self.renderer.visible, self.paths[0])
        self.assertEqual(self.renderer.waits[-1], 250)

    def test_empty_gallery_presents_black_once_and_logs_diagnostic(self):
        app = self.create_app(paths=[], quit_at=3.0)

        with self.assertLogs("art_mirror.app", level="WARNING") as logs:
            self.assertEqual(app.run(), 0)

        self.assertEqual(self.renderer.attempts, [])
        self.assertEqual(self.renderer.black_count, 1)
        self.assertEqual(len(logs.records), 1)
        self.assertIn("No valid images", logs.output[0])
        self.assertEqual(self.renderer.shutdown_count, 1)

    def test_invalid_first_image_is_skipped_and_logged_once_across_cycles(self):
        app = self.create_app(interval=1.0, quit_at=5.1)
        invalid = self.gallery.next_candidate()
        self.renderer.failures[invalid] = InvalidImageError("IMG_Load: malformed JPEG")
        self.renderer.load_seconds = 0.125

        with self.assertLogs("art_mirror.app", level="WARNING") as logs:
            self.assertEqual(app.run(), 0)

        self.assertEqual(len(logs.records), 1)
        self.assertEqual(logs.records[0].levelname, "WARNING")
        self.assertIn(str(invalid), logs.output[0])
        self.assertIn("IMG_Load: malformed JPEG", logs.output[0])
        self.assertIn("skipped", logs.output[0])
        self.assertEqual(sum(path == invalid for path, _, _ in self.renderer.attempts), 1)
        self.assertEqual(self.renderer.black_count, 0)
        shown = [path for path, _ in self.renderer.presentations]
        self.assertGreaterEqual(len(shown), 4)
        self.assertNotIn(invalid, shown)
        self.assertEqual(self.renderer.presentations[0][1], 0.25)
        self.assertEqual(self.renderer.attempts[2][1], 1.25)

    def test_invalid_remaining_images_preserve_last_successful_presentation(self):
        app = self.create_app(interval=1.0)
        first = self.gallery.next_candidate()
        for path in self.paths:
            if path != first:
                self.renderer.failures[path] = InvalidImageError("IMG_Load: bad file")

        with self.assertLogs("art_mirror.app", level="WARNING") as logs:
            self.assertEqual(app.run(), 0)

        self.assertEqual(len(logs.records), 2)
        self.assertEqual(len(self.renderer.attempts), 3)
        self.assertEqual([visible for _, _, visible in self.renderer.attempts[1:]],
                         [first, first])
        self.assertEqual(self.renderer.presentations, [(first, 0.0)])
        self.assertEqual(self.renderer.black_count, 0)
        self.assertEqual(self.gallery.current, first)
        self.assertIsNone(self.gallery.next_candidate())

    def test_all_invalid_images_are_attempted_once_then_black(self):
        app = self.create_app()
        self.renderer.failures = {
            path: InvalidImageError("IMG_Load: broken image") for path in self.paths
        }

        with self.assertLogs("art_mirror.app", level="WARNING") as logs:
            self.assertEqual(app.run(), 0)

        self.assertCountEqual([path for path, _, _ in self.renderer.attempts], self.paths)
        self.assertEqual(self.renderer.black_count, 1)
        self.assertEqual(len(logs.records), len(self.paths) + 1)
        self.assertIsNone(self.gallery.current)

    def test_graphics_error_stops_without_excluding_candidate(self):
        app = self.create_app()
        candidate = self.gallery.next_candidate()
        self.renderer.failures[candidate] = RendererError("SDL_CreateTexture: out of memory")

        with self.assertLogs("art_mirror.app", level="WARNING") as logs:
            self.assertEqual(app.run(), 1)

        self.assertEqual(len(logs.records), 1)
        self.assertEqual(logs.records[0].levelname, "ERROR")
        self.assertIn("SDL_CreateTexture: out of memory", logs.output[0])
        self.assertEqual(self.gallery.next_candidate(), candidate)
        self.assertEqual(len(self.renderer.attempts), 1)
        self.assertEqual(self.renderer.shutdown_count, 1)

    def test_backend_failure_after_success_keeps_gallery_current(self):
        app = self.create_app(interval=1.0)
        first = self.gallery.next_candidate()
        for path in self.paths:
            if path != first:
                self.renderer.failures[path] = RendererError("SDL_RenderCopy: failed")

        with self.assertLogs("art_mirror.app", level="ERROR"):
            self.assertEqual(app.run(), 1)

        self.assertEqual(self.gallery.current, first)
        self.assertEqual(len(self.renderer.attempts), 2)
        self.assertEqual(self.gallery.next_candidate(), self.renderer.attempts[1][0])
        self.assertEqual(self.renderer.black_count, 0)
        self.assertEqual(self.renderer.shutdown_count, 1)

    def test_initialization_failure_still_shuts_down(self):
        app = self.create_app()
        self.renderer.init_error = RendererError("SDL_Init: no video device")

        with self.assertLogs("art_mirror.app", level="ERROR") as logs:
            self.assertEqual(app.run(), 1)

        self.assertIn("SDL_Init: no video device", logs.output[0])
        self.assertEqual(self.renderer.attempts, [])
        self.assertEqual(self.renderer.shutdown_count, 1)

    def test_wait_error_stops_and_shuts_down(self):
        app = self.create_app()
        self.renderer.wait_error = RendererError("SDL_WaitEventTimeout: video failure")

        with self.assertLogs("art_mirror.app", level="ERROR") as logs:
            self.assertEqual(app.run(), 1)

        self.assertIn("SDL_WaitEventTimeout", logs.output[0])
        self.assertEqual(self.renderer.shutdown_count, 1)

    def test_keyboard_interrupt_returns_130_and_shuts_down(self):
        app = self.create_app()
        self.renderer.wait_error = KeyboardInterrupt()

        self.assertEqual(app.run(), 130)
        self.assertEqual(self.renderer.shutdown_count, 1)

    def test_shutdown_error_is_reported(self):
        app = self.create_app()
        self.renderer.shutdown_error = RendererError("Unable to release video resources")

        with self.assertLogs("art_mirror.app", level="ERROR") as logs:
            self.assertEqual(app.run(), 1)

        self.assertIn("Unable to release video resources", logs.output[0])
        self.assertEqual(self.renderer.shutdown_count, 1)

    def test_unexpected_programming_error_is_not_hidden(self):
        app = self.create_app()
        self.renderer.wait_error = RuntimeError("unexpected error")

        with self.assertRaisesRegex(RuntimeError, "unexpected error"):
            app.run()

        self.assertEqual(self.renderer.shutdown_count, 1)


if __name__ == "__main__":
    unittest.main()
