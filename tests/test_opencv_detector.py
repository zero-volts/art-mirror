"""Independent OpenCV entry and maintenance contracts."""

import importlib.util
import unittest
from unittest.mock import patch

from art_mirror.capture import PixelFormat, VideoFrame
from art_mirror.detection import CAMERA_ENTRY_ALLOWED_MISSES, DetectorError
from art_mirror.opencv_detector import OpenCVBackgroundDetector, OPENCV_DETECTORS
from art_mirror.state_machine import Mode, Presence, StateMachine

HAS_NUMPY = importlib.util.find_spec("numpy") is not None
HAS_OPENCV = HAS_NUMPY and importlib.util.find_spec("cv2") is not None


def scene(ms, *, foreground=80, large=True, width=160, height=120):
    pixels = bytearray(bytes((80, 80, 80, 255)) * width * height)
    x0, x1 = (1, 79) if large else (20, 60)
    y0, y1 = (0, 42) if large else (20, 40)
    for y in range(y0 * height // 60, y1 * height // 60):
        for x in range(x0 * width // 80, x1 * width // 80):
            i = (y * width + x) * 4
            pixels[i:i + 3] = bytes((foreground,) * 3)
    return VideoFrame(width, height, PixelFormat.RGBA32, width * 4,
                      bytes(pixels), ms * 1_000_000)


class OpenCVDependencyTests(unittest.TestCase):
    def test_unknown_backend_rejected_before_import(self):
        with self.assertRaises(ValueError):
            OpenCVBackgroundDetector(backend="unknown")

    @unittest.skipUnless(HAS_NUMPY, "Optional NumPy unavailable")
    def test_missing_opencv_is_detector_error(self):
        # Load NumPy before patch.dict restores the module registry.
        import numpy  # noqa: F401
        with patch.dict("sys.modules", {"cv2": None}):
            with self.assertRaises(DetectorError):
                OpenCVBackgroundDetector(backend="opencv-mog2")


@unittest.skipUnless(HAS_OPENCV, "Optional OpenCV unavailable")
class OpenCVDetectorTests(unittest.TestCase):
    def calibrate(self, backend):
        detector = OpenCVBackgroundDetector(backend=backend)
        for ms in range(0, 6751, 250):
            self.assertIs(detector.observe(scene(ms), mode=Mode.GALLERY).presence, Presence.UNKNOWN)
        self.assertIs(detector.observe(scene(7000), mode=Mode.GALLERY).presence, Presence.ABSENT)
        return detector

    def test_default_threshold_is_63_percent(self):
        detector = OpenCVBackgroundDetector()
        self.assertEqual(detector._minimum, 63.0)
        self.assertEqual(detector._backend_name, "opencv-absdiff")

    def test_all_models_gate_small_and_large_motion(self):
        for backend in OPENCV_DETECTORS:
            with self.subTest(backend=backend):
                detector = self.calibrate(backend)
                for ms, level, large, expected in (
                    (7250, 150, False, Presence.ABSENT),
                    (7500, 150, True, Presence.PRESENT),
                    (7750, 150, True, Presence.PRESENT),
                ):
                    result = detector.observe(scene(ms, foreground=level, large=large), mode=Mode.GALLERY)
                    self.assertIs(result.presence, expected)

    def test_absdiff_uses_native_connected_area_and_brightness_correction(self):
        import numpy as np
        detector = OpenCVBackgroundDetector(backend="opencv-absdiff")
        detector._background = np.full((60, 80), 80, dtype=np.uint8)
        current = np.full((60, 80), 110, dtype=np.uint8)
        current[10:40, 10:70] = 180
        compensated, raw = detector._measure_foreground(current)
        self.assertAlmostEqual(compensated, 37.5)
        self.assertAlmostEqual(raw, 100)
        current = np.full((60, 80), 10, dtype=np.uint8)
        self.assertEqual(detector._measure_foreground(current), (0, 100))

    def test_slow_approach_is_independent_of_pairwise_motion(self):
        import numpy as np
        detector = self.calibrate("opencv-absdiff")
        for i in range(17):
            image = np.full((120, 160, 4), 80, dtype=np.uint8)
            image[:, :, 3] = 255
            # Expand a centered subject by two pixels per sample.
            image[10:110, 48-i*2:112+i*2, :3] = 160
            frame = VideoFrame(160, 120, PixelFormat.RGBA32, 640,
                               image.tobytes(), (7250+i*250)*1_000_000)
            observation = detector.observe(frame, mode=Mode.GALLERY)
        self.assertIs(observation.presence, Presence.PRESENT)
        self.assertEqual(observation.reason, "foreground_accepted")
        detector.reset()
        detector.observe(scene(12000, width=320, height=240), mode=Mode.MIRROR)
        self.assertIs(detector.observe(scene(12250, foreground=150, width=320, height=240),
                                      mode=Mode.MIRROR).presence, Presence.PRESENT)

    def test_stationary_foreground_does_not_retrigger_after_mirror(self):
        detector = self.calibrate("opencv-absdiff")
        detector.observe(scene(7250, foreground=150), mode=Mode.GALLERY)
        detector.reset()
        detector.observe(scene(8000, foreground=150), mode=Mode.MIRROR)
        detector.reset()
        detector.observe(scene(12000, foreground=150), mode=Mode.GALLERY)
        for ms in range(12250, 14001, 250):
            result = detector.observe(scene(ms, foreground=150), mode=Mode.GALLERY)
            self.assertIs(result.presence, Presence.ABSENT)
            self.assertEqual(result.reason, "foreground_latched")
        for ms in (14250, 14500, 14750):
            self.assertIs(detector.observe(scene(ms), mode=Mode.GALLERY).presence, Presence.ABSENT)
        # A new approach is accepted even when the subject stops moving.
        for ms in (15000, 15250, 15500):
            self.assertIs(detector.observe(scene(ms, foreground=150), mode=Mode.GALLERY).presence,
                          Presence.PRESENT)

    def test_deliberate_motion_can_reenter_without_retreat(self):
        detector = self.calibrate("opencv-absdiff")
        detector.reset()
        detector.observe(scene(8000, foreground=150), mode=Mode.MIRROR)
        detector.reset()
        detector.observe(scene(12000, foreground=150), mode=Mode.GALLERY)
        self.assertEqual(detector.observe(scene(12250, foreground=150),
                                          mode=Mode.GALLERY).reason, "foreground_latched")
        for ms, level in ((12500, 10), (12750, 150), (13000, 10)):
            self.assertIs(detector.observe(scene(ms, foreground=level),
                                          mode=Mode.GALLERY).presence, Presence.PRESENT)

    def test_entry_hysteresis_and_single_miss_confirm_with_fresh_positive(self):
        detector = self.calibrate("opencv-absdiff")
        state = StateMachine(entry_allowed_misses=CAMERA_ENTRY_ALLOWED_MISSES)
        # Below 63 cannot initiate; after starting, 58% suffices.
        areas = (62, 63, 59, 56, 58, 60)
        with patch.object(detector, "_measure_foreground",
                          side_effect=[(area, area) for area in areas]):
            for i, area in enumerate(areas):
                obs = detector.observe(scene(7250+i*250), mode=Mode.GALLERY)
                expected = Presence.ABSENT if i in (0, 3) else Presence.PRESENT
                self.assertIs(obs.presence, expected, area)
                mode = state.update(obs.presence, now=obs.observed_at_seconds,
                                    camera_available=True)
                self.assertIs(mode, Mode.MIRROR if i == 5 else Mode.GALLERY)

    def test_second_miss_requires_full_threshold_again(self):
        detector = self.calibrate("opencv-absdiff")
        areas = (65, 56, 59, 57, 61, 63)
        with patch.object(detector, "_measure_foreground",
                          side_effect=[(area, area) for area in areas]):
            for i, expected in enumerate((True, False, True, False, False, True)):
                obs = detector.observe(scene(7250+i*250), mode=Mode.GALLERY)
                self.assertIs(obs.presence, Presence.PRESENT if expected else Presence.ABSENT)

    def test_gap_and_reset_discard_hysteresis_candidate(self):
        detector = self.calibrate("opencv-absdiff")
        with patch.object(detector, "_measure_foreground", return_value=(65, 65)):
            self.assertIs(detector.observe(scene(7250), mode=Mode.GALLERY).presence,
                          Presence.PRESENT)
        with patch.object(detector, "_measure_foreground", return_value=(59, 59)):
            self.assertIs(detector.observe(scene(8000), mode=Mode.GALLERY).presence,
                          Presence.UNKNOWN)
            self.assertIs(detector.observe(scene(8250), mode=Mode.GALLERY).presence,
                          Presence.ABSENT)
        with patch.object(detector, "_measure_foreground", return_value=(65, 65)):
            detector.observe(scene(8500), mode=Mode.GALLERY)
        detector.reset()
        with patch.object(detector, "_measure_foreground", return_value=(59, 59)):
            self.assertIs(detector.observe(scene(8750), mode=Mode.GALLERY).presence,
                          Presence.UNKNOWN)
            self.assertIs(detector.observe(scene(9000), mode=Mode.GALLERY).presence,
                          Presence.ABSENT)

    def test_one_deliberate_motion_then_stillness_can_confirm_reentry(self):
        detector = self.calibrate("opencv-absdiff")
        detector.observe(scene(8000, foreground=150), mode=Mode.MIRROR)
        detector.reset()
        detector.observe(scene(12000, foreground=150), mode=Mode.GALLERY)
        state = StateMachine(entry_allowed_misses=CAMERA_ENTRY_ALLOWED_MISSES)
        # A single central change above the new 8% threshold starts a
        # candidate; the remaining samples only need nearby foreground.
        with patch.object(detector, "_motion_percent", side_effect=(7.9, 8.0)) as motion:
            with patch.object(detector, "_measure_foreground", return_value=(66, 66)):
                for i in range(6):
                    obs = detector.observe(scene(12250+i*250, foreground=150),
                                           mode=Mode.GALLERY)
                    self.assertIs(obs.presence, Presence.ABSENT if i == 0 else Presence.PRESENT)
                    mode = state.update(obs.presence, now=obs.observed_at_seconds,
                                        camera_available=True)
                    self.assertIs(mode, Mode.MIRROR if i == 5 else Mode.GALLERY)
            self.assertEqual(motion.call_count, 2)

    def test_latched_far_motion_cannot_start_reentry(self):
        detector = self.calibrate("opencv-absdiff")
        detector.observe(scene(8000, foreground=150), mode=Mode.MIRROR)
        detector.reset()
        detector.observe(scene(12000, foreground=150), mode=Mode.GALLERY)
        with patch.object(detector, "_measure_foreground", return_value=(62, 62)):
            with patch.object(detector, "_motion_percent", return_value=100) as motion:
                for i in range(5):
                    self.assertIs(detector.observe(scene(12250+i*250), mode=Mode.GALLERY).presence,
                                  Presence.ABSENT)
                motion.assert_not_called()

    def test_models_retained_across_mode_and_camera_changes(self):
        for backend in OPENCV_DETECTORS:
            with self.subTest(backend=backend):
                detector = self.calibrate(backend)
                reference = detector._background
                detector.reset()
                detector.observe(scene(10000, width=320, height=240), mode=Mode.MIRROR)
                self.assertIs(detector.observe(scene(10250, foreground=150, width=320, height=240),
                                              mode=Mode.MIRROR).presence, Presence.PRESENT)
                detector.reset()
                self.assertIs(detector.observe(scene(15000), mode=Mode.GALLERY).presence, Presence.UNKNOWN)
                self.assertIs(detector.observe(scene(15250, foreground=150), mode=Mode.GALLERY).presence,
                              Presence.PRESENT)
                self.assertIs(detector._background, reference)
                with self.assertRaises(DetectorError):
                    detector.observe(scene(15500, width=320, height=240), mode=Mode.GALLERY)

    def test_adaptation_only_on_fresh_gallery_evidence(self):
        for backend in ("opencv-mog2", "opencv-knn"):
            with self.subTest(backend=backend):
                detector = self.calibrate(backend)
                with patch.object(detector, "_adaptive_mask", wraps=detector._adaptive_mask) as update:
                    detector.observe(scene(7250), mode=Mode.GALLERY)
                    detector.observe(scene(7250), mode=Mode.GALLERY)
                    detector.observe(scene(8000), mode=Mode.GALLERY)  # stale gap
                    detector.observe(scene(8250, foreground=150), mode=Mode.GALLERY)
                    detector.reset()
                    detector.observe(scene(10000, width=320, height=240), mode=Mode.MIRROR)
                    detector.observe(scene(10250, width=320, height=240), mode=Mode.MIRROR)
                    self.assertEqual(update.call_count, 2)

    def test_native_processing_error_becomes_detector_error(self):
        import cv2
        detector = self.calibrate("opencv-knn")
        with patch.object(detector, "_adaptive_mask", side_effect=cv2.error("test")):
            with self.assertRaises(DetectorError):
                detector.observe(scene(7250), mode=Mode.GALLERY)


if __name__ == "__main__":
    unittest.main()
