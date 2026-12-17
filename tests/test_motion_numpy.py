"""Optional NumPy parity tests; no camera or native SDL required."""

import importlib.util
import random
import unittest

from art_mirror.capture import VideoFrame, PixelFormat
from art_mirror.motion import load_backend, sample_luminance, compare_luminance


HAS_NUMPY = importlib.util.find_spec("numpy") is not None


class BackendSelectionTests(unittest.TestCase):
    def test_reference_backend(self):
        self.assertEqual(load_backend("python"), (sample_luminance, compare_luminance, None))

    def test_invalid_backend(self):
        with self.assertRaisesRegex(ValueError, "Unknown motion backend"):
            load_backend("missing")

    @unittest.skipIf(HAS_NUMPY, "NumPy installed")
    def test_optional_dependency_is_not_silently_substituted(self):
        with self.assertRaisesRegex(ValueError, "NumPy backend unavailable"):
            load_backend("numpy")


@unittest.skipUnless(HAS_NUMPY, "Optional NumPy dependency unavailable")
class NumpyParityTests(unittest.TestCase):
    def setUp(self):
        self.sample, self.compare, version = load_backend("numpy")
        self.assertTrue(version)

    def test_sampling_nondivisible_sizes_and_padding(self):
        rng = random.Random(9)
        for width, height, pitch in ((7, 5, 28), (7, 5, 39), (320, 240, 1292),
                                     (640, 480, 2568)):
            frame = VideoFrame(width, height, PixelFormat.RGBA32, pitch,
                               rng.randbytes(pitch * height), 0)
            for w, h in ((1, 1), (width, height), (width // 2, height // 2)):
                with self.subTest(source=(width, height, pitch), target=(w, h)):
                    self.assertEqual(self.sample(frame, w, h), sample_luminance(frame, w, h))

    def test_extreme_rgb_and_alpha(self):
        rgba = bytes((255, 255, 255, 0, 0, 0, 0, 255, 255, 0, 0, 255,
                      0, 255, 0, 0, 0, 0, 255, 255))
        frame = VideoFrame(5, 1, PixelFormat.RGBA32, 20, rgba, 0)
        self.assertEqual(self.sample(frame, 5, 1), bytes((255, 0, 76, 149, 28)))

    def test_random_and_extreme_differences(self):
        rng = random.Random(1)
        pairs = [(bytes(12), bytes([255] * 12)), (bytes([255] * 12), bytes(12)),
                 (rng.randbytes(12), rng.randbytes(12))]
        for before, after in pairs:
            for threshold in (1, 20, 255):
                with self.subTest(threshold=threshold):
                    self.assertEqual(self.compare(before, after, 4, 3, threshold=threshold),
                                     compare_luminance(before, after, 4, 3, threshold=threshold))

    def test_empty_mask_and_single_pixel_bounds(self):
        before, after = bytes(6), bytes((0, 0, 0, 0, 20, 0))
        self.assertEqual(self.compare(before, before, 3, 2).bounds, None)
        self.assertEqual(self.compare(before, after, 3, 2).bounds, (1, 1, 1, 1))
        self.assertEqual(self.compare(before, after, 3, 2, threshold=21).changed_percent, 0)

    def test_bad_inputs_match_reference_validation(self):
        frame = VideoFrame(1, 1, PixelFormat.RGBA32, 4, bytes(4), 0)
        for size in ((0, 1), (1, 2), (True, 1)):
            with self.assertRaises(ValueError):
                self.sample(frame, *size)
        for threshold in (0, 256, True):
            with self.assertRaises(ValueError):
                self.compare(bytes(1), bytes(1), 1, 1, threshold=threshold)


if __name__ == "__main__":
    unittest.main()
