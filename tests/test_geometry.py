import math
import unittest

from art_mirror.geometry import (adaptive_fit, bounded_texture_size, contain_rect,
                                 cover_crop_percent, cover_rect, destination_rect,
                                 fit_size, inset_size, logical_size)


class CoverRectTests(unittest.TestCase):
    def test_landscape_to_portrait_matches_spike(self):
        self.assertEqual(cover_rect(1600, 900, 450, 800), (547, 0, 506, 900))

    def test_portrait_to_landscape_matches_spike(self):
        self.assertEqual(cover_rect(900, 1600, 800, 450), (0, 547, 900, 506))

    def test_same_ratio_uses_entire_source(self):
        self.assertEqual(cover_rect(900, 1600, 450, 800), (0, 0, 900, 1600))

    def test_landscape_to_square(self):
        self.assertEqual(cover_rect(800, 600, 400, 400), (100, 0, 600, 600))

    def test_portrait_to_square(self):
        self.assertEqual(cover_rect(600, 800, 400, 400), (0, 100, 600, 600))

    def test_upscale_without_crop_if_ratio_matches(self):
        self.assertEqual(cover_rect(90, 160, 900, 1600), (0, 0, 90, 160))

    def test_odd_crop_is_centered_to_nearest_integer_pixel(self):
        self.assertEqual(cover_rect(9, 4, 4, 4), (2, 0, 4, 4))

    def test_extreme_ratios_never_produce_zero_sized_crop(self):
        self.assertEqual(cover_rect(1000, 1, 1, 1000), (499, 0, 1, 1))
        self.assertEqual(cover_rect(1, 1000, 1000, 1), (0, 499, 1, 1))

    def test_crop_remains_inside_source_and_centered(self):
        for source in ((1600, 900), (900, 1600), (101, 77), (1, 1)):
            for target in ((900, 1600), (1600, 900), (51, 51), (1, 20)):
                with self.subTest(source=source, target=target):
                    crop = cover_rect(*source, *target)
                    self.assertGreater(crop.width, 0)
                    self.assertGreater(crop.height, 0)
                    self.assertGreaterEqual(crop.x, 0)
                    self.assertGreaterEqual(crop.y, 0)
                    self.assertLessEqual(crop.x + crop.width, source[0])
                    self.assertLessEqual(crop.y + crop.height, source[1])
                    self.assertLessEqual(abs(2 * crop.x + crop.width - source[0]), 1)
                    self.assertLessEqual(abs(2 * crop.y + crop.height - source[1]), 1)

    def test_dimensions_must_be_positive_integers(self):
        for value in (0, -1, 2.5, True, False, "900", None):
            for index in range(4):
                dimensions = [1600, 900, 900, 1600]
                dimensions[index] = value
                with self.subTest(value=value, index=index):
                    with self.assertRaises(ValueError):
                        cover_rect(*dimensions)


