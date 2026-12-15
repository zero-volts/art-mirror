import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from art_mirror.catalog import CatalogError, discover_images
from art_mirror.config import load_config


class DiscoverImagesTests(unittest.TestCase):
    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.directory = Path(temporary_directory.name).resolve()
        self.images = self.directory / "images"
        self.images.mkdir()

    def create_file(self, name):
        path = self.images / name
        path.write_bytes(b"not decoded by the catalog")
        return path

    def test_discovers_supported_extensions_case_insensitively(self):
        paths = [
            self.create_file("a.jpg"),
            self.create_file("b.JPEG"),
            self.create_file("c.PnG"),
        ]

        self.assertEqual(discover_images(self.images), paths)

    def test_one_image(self):
        path = self.create_file("painting.png")

        self.assertEqual(discover_images(self.images), [path])

    def test_ignores_unsupported_extensions(self):
        for name in ("notes.txt", "image.gif", "photo.webp", "file", "fake.jpg.txt"):
            self.create_file(name)
        path = self.create_file("valid.jpeg")

        self.assertEqual(discover_images(self.images), [path])

    def test_empty_directory_returns_empty_list(self):
        self.assertEqual(discover_images(self.images), [])

    def test_does_not_recurse_or_treat_directories_as_images(self):
        nested = self.images / "album.jpg"
        nested.mkdir()
        (nested / "nested.png").touch()
        path = self.create_file("root.png")

        self.assertEqual(discover_images(self.images), [path])

    def test_returns_stable_order_independent_of_creation_order(self):
        last = self.create_file("z.png")
        first = self.create_file("a.jpg")
        middle = self.create_file("m.jpeg")

        self.assertEqual(discover_images(self.images), [first, middle, last])
        self.assertEqual(discover_images(self.images), [first, middle, last])

    def test_only_returns_regular_files_not_symbolic_links(self):
        path = self.create_file("original.jpg")
        (self.images / "alias.jpg").symlink_to(path)
        (self.images / "broken.png").symlink_to(self.images / "missing.png")

        self.assertEqual(discover_images(self.images), [path])

    def test_does_not_read_or_decode_image_contents(self):
        path = self.create_file("corrupt.png")

        with patch.object(Path, "open", side_effect=AssertionError("Do not read pixels")):
            self.assertEqual(discover_images(self.images), [path])

    def test_returns_absolute_paths_for_relative_directory(self):
        path = self.create_file("photo.png")
        relative_directory = Path(os.path.relpath(self.images, Path.cwd()))

        self.assertEqual(discover_images(relative_directory), [path])

    def test_missing_directory_raises_catalog_error(self):
        missing = self.directory / "missing"

        with self.assertRaisesRegex(CatalogError, "missing"):
            discover_images(missing)

    def test_file_instead_of_directory_raises_catalog_error(self):
        path = self.create_file("image.jpg")

        with self.assertRaisesRegex(CatalogError, "image.jpg"):
            discover_images(path)

    def test_permission_denied_raises_catalog_error(self):
        with patch("art_mirror.catalog.os.scandir", side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(CatalogError, "denied"):
                discover_images(self.images)

    def test_integrates_with_loaded_config(self):
        config_path = self.directory / "config.json"
        config_path.write_text('{"images_directory": "images"}', encoding="utf-8")
        path = self.create_file("photo.jpg")

        config = load_config(config_path)

        self.assertEqual(discover_images(config.images_directory), [path])


if __name__ == "__main__":
    unittest.main()
