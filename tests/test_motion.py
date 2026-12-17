"""Pure frame sampling and difference tests without camera or SDL."""

import unittest

from art_mirror.capture import PixelFormat, VideoFrame
from art_mirror.motion import compare_luminance, sample_luminance


class MotionTests(unittest.TestCase):
    def test_luminance_sampling_respects_pitch_and_reduction(self):
        row1 = bytes((255, 0, 0, 255, 0, 255, 0, 255)) + b"\xff" * 4
        row2 = bytes((0, 0, 255, 255, 255, 255, 255, 255)) + b"\xff" * 4
        frame = VideoFrame(2, 2, PixelFormat.RGBA32, 12, row1 + row2, 0)
        self.assertEqual(sample_luminance(frame, 2, 2), bytes((76, 149, 28, 255)))
        self.assertEqual(sample_luminance(frame, 1, 2), bytes((76, 28)))

    def test_same_frame_reports_no_motion(self):
        self.assertEqual(compare_luminance(bytes(4), bytes(4), 2, 2).changed_percent, 0)
        self.assertIsNone(compare_luminance(bytes(4), bytes(4), 2, 2).bounds)

    def test_threshold_and_bounds(self):
        sample = compare_luminance(bytes((0, 0, 30, 0)), bytes((19, 20, 0, 0)), 2, 2)
        self.assertEqual(sample.changed_percent, 50)
        self.assertEqual(sample.bounds, (0, 0, 1, 1))
        self.assertEqual(sample.mean_difference, 69 / 4)
        self.assertEqual(sample.mean_brightness_shift, 9 / 4)

    def test_single_changed_pixel(self):
        sample = compare_luminance(bytes(6), bytes((0, 0, 0, 0, 255, 0)), 3, 2)
        self.assertAlmostEqual(sample.changed_percent, 100 / 6)
        self.assertEqual(sample.bounds, (1, 1, 1, 1))

    def test_global_brightness_change_is_motion_candidate_not_person(self):
        sample = compare_luminance(bytes(6), bytes([50] * 6), 3, 2)
        self.assertEqual(sample.changed_percent, 100)
        self.assertEqual(sample.mean_brightness_shift, 50)

    def test_bad_sample_dimensions_or_threshold(self):
        for width, height, threshold in ((0, 2, 20), (3, 2, 20), (2, 2, 0), (2, 2, 256)):
            with self.subTest(width=width, height=height, threshold=threshold):
                with self.assertRaises(ValueError):
                    compare_luminance(bytes(4), bytes(4), width, height, threshold=threshold)


if __name__ == "__main__":
    unittest.main()