class AdaptiveFitTests(unittest.TestCase):
    def test_crop_percent_independent_of_resolution(self):
        self.assertEqual(cover_crop_percent(640, 640, 900, 1600), 43.75)
        self.assertEqual(cover_crop_percent(4000, 4000, 900, 1600), 43.75)
        self.assertEqual(cover_crop_percent(450, 800, 900, 1600), 0)

    def test_default_selects_cover_or_contain(self):
        self.assertEqual(adaptive_fit(900, 1600, 900, 1600), ("cover", 0))
        self.assertEqual(adaptive_fit(640, 640, 900, 1600), ("contain", 43.75))
        self.assertEqual(adaptive_fit(600, 800, 900, 1600), ("cover", 25))

    def test_configured_limit_inclusive(self):
        self.assertEqual(adaptive_fit(1500, 1600, 900, 1600, 40), ("cover", 40))
        self.assertEqual(adaptive_fit(1501, 1600, 900, 1600, 40)[0], "contain")
        self.assertEqual(adaptive_fit(1499, 1600, 900, 1600, 40)[0], "cover")
        self.assertEqual(adaptive_fit(640, 640, 900, 1600, 44)[0], "cover")
        self.assertEqual(adaptive_fit(640, 640, 900, 1600, 43.5)[0], "contain")

    def test_zero_and_full_crop_limits(self):
        self.assertEqual(adaptive_fit(900, 1600, 900, 1600, 0)[0], "cover")
        self.assertEqual(adaptive_fit(899, 1600, 900, 1600, 0)[0], "contain")
        self.assertEqual(adaptive_fit(1600, 900, 900, 1600, 100)[0], "cover")

    def test_portrait_and_landscape_symmetry(self):
        self.assertAlmostEqual(cover_crop_percent(1600, 900, 900, 1600),
                               cover_crop_percent(900, 1600, 1600, 900))

    def test_invalid_dimensions_and_limits(self):
        for dims in ((0, 900, 900, 1600), (900, -1, 900, 1600), (True, 900, 900, 1600)):
            with self.subTest(dims=dims), self.assertRaises(ValueError):
                adaptive_fit(*dims)
        for limit in (-1, 101, True, None, "40", float("nan"), float("inf"), 10**400):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                adaptive_fit(640, 640, 900, 1600, limit)


class TextureSizeTests(unittest.TestCase):
    def test_oversized_portrait_and_landscape(self):
        self.assertEqual(bounded_texture_size(1920, 2644, 2048, 2048), (1487, 2048))
        self.assertEqual(bounded_texture_size(6000, 4000, 2048, 2048), (2048, 1365))

    def test_no_upscaling_or_change_at_limit(self):
        self.assertEqual(bounded_texture_size(900, 1600, 2048, 2048), (900, 1600))
        self.assertEqual(bounded_texture_size(2048, 2048, 2048, 2048), (2048, 2048))

    def test_asymmetric_and_unspecified_limits(self):
        self.assertEqual(bounded_texture_size(4000, 2000, 0, 1000), (2000, 1000))
        self.assertEqual(bounded_texture_size(4000, 2000, 1000, 0), (1000, 500))
        self.assertEqual(bounded_texture_size(4000, 2000, 0, 0), (4000, 2000))
        self.assertEqual(bounded_texture_size(4000, 2000, 3000, 1000), (2000, 1000))

    def test_never_produces_zero_and_rejects_invalid_limits(self):
        self.assertEqual(bounded_texture_size(5000, 1, 2048, 2048), (2048, 1))
        for limit in (-1, True, 0.5):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                bounded_texture_size(5000, 3000, limit, 2048)


class ContainTests(unittest.TestCase):
    def test_landscape_and_portrait_fit(self):
        self.assertEqual(contain_rect(1600, 900, 900, 1600), (0, 547, 900, 506))
        self.assertEqual(contain_rect(900, 1600, 1600, 900), (547, 0, 506, 900))
        self.assertEqual(contain_rect(1920, 2644, 900, 1600), (0, 180.5, 900, 1239))

    def test_same_ratio_and_upscaling(self):
        self.assertEqual(contain_rect(90, 160, 900, 1600), (0, 0, 900, 1600))
        self.assertEqual(fit_size(1, 1000, 1000, 1), (1, 1))

    def test_rotation_is_centered_on_physical_output(self):
        for angle in (90, 270):
            self.assertEqual(contain_rect(1600, 900, 1600, 900, angle),
                             (350, 197, 900, 506))


