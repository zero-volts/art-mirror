import unittest
from render_images import cover_rect


class CoverTests(unittest.TestCase):
    def test_landscape_to_portrait(self):
        self.assertEqual(cover_rect(1600, 900, 450, 800), (547, 0, 506, 900))

    def test_portrait_to_landscape(self):
        self.assertEqual(cover_rect(900, 1600, 800, 450), (0, 547, 900, 506))

    def test_same_ratio(self):
        self.assertEqual(cover_rect(900, 1600, 450, 800), (0, 0, 900, 1600))

    def test_invalid_dimension(self):
        with self.assertRaises(ValueError):
            cover_rect(100, 0, 450, 800)

    def test_extreme_ratio_never_produces_zero(self):
        self.assertEqual(cover_rect(1000, 1, 1, 1000), (499, 0, 1, 1))


if __name__ == "__main__":
    unittest.main()
