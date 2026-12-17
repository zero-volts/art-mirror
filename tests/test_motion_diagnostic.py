"""Bounded motion benchmark workload tests with simulated capture and time."""

import argparse
import contextlib
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from art_mirror.capture import CaptureError, PixelFormat, VideoFrame
from art_mirror.captures.profiles import CameraMode
from art_mirror.config import Config
from art_mirror.renderer import RendererEvent
from art_mirror.motion import MotionSample

path = Path(__file__).resolve().parents[1] / "examples/13-motion/measure_motion.py"
spec = importlib.util.spec_from_file_location("motion_diagnostic", path)
diagnostic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diagnostic)


class MotionDiagnosticTests(unittest.TestCase):
    def test_native_low_mode_exact_and_raw_first(self):
        raw = CameraMode(320, 240, "YUY2", 5, 1)
        jpeg = CameraMode(320, 240, "MJPG", 5, 1)
        self.assertEqual(diagnostic.low_mode([jpeg, raw]), raw)
        self.assertEqual(diagnostic.low_mode([jpeg]), jpeg)
        with self.assertRaises(CaptureError):
            diagnostic.low_mode([CameraMode(320, 240, "YUY2", 15, 1)])

    def run_case(self, case, preview=False, backend="python", size="160x120",
                 calibrate=False, gallery_delay=0, spatial=None):
        now = [0.0]
        def clock():
            return now[0]
        def sleep(delay):
            now[0] += delay

        capture, renderer = Mock(), Mock()
        renderer.poll_events.return_value = RendererEvent.NONE
        renderer.present_image.side_effect = lambda *_: sleep(gallery_delay)
        capture.effective_mode = CameraMode(640, 480, "YUY2", 15, 1)
        capture.last_copy_ms = capture.last_conversion_ms = 1.0
        f = VideoFrame(160, 120, PixelFormat.RGBA32, 640,
                       bytes(160 * 120 * 4), 0)
        def read_frame():
            sleep(0.095)
            return f
        capture.read_frame.side_effect = read_frame
        args = argparse.Namespace(case=case, preview=preview, fullscreen=False,
                                  rotation=0, camera=0, duration=(24 if spatial == "entry-sweep" else 20 if spatial == "compare" else 18) if calibrate else (3 if gallery_delay else 1.1), interval=0.5,
                                  analysis_fps=4, analysis_size=size, backend=backend, pixel_threshold=20, motion_percent=5,
                                  verbose=False, calibrate=calibrate, spatial=spatial)
        with patch.object(diagnostic, "STAGE_SECONDS", 2), \
             patch.object(diagnostic, "SETTLE_SECONDS", 0.5), \
             patch.object(diagnostic, "SDL3Renderer", return_value=renderer), \
             patch.object(diagnostic, "SDL3Capture", return_value=capture) as factory, \
             patch.object(diagnostic, "discover_images", return_value=[Path("a.jpg"), Path("b.jpg")]), \
             patch.object(diagnostic.time, "monotonic", side_effect=clock), \
             patch.object(diagnostic.time, "sleep", side_effect=sleep), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(diagnostic.run(args, Config(Path("."))), 0)
        report = json.loads(output.getvalue().split("=== Motion workload summary ===\n")[1])
        renderer.shutdown.assert_called_once()
        if case == "gallery":
            factory.assert_not_called()
        else:
            capture.shutdown.assert_called_once()
        if not preview:
            renderer.present_frame.assert_not_called()
        return report

    def test_gallery_baseline_no_capture_or_analysis(self):
        result = self.run_case("gallery")
        self.assertEqual(result["capture_frames"], 0)
        self.assertEqual(result["analysis_samples"], 0)
        self.assertGreaterEqual(result["artwork_presentations"], 2)

    def test_capture_baseline_does_not_analyze(self):
        result = self.run_case("capture")
        self.assertGreater(result["capture_frames"], 0)
        self.assertEqual(result["analysis_samples"], 0)

    def test_motion_samples_less_often_than_capture(self):
        result = self.run_case("motion")
        self.assertGreater(result["capture_frames"], result["analysis_samples"])
        self.assertGreater(result["comparison_count"], 0)
        self.assertEqual(result["motion_positive_count"], 0)
        self.assertEqual(result["backend"], "python")
        self.assertEqual(result["analysis_size"], [160, 120])
        self.assertIsNotNone(result["mean_sampling_ms"])
        self.assertIsNotNone(result["mean_comparison_ms"])

    def test_small_analysis_resolution(self):
        result = self.run_case("motion", size="80x60")
        self.assertEqual(result["analysis_size"], [80, 60])
        self.assertGreater(result["comparison_count"], 0)
        self.assertIsNotNone(result["max_analysis_gap_ms"])

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional NumPy unavailable")
    def test_numpy_workload_reports_backend_and_resolution(self):
        result = self.run_case("motion", backend="numpy", size="80x60")
        self.assertEqual(result["backend"], "numpy")
        self.assertTrue(result["backend_version"])
        self.assertEqual(result["analysis_size"], [80, 60])
        self.assertEqual(result["motion_positive_count"], 0)
        self.assertGreater(result["comparison_count"], 0)

    def test_preview_is_separate_from_gallery_workload(self):
        result = self.run_case("motion", preview=True)
        self.assertEqual(result["artwork_presentations"], 0)
        self.assertGreater(result["analysis_samples"], 0)

    def test_calibration_stage_summary_and_preparation_exclusion(self):
        c = diagnostic.Calibration()
        sample = MotionSample(10.0, 20.0, -10.0, (0, 0, 39, 29))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(c.update(0))
            c.record(sample, 80, 60, 3, now=5)
            self.assertTrue(c.update(5))
            c.record(sample, 80, 60, 3, now=5)
            c.skip_gap()
            self.assertFalse(c.update(6))
            self.assertTrue(c.update(15))
            c.record(sample, 80, 60, 4, now=15)
        stage, following = c.summary(5)[:2]
        self.assertEqual(stage["comparisons"], 1)
        self.assertEqual(stage["gaps_skipped"], 1)
        self.assertEqual(stage["bounds_area_percent"]["median"], 25)
        self.assertEqual(stage["bounds_center_x_percent"]["median"], 25)
        self.assertEqual(stage["brightness_coherence"]["median"], 0.5)
        self.assertEqual(stage["threshold_sweep_positive_counts"], {"2": 1, "5": 1, "10": 1, "15": 0, "20": 0})
        self.assertEqual(following["comparisons"], 0)
        self.assertIsNone(following["changed_percent"])

    def test_empty_motion_has_no_bounds_location(self):
        c = diagnostic.Calibration()
        with contextlib.redirect_stdout(io.StringIO()):
            c.update(5)
            c.record(MotionSample(0, 0, 0, None), 80, 60, 3, now=5)
        stage = c.summary(5)[0]
        self.assertEqual(stage["bounds_area_percent"]["max"], 0)
        self.assertIsNone(stage["bounds_center_x_percent"])
        self.assertEqual(stage["positive_count"], 0)

    def test_confirmation_runs_break_on_opposite_or_stale_observation(self):
        c = diagnostic.Calibration()
        motion = MotionSample(10, 10, 0, (0, 0, 1, 1))
        still = MotionSample(0, 0, 0, None)
        with contextlib.redirect_stdout(io.StringIO()):
            c.update(5)
            for now, sample in [(5, motion), (5.25, motion), (5.5, motion),
                                (6.5, motion), (6.75, motion), (7, still),
                                (7.25, still), (7.5, still), (7.75, motion)]:
                c.record(sample, 80, 60, 3, now=now)
        stage = c.summary(5)[0]
        self.assertEqual(stage["longest_positive_run_seconds"], 0.5)
        self.assertEqual(stage["longest_negative_run_seconds"], 0.5)

    def test_calibration_workload_labels_all_stages(self):
        result = self.run_case("low", calibrate=True, size="80x60")
        self.assertEqual(len(result["calibration"]), 9)
        self.assertTrue(all(stage["comparisons"] > 0 for stage in result["calibration"]))
        self.assertTrue(all(stage["positive_count"] == 0 for stage in result["calibration"]))
        self.assertLess(sum(stage["comparisons"] for stage in result["calibration"]),
                        result["analysis_samples"])

    def test_gallery_work_and_observation_gaps_are_reported(self):
        result = self.run_case("low", gallery_delay=0.7)
        self.assertGreater(result["analysis_gaps_over_500ms"], 0)
        self.assertGreater(result["gaps_over_500ms_with_gallery_work"], 0)
        self.assertAlmostEqual(result["gallery_work_max_ms"], 700)
        self.assertGreater(result["max_analysis_gap_ms"], 500)

    def test_calibration_skips_stale_intervals(self):
        result = self.run_case("low", calibrate=True, size="80x60", gallery_delay=0.7)
        self.assertGreater(sum(stage["gaps_skipped"] for stage in result["calibration"]), 0)
        self.assertGreater(result["gaps_over_500ms_with_gallery_work"], 0)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional NumPy unavailable")
    def test_spatial_comparison_uses_same_pairs_and_lateral_stage(self):
        result = self.run_case("low", calibrate=True, backend="numpy", spatial="compare")
        self.assertTrue(result["reference_enabled"])
        profiles = result["spatial_profiles"]
        self.assertEqual(profiles["entry"]["sampled_pixels"], 2400)
        self.assertEqual(profiles["maintenance"]["sampled_pixels"], 19200)
        self.assertEqual(profiles["entry"]["sample_count"], result["analysis_samples"])
        self.assertEqual(profiles["maintenance"]["comparison_count"], result["comparison_count"])
        for stage in result["calibration"]:
            for profile in profiles.values():
                details = profile["stages"][stage["stage"]]
                self.assertEqual(details["comparisons"], stage["comparisons"])
                self.assertEqual(details["compensated"]["positive_count"], 0)
        self.assertIn("lateral_near", profiles["entry"]["stages"])

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional NumPy unavailable")
    def test_spatial_single_profile_does_not_run_reference(self):
        for policy in ("entry", "maintenance"):
            with patch.object(diagnostic, "load_backend", return_value=(
                Mock(side_effect=AssertionError("reference sampling")),
                Mock(side_effect=AssertionError("reference comparison")), "test")):
                result = self.run_case("low", backend="numpy", spatial=policy)
            self.assertFalse(result["reference_enabled"])
            self.assertEqual(list(result["spatial_profiles"]), [policy])
            self.assertEqual(result["motion_positive_count"], 0)
            self.assertGreater(result["comparison_count"], 0)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional NumPy unavailable")
    def test_spatial_stale_pairs_excluded_for_all_candidates(self):
        result = self.run_case("low", calibrate=True, backend="numpy",
                               spatial="compare", gallery_delay=0.7)
        self.assertGreater(result["analysis_gaps_over_500ms"], 0)
        for stage in result["calibration"]:
            for profile in result["spatial_profiles"].values():
                self.assertEqual(profile["stages"][stage["stage"]]["comparisons"], stage["comparisons"])

    @staticmethod
    def sweep_rows(values):
        return [(now, SimpleNamespace(compensated=SimpleNamespace(
            changed_percent=changed, connected_tiles=connected)))
                for now, changed, connected in values]

    def test_entry_sweep_thresholds_and_confirmation_inclusive(self):
        rows = self.sweep_rows([(0, 18, 4), (.25, 18, 4), (.5, 18, 4),
                                (.75, 15, 4), (1, 15, 4)])
        report = diagnostic.entry_sweep(rows, SimpleNamespace(min_connected_tiles=4))
        self.assertEqual(report["15"]["positive_count"], 5)
        self.assertEqual(report["18"]["positive_count"], 3)
        self.assertEqual(report["20"]["positive_count"], 0)
        self.assertEqual(report["15"]["first_confirmation"]["1000"]["positive_run_seconds"], 1)
        self.assertEqual(report["18"]["first_confirmation"]["500"]["positive_run_seconds"], .5)
        self.assertIsNone(report["18"]["first_confirmation"]["1000"])
        self.assertIsNone(report["20"]["first_confirmation"]["500"])

    def test_entry_sweep_breaks_on_stale_or_disconnected_or_negative(self):
        rows = self.sweep_rows([(0, 25, 4), (.25, 25, 4), (1, 25, 4),
                                (1.25, 25, 3), (1.5, 25, 4), (1.75, 14, 4),
                                (2, 25, 4), (2.25, 25, 4)])
        report = diagnostic.entry_sweep(rows, SimpleNamespace(min_connected_tiles=4))
        for result in report.values():
            self.assertEqual(result["longest_positive_run_seconds"], .25)
            self.assertEqual(result["first_confirmation"], {"500": None, "1000": None})

    def test_entry_sweep_first_confirmation_is_not_replaced(self):
        rows = self.sweep_rows([(0, 20, 4), (.25, 20, 4), (.5, 20, 4),
                                (.75, 0, 0), (1, 20, 4), (1.5, 20, 4), (2, 20, 4)])
        result = diagnostic.entry_sweep(rows, SimpleNamespace(min_connected_tiles=4))["20"]
        self.assertEqual(result["first_confirmation"]["500"]["from_first_observation_seconds"], .5)
        self.assertEqual(result["first_confirmation"]["1000"]["from_first_observation_seconds"], 2)

    def test_entry_sweep_empty_stage_has_no_decision(self):
        result = diagnostic.entry_sweep([], SimpleNamespace(min_connected_tiles=4))
        for candidate in result.values():
            self.assertIsNone(candidate["longest_positive_run_seconds"])
            self.assertEqual(candidate["first_confirmation"], {"500": None, "1000": None})

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional NumPy unavailable")
    def test_entry_sweep_workload_calibrates_only_entry_and_excludes_preparation(self):
        with patch.object(diagnostic, "load_backend", return_value=(
            Mock(side_effect=AssertionError("reference sampling")),
            Mock(side_effect=AssertionError("reference comparison")), "test")):
            result = self.run_case("low", calibrate=True, backend="numpy", spatial="entry-sweep")
        self.assertFalse(result["reference_enabled"])
        self.assertEqual(result["sampled_pixels"], 2400)
        self.assertNotIn("calibration", result)
        self.assertEqual(len(result["entry_sweep"]), 12)
        self.assertTrue(all(stage["comparisons"] > 0 for stage in result["entry_sweep"].values()))
        self.assertIn("approach_front_2", result["entry_sweep"])
        self.assertLess(sum(stage["comparisons"] for stage in result["entry_sweep"].values()),
                        result["analysis_samples"])
        for stage in result["entry_sweep"].values():
            for candidate in stage["thresholds"].values():
                self.assertEqual(candidate["positive_count"], 0)
                self.assertEqual(candidate["first_confirmation"], {"500": None, "1000": None})


if __name__ == "__main__":
    unittest.main()