class MatGeometryTests(unittest.TestCase):
    def test_equal_pixel_margins(self):
        self.assertEqual(inset_size(900, 1600, 10), (720, 1420))
        self.assertEqual(inset_size(1600, 900, 10), (1420, 720))

    def test_rotated_and_unrotated_destination(self):
        self.assertEqual(destination_rect(900, 1600, margin_percent=10), (90, 90, 720, 1420))
        for rotation in (90, 270):
            self.assertEqual(destination_rect(1600, 900, rotation, margin_percent=10),
                             (440, -260, 720, 1420))
            self.assertEqual(contain_rect(1600, 900, 1600, 900, rotation, margin_percent=10),
                             (440, 247.5, 720, 405))

    def test_small_and_odd_outputs_remain_usable(self):
        self.assertEqual(inset_size(1, 1, 30), (1, 1))
        self.assertEqual(inset_size(901, 1601, 30), (361, 1061))

    def test_auto_fit_uses_inset_aspect_ratio(self):
        self.assertEqual(adaptive_fit(960, 1280, 900, 1600)[0], "cover")
        self.assertEqual(adaptive_fit(960, 1280, *inset_size(900, 1600, 30))[0], "contain")

    def test_invalid_margin_rejected(self):
        for margin in (-1, 31, True, float("nan"), float("inf"), "10"):
            with self.subTest(margin=margin), self.assertRaises(ValueError):
                inset_size(900, 1600, margin)


class RotationTests(unittest.TestCase):
    def test_wayland_portrait_does_not_need_rotation(self):
        self.assertEqual(logical_size(900, 1600, 0), (900, 1600))
        self.assertEqual(destination_rect(900, 1600, 0), (0, 0, 900, 1600))

    def test_kmsdrm_landscape_becomes_portrait_in_both_directions(self):
        for rotation in (90, 270):
            with self.subTest(rotation=rotation):
                self.assertEqual(logical_size(1600, 900, rotation), (900, 1600))
                self.assertEqual(destination_rect(1600, 900, rotation),
                                 (350, -350, 900, 1600))

    def test_unrotated_landscape_geometry_is_supported(self):
        self.assertEqual(logical_size(1600, 900), (1600, 900))
        self.assertEqual(destination_rect(1600, 900), (0, 0, 1600, 900))

    def test_mixed_parity_dimensions_preserve_half_pixel_center(self):
        self.assertEqual(destination_rect(1601, 900, 90),
                         (350.5, -350.5, 900, 1601))

    def test_destination_covers_physical_output_after_rotation(self):
        for output in ((1600, 900), (1601, 900), (900, 1601), (900, 900)):
            for rotation in (0, 90, 270):
                with self.subTest(output=output, rotation=rotation):
                    rect = destination_rect(*output, rotation)
                    cx = rect.x + rect.width / 2
                    cy = rect.y + rect.height / 2
                    angle = math.radians(rotation)
                    corners = []
                    for x in (rect.x, rect.x + rect.width):
                        for y in (rect.y, rect.y + rect.height):
                            dx, dy = x - cx, y - cy
                            corners.append((
                                cx + dx * math.cos(angle) - dy * math.sin(angle),
                                cy + dx * math.sin(angle) + dy * math.cos(angle),
                            ))
                    self.assertAlmostEqual(min(x for x, _ in corners), 0)
                    self.assertAlmostEqual(max(x for x, _ in corners), output[0])
                    self.assertAlmostEqual(min(y for _, y in corners), 0)
                    self.assertAlmostEqual(max(y for _, y in corners), output[1])

    def test_cover_uses_logical_size_before_rotation(self):
        size = logical_size(1600, 900, 90)
        self.assertEqual(cover_rect(1600, 900, *size), (547, 0, 506, 900))
        self.assertEqual(cover_rect(900, 1600, *size), (0, 0, 900, 1600))

    def test_invalid_rotation_is_rejected(self):
        for function in (logical_size, destination_rect):
            for angle in (-90, 45, 180, 360, 90.0, True, "90", None):
                with self.subTest(function=function.__name__, angle=angle):
                    with self.assertRaises(ValueError):
                        function(1600, 900, angle)

    def test_invalid_output_dimensions_are_rejected(self):
        for function in (logical_size, destination_rect):
            for dimensions in ((0, 900), (1600, -1), (1600.5, 900), (True, 900)):
                with self.subTest(function=function.__name__, dimensions=dimensions):
                    with self.assertRaises(ValueError):
                        function(*dimensions, 90)


if __name__ == "__main__":
    unittest.main()
