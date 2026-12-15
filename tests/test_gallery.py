import random
import unittest
from pathlib import Path

from art_mirror.gallery import Gallery


class GalleryTests(unittest.TestCase):
    def setUp(self):
        self.paths = [Path(f"painting_{i}.jpg") for i in range(5)]

    def create_gallery(self, paths=None, seed=42):
        return Gallery(self.paths if paths is None else paths, rng=random.Random(seed))

    def present_next(self, gallery):
        candidate = gallery.next_candidate()
        self.assertIsNotNone(candidate)
        gallery.mark_presented(candidate)
        return candidate

    def test_empty_gallery_has_no_candidate_or_current_image(self):
        gallery = self.create_gallery([])

        self.assertIsNone(gallery.current)
        self.assertIsNone(gallery.next_candidate())

    def test_candidate_does_not_become_current_until_confirmed(self):
        gallery = self.create_gallery()
        candidate = gallery.next_candidate()

        self.assertIsNone(gallery.current)
        self.assertEqual(gallery.next_candidate(), candidate)

        gallery.mark_presented(candidate)
        self.assertEqual(gallery.current, candidate)

        next_candidate = gallery.next_candidate()
        self.assertNotEqual(next_candidate, candidate)
        self.assertEqual(gallery.current, candidate)

    def test_single_image_is_not_reloaded_after_presentation(self):
        image = self.paths[0]
        gallery = self.create_gallery([image])

        self.assertEqual(self.present_next(gallery), image)

        for _ in range(10):
            self.assertIsNone(gallery.next_candidate())
            self.assertEqual(gallery.current, image)

    def test_single_invalid_image_leaves_empty_gallery(self):
        image = self.paths[0]
        gallery = self.create_gallery([image])

        self.assertEqual(gallery.next_candidate(), image)
        gallery.mark_invalid(image)

        self.assertIsNone(gallery.current)
        self.assertIsNone(gallery.next_candidate())

    def test_every_image_is_presented_once_per_cycle(self):
        gallery = self.create_gallery()

        for _ in range(4):
            cycle = [self.present_next(gallery) for _ in self.paths]

            self.assertCountEqual(cycle, self.paths)

    def test_no_repeat_between_cycles(self):
        for seed in range(20):
            with self.subTest(seed=seed):
                gallery = self.create_gallery(seed=seed)
                previous_last = None

                for _ in range(4):
                    cycle = [self.present_next(gallery) for _ in self.paths]
                    self.assertNotEqual(cycle[0], previous_last)
                    previous_last = cycle[-1]

    def test_two_images_alternate_across_cycles(self):
        gallery = self.create_gallery(self.paths[:2])
        order = [self.present_next(gallery) for _ in range(12)]

        self.assertCountEqual(order[:2], self.paths[:2])
        self.assertTrue(all(a != b for a, b in zip(order, order[1:])))

    def test_seeded_random_selection_is_reproducible(self):
        first = self.create_gallery(seed=17)
        second = self.create_gallery(seed=17)

        self.assertEqual(
            [self.present_next(first) for _ in range(15)],
            [self.present_next(second) for _ in range(15)],
        )

    def test_six_images_random_no_repeat_within_or_across_cycle_boundary(self):
        paths = [Path(f"concert_{i}.jpg") for i in range(6)]
        for seed in range(200):
            with self.subTest(seed=seed):
                gallery = Gallery(paths, rng=random.Random(seed), order="random")
                last = None
                for _ in range(5):
                    cycle = [self.present_next(gallery) for _ in paths]
                    self.assertCountEqual(cycle, paths)
                    self.assertNotEqual(cycle[0], last)
                    last = cycle[-1]

    def test_sequential_sorts_case_insensitive_and_repeats_exact_order(self):
        paths = [Path("z.jpg"), Path("B.png"), Path("a.jpg"), Path("Archive.jpg")]
        gallery = Gallery(paths, order="sequential")
        expected = [Path("a.jpg"), Path("Archive.jpg"), Path("B.png"), Path("z.jpg")]
        for _ in range(3):
            self.assertEqual([self.present_next(gallery) for _ in expected], expected)
        self.assertEqual(paths, [Path("z.jpg"), Path("B.png"), Path("a.jpg"), Path("Archive.jpg")])

    def test_sequential_case_ties_are_deterministic_and_paths_deduplicated(self):
        paths = [Path("a.jpg"), Path("A.jpg"), Path("a.jpg"), Path("B.jpg")]
        gallery = Gallery(paths, order="sequential")
        expected = [Path("A.jpg"), Path("a.jpg"), Path("B.jpg")]
        self.assertEqual([self.present_next(gallery) for _ in expected], expected)

    def test_sequential_skips_invalid_in_same_order_each_cycle(self):
        gallery = Gallery(reversed(self.paths), order="sequential")
        self.assertEqual(self.present_next(gallery), self.paths[0])
        self.assertEqual(gallery.next_candidate(), self.paths[1])
        gallery.mark_invalid(self.paths[1])
        self.assertEqual(gallery.current, self.paths[0])
        self.assertEqual([self.present_next(gallery) for _ in range(3)], self.paths[2:])
        expected = [self.paths[0], *self.paths[2:]]
        self.assertEqual([self.present_next(gallery) for _ in expected], expected)

    def test_sequential_when_only_current_remains_never_reloads(self):
        gallery = Gallery(self.paths[:3], order="sequential")
        first = self.present_next(gallery)
        for _ in range(2):
            gallery.mark_invalid(gallery.next_candidate())
        self.assertEqual(gallery.current, first)
        self.assertIsNone(gallery.next_candidate())

    def test_sequential_empty_and_single_valid_gallery(self):
        self.assertIsNone(Gallery([], order="sequential").next_candidate())
        gallery = Gallery(self.paths[:1], order="sequential")
        self.assertEqual(self.present_next(gallery), self.paths[0])
        self.assertIsNone(gallery.next_candidate())

    def test_sequential_does_not_use_random_number_generator(self):
        class UnusedRandom(random.Random):
            def shuffle(self, x):
                raise AssertionError("Unexpected shuffle")
            def randrange(self, *args, **kwargs):
                raise AssertionError("Unexpected random selection")

        gallery = Gallery(self.paths, order="sequential", rng=UnusedRandom())
        self.assertEqual([self.present_next(gallery) for _ in range(10)], self.paths * 2)

    def test_invalid_order_is_rejected(self):
        for order in ("ordered", "", None):
            with self.subTest(order=order), self.assertRaises(ValueError):
                Gallery(self.paths, order=order)

    def test_different_seeds_produce_different_orders(self):
        orders = set()
        for seed in range(10):
            gallery = self.create_gallery(seed=seed)
            orders.add(tuple(self.present_next(gallery) for _ in self.paths))

        self.assertGreater(len(orders), 1)

    def test_duplicate_paths_are_not_repeated_and_input_is_not_modified(self):
        paths = [self.paths[0], self.paths[1], self.paths[0]]
        original = paths.copy()
        gallery = self.create_gallery(paths)

        cycle = [self.present_next(gallery) for _ in range(2)]

        self.assertCountEqual(cycle, self.paths[:2])
        self.assertEqual(paths, original)
        self.assertNotEqual(self.present_next(gallery), cycle[-1])

    def test_accepts_an_iterable_of_paths(self):
        gallery = self.create_gallery(iter(self.paths))
        cycle = [self.present_next(gallery) for _ in self.paths]

        self.assertCountEqual(cycle, self.paths)

    def test_invalid_candidate_is_excluded_from_future_cycles(self):
        gallery = self.create_gallery()
        invalid = gallery.next_candidate()

        gallery.mark_invalid(invalid)

        expected = [path for path in self.paths if path != invalid]
        for _ in range(3):
            cycle = [self.present_next(gallery) for _ in expected]
            self.assertCountEqual(cycle, expected)

    def test_failed_candidate_preserves_current_image(self):
        gallery = self.create_gallery()
        current = self.present_next(gallery)
        invalid = gallery.next_candidate()

        gallery.mark_invalid(invalid)

        self.assertEqual(gallery.current, current)
        self.assertNotEqual(gallery.next_candidate(), invalid)

    def test_all_invalid_images_are_tried_only_once(self):
        gallery = self.create_gallery()
        attempts = []
        for _ in self.paths:
            candidate = gallery.next_candidate()
            attempts.append(candidate)
            gallery.mark_invalid(candidate)

        self.assertCountEqual(attempts, self.paths)
        self.assertIsNone(gallery.next_candidate())
        self.assertIsNone(gallery.next_candidate())
        self.assertIsNone(gallery.current)

    def test_current_image_is_kept_when_all_alternatives_fail(self):
        gallery = self.create_gallery()
        current = self.present_next(gallery)

        for _ in range(len(self.paths) - 1):
            invalid = gallery.next_candidate()
            self.assertNotEqual(invalid, current)
            gallery.mark_invalid(invalid)

        self.assertIsNone(gallery.next_candidate())
        self.assertEqual(gallery.current, current)

    def test_failure_at_cycle_boundary_does_not_repeat_current(self):
        for seed in range(50):
            with self.subTest(seed=seed):
                gallery = self.create_gallery(self.paths[:3], seed=seed)
                for _ in range(3):
                    current = self.present_next(gallery)

                invalid = gallery.next_candidate()
                self.assertNotEqual(invalid, current)
                gallery.mark_invalid(invalid)

                next_image = self.present_next(gallery)
                self.assertNotIn(next_image, (current, invalid))
                self.assertEqual(self.present_next(gallery), current)

    def test_confirmation_requires_a_pending_candidate(self):
        gallery = self.create_gallery()
        with self.assertRaises(ValueError):
            gallery.mark_presented(self.paths[0])
        with self.assertRaises(ValueError):
            gallery.mark_invalid(self.paths[0])

    def test_confirmation_of_different_path_is_rejected(self):
        gallery = self.create_gallery()
        candidate = gallery.next_candidate()
        other = next(path for path in self.paths if path != candidate)

        with self.assertRaises(ValueError):
            gallery.mark_presented(other)
        with self.assertRaises(ValueError):
            gallery.mark_invalid(other)

        self.assertIsNone(gallery.current)
        self.assertEqual(gallery.next_candidate(), candidate)


if __name__ == "__main__":
    unittest.main()
