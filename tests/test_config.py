import json
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

from art_mirror.config import Config, ConfigError, MatConfig, load_config


class LoadConfigTests(unittest.TestCase):
    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.directory = Path(temporary_directory.name).resolve()
        self.path = self.directory / "config.json"

    def write_config(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def test_loads_configured_values(self):
        self.write_config({"images_directory": "art", "interval_seconds": 2})
        config = load_config(self.path)

        self.assertIsInstance(config, Config)
        self.assertEqual(config.images_directory, self.directory / "art")
        self.assertEqual(config.interval_seconds, 2)

    def test_defaults_when_keys_are_absent(self):
        self.write_config({})
        config = load_config(self.path)

        self.assertEqual(config.images_directory, self.directory / "images")
        self.assertEqual(config.interval_seconds, 600)

    def test_order_defaults_to_random(self):
        self.write_config({})
        self.assertEqual(load_config(self.path).order, "random")

    def test_supported_orders(self):
        for order in ("random", "sequential"):
            with self.subTest(order=order):
                self.write_config({"order": order})
                self.assertEqual(load_config(self.path).order, order)

    def test_invalid_orders(self):
        for order in ("", "RANDOM", " sequential", "shuffle", 0, True, None, [], {}):
            with self.subTest(order=order):
                self.write_config({"order": order})
                with self.assertRaisesRegex(ConfigError, "order"):
                    load_config(self.path)

    def test_fit_defaults_to_cover_and_accepts_all_modes(self):
        self.write_config({})
        self.assertEqual(load_config(self.path).fit, "cover")
        for fit in ("cover", "contain", "auto"):
            with self.subTest(fit=fit):
                self.write_config({"fit": fit})
                self.assertEqual(load_config(self.path).fit, fit)

    def test_auto_crop_limit_defaults_to_forty_percent(self):
        self.write_config({"fit": "auto"})
        self.assertEqual(load_config(self.path).auto_crop_limit_percent, 40)

    def test_auto_crop_limit_is_configurable_including_endpoints(self):
        for value in (0, 25.5, 40, 100):
            with self.subTest(value=value):
                self.write_config({"fit": "auto", "auto_crop_limit_percent": value})
                self.assertEqual(load_config(self.path).auto_crop_limit_percent, value)

    def test_invalid_auto_crop_limits_are_rejected_even_in_manual_modes(self):
        for value in (-1, 101, True, None, "40", [], {}, float("nan"), float("inf"), 10**400):
            with self.subTest(value=value):
                self.write_config({"fit": "cover", "auto_crop_limit_percent": value})
                with self.assertRaises(ConfigError):
                    load_config(self.path)

    def test_invalid_fit_values(self):
        for fit in ("", "stretch", "CONTAIN", None, True, [], {}):
            with self.subTest(fit=fit):
                self.write_config({"fit": fit})
                with self.assertRaisesRegex(ConfigError, "fit"):
                    load_config(self.path)

    def test_mat_defaults_disabled(self):
        self.write_config({})
        self.assertEqual(load_config(self.path).mat, MatConfig())
        self.assertFalse(load_config(self.path).mat.enabled)

    def test_mat_config_parses_color_and_margin(self):
        self.write_config({"mat": {"enabled": True, "color": "#aBc123", "margin_percent": 12.5}})
        mat = load_config(self.path).mat
        self.assertEqual(mat, MatConfig(True, "#ABC123", 12.5))
        self.assertEqual(mat.rgb, (171, 193, 35))

    def test_mat_partial_settings_and_endpoints(self):
        for margin in (0, 30):
            self.write_config({"mat": {"enabled": True, "margin_percent": margin}})
            self.assertEqual(load_config(self.path).mat, MatConfig(True, "#EAE4D8", margin))

    def test_adaptive_mat_color_mode(self):
        self.write_config({"mat": {"enabled": True, "color_mode": "adaptive", "color": "#000000"}})
        self.assertEqual(load_config(self.path).mat, MatConfig(True, "#000000", 10, "adaptive"))
        self.assertEqual(MatConfig().color_mode, "solid")

    def test_adaptive_edges_mat_color_mode(self):
        self.write_config({"mat": {"enabled": True, "color_mode": "adaptive_edges"}})
        self.assertEqual(load_config(self.path).mat.color_mode, "adaptive_edges")

    def test_invalid_mat_values(self):
        for mat in (None, True, [], "true", {"enabled": 1}, {"color": "#abc"},
                    {"color": "#12345678"}, {"color": 123}, {"color": "#XYZ000"},
                    {"margin_percent": -1}, {"margin_percent": 31},
                    {"margin_percent": True}, {"margin_percent": "10"},
                    {"margin_percent": float("inf")}, {"margin_percent": float("nan")},
                    {"margin_percent": 10**400}, {"unknown": 1}, {"color_mode": "auto"}, {"color_mode": None},
                    {"color_mode": True}, {"color_mode": []}):
            with self.subTest(mat=mat):
                self.write_config({"mat": mat})
                with self.assertRaises(ConfigError):
                    load_config(self.path)

    def test_default_interval_with_custom_directory(self):
        self.write_config({"images_directory": "photos"})
        self.assertEqual(load_config(self.path).interval_seconds, 600)

    def test_relative_directory_resolved_from_config_location(self):
        self.path = self.directory / "settings" / "config.json"
        self.path.parent.mkdir()
        self.write_config({"images_directory": "../photos"})

        self.assertEqual(load_config(self.path).images_directory, self.directory / "photos")

    def test_absolute_directory(self):
        images = self.directory / "my photos"
        self.write_config({"images_directory": str(images)})

        self.assertEqual(load_config(self.path).images_directory, images)

    def test_directory_need_not_exist_yet(self):
        self.write_config({"images_directory": "not-created"})
        config = load_config(self.path)

        self.assertFalse(config.images_directory.exists())
        self.assertEqual(config.images_directory, self.directory / "not-created")

    def test_fractional_interval(self):
        self.write_config({"interval_seconds": 2.5})
        self.assertEqual(load_config(self.path).interval_seconds, 2.5)

    def test_invalid_intervals(self):
        values = [0, -1, "600", True, False, None, [], {},
                  float("nan"), float("inf"), float("-inf"), 10 ** 400]

        for value in values:
            with self.subTest(value=value):
                self.write_config({"interval_seconds": value})
                with self.assertRaises(ConfigError):
                    load_config(self.path)

    def test_invalid_directory_values(self):
        for value in ("", "   ", 123, None, True, [], {}, "bad\x00path"):
            with self.subTest(value=value):
                self.write_config({"images_directory": value})
                with self.assertRaisesRegex(ConfigError, "images_directory"):
                    load_config(self.path)

    def test_invalid_json_has_clear_error(self):
        self.path.write_text('{"images_directory":', encoding="utf-8")

        with self.assertRaisesRegex(ConfigError, r"config\.json"):
            load_config(self.path)

    def test_missing_config_file(self):
        with self.assertRaisesRegex(ConfigError, r"config\.json"):
            load_config(self.path)

    def test_non_object_json_is_rejected(self):
        for value in ([], None, "images", 600, True):
            with self.subTest(value=value):
                self.write_config(value)
                with self.assertRaises(ConfigError):
                    load_config(self.path)

    def test_non_utf8_file_is_rejected(self):
        self.path.write_bytes(b"\xff\xfe\x00")

        with self.assertRaises(ConfigError):
            load_config(self.path)

    def test_config_is_immutable(self):
        self.write_config({})
        config = load_config(self.path)

        with self.assertRaises(FrozenInstanceError):
            config.interval_seconds = 10


if __name__ == "__main__":
    unittest.main()
