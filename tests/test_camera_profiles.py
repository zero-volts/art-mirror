"""Test capability negotiation independently of SDL, OS and camera hardware."""

from dataclasses import replace
from itertools import permutations
import unittest

from art_mirror.capture import CaptureError
from art_mirror.captures.profiles import CameraMode, CameraProfile, rank_modes, select_mode, select_detection_mode


HD = CameraMode(1280, 720, "MJPG", 15, 1)
VGA = CameraMode(640, 480, "YUY2", 15, 1)
SMALL = CameraMode(320, 240, "YUY2", 15, 1)


class CameraProfileTests(unittest.TestCase):
    def test_auto_prefers_hd_mjpg(self):
        self.assertIs(select_mode([VGA, replace(HD, encoding="YUY2"), HD]), HD)

    def test_auto_accepts_hd_yuy2_before_vga(self):
        raw_hd = replace(HD, encoding="YUY2")
        self.assertIs(select_mode([VGA, raw_hd]), raw_hd)

    def test_auto_falls_back_to_vga_yuy2(self):
        self.assertIs(select_mode([SMALL, replace(VGA, encoding="MJPG"), VGA]), VGA)

    def test_auto_falls_back_to_vga_mjpg(self):
        compressed = replace(VGA, encoding="MJPG")
        self.assertIs(select_mode([SMALL, compressed]), compressed)

    def test_auto_falls_back_to_other_resolutions(self):
        intermediate = replace(HD, width=960, height=540)
        self.assertIs(select_mode([SMALL, intermediate]), intermediate)

    def test_vga_at_target_rate_before_slower_hd(self):
        self.assertIs(select_mode([replace(HD, fps_numerator=10), VGA]), VGA)

    def test_slower_hd_eligible_when_no_preferred_mode(self):
        slower = replace(HD, fps_numerator=10)
        self.assertIs(select_mode([slower]), slower)

    def test_fallback_prefers_rate_then_area(self):
        slower = replace(VGA, fps_numerator=10)
        self.assertIs(select_mode([slower, SMALL]), SMALL)

    def test_lightweight_excludes_hd(self):
        self.assertIs(select_mode([HD, VGA], CameraProfile.LIGHTWEIGHT), VGA)

    def test_lightweight_requires_eligible_mode(self):
        with self.assertRaisesRegex(CaptureError, "lightweight"):
            select_mode([HD], CameraProfile.LIGHTWEIGHT)

    def test_does_not_escalate_to_30_fps(self):
        with self.assertRaisesRegex(CaptureError, "auto"):
            select_mode([replace(HD, fps_numerator=30), replace(VGA, fps_numerator=30)])

    def test_unsupported_modes_filtered(self):
        invalid = [
            replace(HD, width=1920, height=1080),
            replace(VGA, height=0),
            replace(VGA, width=319),
            replace(VGA, height=179),
            replace(VGA, fps_numerator=9),
            replace(VGA, fps_numerator=0),
            replace(VGA, fps_denominator=0),
            replace(VGA, fps_denominator=-1),
            replace(VGA, encoding="NV12"),
            replace(VGA, encoding="UNKNOWN"),
        ]
        self.assertEqual(rank_modes([*invalid, SMALL]), (SMALL,))

    def test_rational_rate_not_rounded(self):
        near = replace(HD, fps_numerator=15000, fps_denominator=1001)
        above = replace(HD, fps_numerator=15001, fps_denominator=1000)
        self.assertEqual(rank_modes([near, VGA, above]), (VGA, near))

    def test_equivalent_rational_rate_matches_target(self):
        equivalent = replace(HD, fps_numerator=30, fps_denominator=2)
        self.assertIs(select_mode([VGA, equivalent]), equivalent)

    def test_rank_is_deterministic(self):
        modes = [VGA, HD, replace(HD, encoding="YUY2"),
                 replace(HD, colorspace=123), SMALL]
        expected = rank_modes(modes)
        for ordering in permutations(modes):
            self.assertEqual(rank_modes(ordering), expected)

    def test_rank_retains_capabilities_for_manual_selection(self):
        modes = [VGA, HD, replace(HD, encoding="YUY2"), SMALL]
        original = modes[:]
        ranked = rank_modes(modes)
        self.assertEqual(ranked, (HD, modes[2], VGA, SMALL))
        self.assertEqual(modes, original)
        self.assertIs(ranked[0], HD)

    def test_original_native_spec_preserved(self):
        mode = replace(HD, colorspace=42, fps_numerator=30, fps_denominator=2)
        self.assertIs(select_mode([mode]), mode)

    def test_empty_capabilities(self):
        self.assertEqual(rank_modes([]), ())
        with self.assertRaises(CaptureError):
            select_mode([])

    def test_detection_prefers_measured_low_rate_raw_mode(self):
        low = replace(SMALL, fps_numerator=5)
        tiny = replace(low, width=160, height=120)
        self.assertIs(select_detection_mode([HD, VGA, tiny, replace(low, encoding="MJPG"), low]), low)

    def test_detection_fallback_bounds_resolution_and_throughput(self):
        self.assertIs(select_detection_mode([HD, VGA, SMALL]), SMALL)
        self.assertIs(select_detection_mode([VGA]), VGA)

    def test_detection_rejects_unbounded_or_unsupported_modes(self):
        with self.assertRaises(CaptureError):
            select_detection_mode([HD, replace(VGA, fps_numerator=30), replace(VGA, encoding="NV12")])

    def test_unknown_profile(self):
        with self.assertRaisesRegex(ValueError, "Unsupported camera profile"):
            rank_modes([HD], "auto")


if __name__ == "__main__":
    unittest.main()
