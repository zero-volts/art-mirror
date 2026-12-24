"""Pure adaptive edge geometry and interpolation tests."""

import unittest

from art_mirror.mat_edges import EdgeColors, background_pixels, edge_coordinates, smooth_edge


class MatEdgesTests(unittest.TestCase):
    def test_coordinates_share_corners_and_support_tiny_images(self):
        for w, h in ((80, 120), (1, 1), (2, 3)):
            top, bottom, left, right = edge_coordinates(w, h)
            self.assertEqual((top[0], top[-1], bottom[0], bottom[-1]),
                             (left[0], right[0], left[-1], right[-1]))
            self.assertTrue(all(0 <= x < w and 0 <= y < h for edge in
                                (top, bottom, left, right) for x, y in edge))

    def test_smoothing_keeps_shared_corner_colors(self):
        edge = ((0, 0, 0), (255, 255, 255), (0, 0, 0))
        self.assertEqual(smooth_edge(edge), ((0, 0, 0), (127, 127, 127), (0, 0, 0)))

    def test_background_extends_each_edge_and_varies_along_it(self):
        red, pink, black, green, blue = (200, 0, 0), (200, 100, 100), (0, 0, 0), (0, 200, 0), (0, 0, 200)
        edges = EdgeColors((red, pink, pink), (black, black, black),
                           (red, green, black), (pink, blue, black))
        data = background_pixels(edges, 100, 160, 60, 80, 20)
        def pixel(x, y):
            offset = (y*64+x)*4
            return tuple(data[offset:offset+4])
        self.assertEqual(len(data), 64*64*4)
        self.assertEqual(pixel(0, 0), (*red, 255))
        self.assertEqual(pixel(63, 0), (*pink, 255))
        self.assertEqual(pixel(32, 63), (*black, 255))
        self.assertGreater(pixel(0, 32)[1], 190)
        self.assertGreater(pixel(63, 32)[2], 190)
        self.assertLess(pixel(15, 0)[1], pixel(45, 0)[1])
        self.assertEqual(pixel(32, 0), pixel(32, 5))

    def test_uniform_color_is_unchanged_including_interior(self):
        color = (31, 62, 93)
        edges = EdgeColors(*([(color, color)]*4))
        self.assertEqual(background_pixels(edges, 900, 1600, 1, 1, 3),
                         bytes((*color, 255))*4096)
