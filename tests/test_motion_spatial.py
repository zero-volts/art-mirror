"""Synthetic spatial motion tests (no live camera or display)."""
import importlib.util
import unittest

from art_mirror.capture import PixelFormat, VideoFrame

HAS_NUMPY = importlib.util.find_spec("numpy") is not None
if HAS_NUMPY:
    import numpy as np
    from art_mirror.motion_numpy import sample_luminance
    from art_mirror.motion_spatial import (ENTRY, MAINTENANCE, compare_regions,
                                           sample_region, largest_component)


@unittest.skipUnless(HAS_NUMPY, "Optional NumPy unavailable")
class SpatialMotionTests(unittest.TestCase):
    def test_roi_matches_full_sample_crop_with_padded_pitch(self):
        width, height, pitch = 163, 123, 660
        pixels = bytes(i % 251 for i in range(pitch * height))
        frame = VideoFrame(width, height, PixelFormat.RGBA32, pitch, pixels, 0)
        for profile in (ENTRY, MAINTENANCE):
            full = np.frombuffer(sample_luminance(frame, profile.grid_width,
                                                  profile.grid_height), dtype=np.uint8)
            full = full.reshape(profile.grid_height, profile.grid_width)
            x0, y0, x1, y1 = profile.roi
            self.assertEqual(sample_region(frame, profile), full[y0:y1, x0:x1].tobytes())

    def test_stationary_and_uniform_light_change(self):
        for profile in (ENTRY, MAINTENANCE):
            before = bytes([80]) * (profile.width * profile.height)
            stationary = compare_regions(before, before, profile)
            self.assertFalse(stationary.raw.positive)
            self.assertFalse(stationary.compensated.positive)
            light = compare_regions(before, bytes([120]) * len(before), profile)
            self.assertEqual(light.brightness_offset, 40)
            self.assertTrue(light.raw.positive)
            self.assertEqual(light.compensated.changed_percent, 0)

    def test_local_motion_preserved_with_uniform_brightness_shift(self):
        profile = ENTRY
        before = np.full((profile.height, profile.width), 80, dtype=np.uint8)
        after = before + 30
        after[0:20, 0:30] += 60
        result = compare_regions(before.tobytes(), after.tobytes(), profile)
        self.assertEqual(result.brightness_offset, 30)
        self.assertEqual(result.compensated.connected_tiles, 6)
        self.assertTrue(result.compensated.positive)

    def test_sparse_non_connected_changes_not_entry(self):
        before = np.full((ENTRY.height, ENTRY.width), 80, dtype=np.uint8)
        after = before.copy()
        for y, x in ((0, 0), (0, 20), (20, 0), (20, 20), (0, 40)):
            after[y:y+10, x:x+10] += 60
        result = compare_regions(before.tobytes(), after.tobytes(), ENTRY)
        self.assertGreater(result.raw.changed_percent, 20)
        self.assertEqual(result.raw.connected_tiles, 1)
        self.assertFalse(result.raw.positive)

    def test_four_connected_not_diagonal(self):
        self.assertEqual(largest_component(np.eye(3, dtype=bool)), 1)
        self.assertEqual(largest_component(np.ones((2, 3), dtype=bool)), 6)
        self.assertEqual(largest_component(np.zeros((2, 3), dtype=bool)), 0)

    def test_side_motion_outside_roi_is_only_seen_by_wide_profile(self):
        # The same source frame, localized movement on the left edge.
        a = np.full((120, 160, 4), 80, dtype=np.uint8)
        b = a.copy()
        b[20:100, :20, :3] = 180
        frames = [VideoFrame(160, 120, PixelFormat.RGBA32, 640, x.tobytes(), 0)
                  for x in (a, b)]
        results = {p.name: compare_regions(*(sample_region(f, p) for f in frames), p)
                   for p in (ENTRY, MAINTENANCE)}
        self.assertFalse(results["entry"].compensated.positive)
        self.assertTrue(results["maintenance"].compensated.positive)

    def test_signed_negative_shift_and_extremes(self):
        size = ENTRY.width * ENTRY.height
        result = compare_regions(bytes([255]) * size, bytes(size), ENTRY)
        self.assertEqual(result.brightness_offset, -255)
        self.assertEqual(result.compensated.changed_percent, 0)

    def test_invalid_sample_size(self):
        with self.assertRaises(ValueError):
            compare_regions(b"\x00", b"\x00", ENTRY)
