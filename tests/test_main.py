"""Exercise composition, arguments and configuration without loading SDL."""

import contextlib
import io
import json
import logging
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from art_mirror import __main__ as cli
from art_mirror.gallery import Gallery
from art_mirror.config import MatConfig


class MainTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.config = self.root / "gallery.json"
        self.images = self.root / "photos"
        self.images.mkdir()
        self.image = self.images / "art.jpg"
        self.image.write_bytes(b"candidate")
        self.config.write_text(json.dumps({
            "images_directory": "photos", "interval_seconds": 2.5,
        }), encoding="utf-8")

        def mock(name, **kwargs):
            patcher = patch.object(cli, name, **kwargs)
            self.addCleanup(patcher.stop)
            return patcher.start()

        self.renderer = mock("SDLRenderer")
        self.gallery = mock("Gallery", wraps=Gallery)
        self.application = mock("Application")
        self.application.return_value.run.return_value = 0
        self.logging_config = patch.object(cli.logging, "basicConfig")
        self.addCleanup(self.logging_config.stop)
        self.configure_logging = self.logging_config.start()

    def args(self, *extra):
        return ["--config", str(self.config), *extra]

    def test_composes_real_config_and_catalog_with_application(self):
        self.assertEqual(cli.main(self.args("--windowed")), 0)
        self.renderer.assert_called_once_with(fullscreen=False, rotation=0, fit="cover", auto_crop_limit_percent=40.0)
        self.gallery.assert_called_once_with([self.image], order="random")
        gallery, renderer, seconds = self.application.call_args.args
        self.assertIsInstance(gallery, Gallery)
        self.assertEqual(gallery.next_candidate(), self.image)
        self.assertIs(renderer, self.renderer.return_value)
        self.assertEqual(seconds, 2.5)
        self.application.return_value.run.assert_called_once_with()

    def test_explicit_sdl3_uses_same_application_without_sdl2(self):
        with patch.object(cli, "SDL3Renderer") as sdl3:
            self.assertEqual(cli.main(self.args("--renderer", "sdl3", "--windowed")), 0)
        self.renderer.assert_not_called()
        sdl3.assert_called_once_with(fullscreen=False, rotation=0, fit="cover",
                                     auto_crop_limit_percent=40.0, mat=MatConfig())
        self.assertIs(self.application.call_args.args[1], sdl3.return_value)

    def test_enabled_mat_requires_sdl3(self):
        self.config.write_text(json.dumps({"mat": {"enabled": True}}), encoding="utf-8")
        with self.assertLogs(cli.__name__, level="ERROR") as logs:
            self.assertEqual(cli.main(self.args()), 1)
        self.assertIn("requires --renderer sdl3", logs.output[0])
        self.renderer.assert_not_called()

    def test_mat_passed_to_sdl3(self):
        self.config.write_text(json.dumps({"mat": {"enabled": True, "color": "#123456",
                                                   "margin_percent": 20}}), encoding="utf-8")
        with patch.object(cli, "SDL3Renderer") as sdl3:
            self.assertEqual(cli.main(self.args("--renderer", "sdl3", "--windowed")), 0)
        self.assertEqual(sdl3.call_args.kwargs["mat"], MatConfig(True, "#123456", 20))

    def test_motion_composes_sdl3_and_passes_bounded_duration(self):
        with patch.object(cli, "SDL3Renderer") as sdl3, patch.object(cli, "OpenCVBackgroundDetector") as detector, \
                patch.object(cli, "MotionApplication") as motion, patch.object(cli, "SDL3Capture") as capture:
            motion.return_value.run.return_value = 0
            self.assertEqual(cli.main(self.args("--motion", "--renderer", "sdl3", "--camera", "1",
                                                "--camera-profile", "lightweight", "--duration", "60")), 0)
            gallery, renderer, factory, supplied_detector, interval = motion.call_args.args
            self.assertIs(renderer, sdl3.return_value)
            self.assertIs(supplied_detector, detector.return_value)
            self.assertEqual(interval, 2.5)
            factory(cli.Mode.GALLERY)
            self.assertIs(capture.call_args.kwargs["mode_selector"], cli.select_detection_mode)
            self.assertEqual(capture.call_args.args, (cli.CameraProfile.LIGHTWEIGHT, 1))
            factory(cli.Mode.MIRROR)
            self.assertIsNone(capture.call_args.kwargs["mode_selector"])
            motion.return_value.run.assert_called_once_with(60)
            self.application.assert_not_called()

    def test_opencv_detector_composition_and_missing_dependency(self):
        for backend in cli.OPENCV_DETECTORS:
            with self.subTest(backend=backend), patch.object(cli, "SDL3Renderer"), \
                    patch.object(cli, "OpenCVBackgroundDetector") as detector, \
                    patch.object(cli, "MotionApplication") as motion:
                motion.return_value.run.return_value = 0
                args = self.args("--renderer", "sdl3", "--motion", "--detector", backend,
                                 "--foreground-percent", "35", "--duration", "30")
                self.assertEqual(cli.main(args), 0)
                detector.assert_called_once_with(backend=backend, foreground_percent=35)
                self.assertIs(motion.call_args.args[3], detector.return_value)
                self.assertEqual(motion.call_args.kwargs["initial_detector_timeout_seconds"], 12)
                detector.side_effect = cli.DetectorError("Missing OpenCV")
                self.assertEqual(cli.main(args), 0)
                self.assertIsNone(motion.call_args.args[3])

    def test_default_motion_uses_opencv_at_63_percent(self):
        with patch.object(cli, "SDL3Renderer"), patch.object(cli, "OpenCVBackgroundDetector") as detector, \
                patch.object(cli, "MotionApplication") as motion:
            motion.return_value.run.return_value = 0
            args = self.args("--motion", "--renderer", "sdl3", "--duration", "2")
            self.assertEqual(cli.main(args), 0)
            detector.assert_called_once_with(backend="opencv-absdiff", foreground_percent=63)
            self.assertIs(motion.call_args.args[3], detector.return_value)
            detector.side_effect = cli.DetectorError("Missing OpenCV")
            self.assertEqual(cli.main(args), 0)
            self.assertIsNone(motion.call_args.args[3])

    def test_motion_diagnostics_opt_in(self):
        with patch.object(cli, "SDL3Renderer"), patch.object(cli, "OpenCVBackgroundDetector"), \
                patch.object(cli, "MotionApplication") as motion:
            motion.return_value.run.return_value = 0
            self.assertEqual(cli.main(self.args("--renderer", "sdl3", "--motion",
                                                "--motion-diagnostics", "--duration", "5")), 0)
            self.assertTrue(motion.call_args.kwargs["diagnostics"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli.main(self.args("--motion-diagnostics"))

    def test_invalid_detector_flags(self):
        for args in (("--detector", "opencv-absdiff"), ("--foreground-percent", "65"),
                     ("--motion", "--renderer", "sdl3", "--detector", "motion"),
                     ("--motion", "--renderer", "sdl3", "--detector", "background"),
                     ("--motion", "--renderer", "sdl3", "--detector", "opencv-absdiff",
                      "--foreground-percent", "nan")):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cli.main(self.args(*args))

    def test_motion_requires_sdl3(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli.main(self.args("--motion"))

    def test_invalid_renderer_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            cli.main(self.args("--renderer", "other"))
        self.assertEqual(error.exception.code, 2)
        self.renderer.assert_not_called()

    def test_composes_sequential_order_from_configuration(self):
        data = json.loads(self.config.read_text(encoding="utf-8"))
        data["order"] = "sequential"
        self.config.write_text(json.dumps(data), encoding="utf-8")
        another = self.images / "A.png"
        another.write_bytes(b"candidate")
        with self.assertLogs(cli.__name__, level="INFO") as logs:
            self.assertEqual(cli.main(self.args()), 0)
        self.gallery.assert_called_once_with([another, self.image], order="sequential")
        gallery = self.application.call_args.args[0]
        self.assertEqual(gallery.next_candidate(), another)
        self.assertIn("order=sequential", logs.output[0])

    def test_contain_is_passed_to_renderer(self):
        data = json.loads(self.config.read_text(encoding="utf-8"))
        data["fit"] = "contain"
        self.config.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(cli.main(self.args()), 0)
        self.renderer.assert_called_once_with(fullscreen=True, rotation=0, fit="contain", auto_crop_limit_percent=40.0)

    def test_auto_fit_and_configured_limit_are_passed_to_renderer(self):
        data = json.loads(self.config.read_text(encoding="utf-8"))
        data.update(fit="auto", auto_crop_limit_percent=36.5)
        self.config.write_text(json.dumps(data), encoding="utf-8")
        with self.assertLogs(cli.__name__, level="INFO") as logs:
            self.assertEqual(cli.main(self.args()), 0)
        self.renderer.assert_called_once_with(fullscreen=True, rotation=0, fit="auto",
                                             auto_crop_limit_percent=36.5)
        self.assertIn("auto_crop_limit_percent=36.5", logs.output[0])

    def test_invalid_auto_crop_limit_returns_before_renderer(self):
        self.config.write_text('{"fit": "auto", "auto_crop_limit_percent": 101}', encoding="utf-8")
        with self.assertLogs(cli.__name__, level="ERROR"):
            self.assertEqual(cli.main(self.args()), 1)
        self.renderer.assert_not_called()

    def test_invalid_fit_returns_before_renderer(self):
        self.config.write_text('{"fit": "stretch"}', encoding="utf-8")
        with self.assertLogs(cli.__name__, level="ERROR"):
            self.assertEqual(cli.main(self.args()), 1)
        self.renderer.assert_not_called()

    def test_invalid_order_returns_before_renderer(self):
        self.config.write_text('{"order": "unknown"}', encoding="utf-8")
        with self.assertLogs(cli.__name__, level="ERROR"):
            self.assertEqual(cli.main(self.args()), 1)
        self.renderer.assert_not_called()

    def test_default_config_is_config_json_in_working_directory(self):
        with patch.object(cli, "load_config", side_effect=cli.ConfigError("test")) as load:
            with self.assertLogs(cli.__name__, level="ERROR"):
                self.assertEqual(cli.main([]), 1)
            load.assert_called_once_with(Path("config.json"))

    def test_fullscreen_and_explicit_rotation(self):
        self.assertEqual(cli.main(self.args("--rotation", "270")), 0)
        self.renderer.assert_called_once_with(fullscreen=True, rotation=270, fit="cover", auto_crop_limit_percent=40.0)

    def test_default_fullscreen_zero_rotation(self):
        self.assertEqual(cli.main(self.args()), 0)
        self.renderer.assert_called_once_with(fullscreen=True, rotation=0, fit="cover", auto_crop_limit_percent=40.0)

    def test_logging_is_configured_once_for_console(self):
        self.assertEqual(cli.main(self.args()), 0)
        self.configure_logging.assert_called_once()
        options = self.configure_logging.call_args.kwargs
        self.assertEqual(options["level"], logging.INFO)
        for token in ("%(asctime)s", "%(levelname)s", "%(name)s", "%(message)s"):
            self.assertIn(token, options["format"])
        self.assertNotIn("filename", options)
        self.assertNotIn("handlers", options)

    def test_invalid_config_exits_before_renderer_or_catalog(self):
        self.config.write_text('{"interval_seconds": 0}', encoding="utf-8")
        with patch.object(cli, "discover_images") as catalog:
            with self.assertLogs(cli.__name__, level="ERROR") as logs:
                self.assertEqual(cli.main(self.args()), 1)
            catalog.assert_not_called()
        self.assertIn("interval_seconds", logs.output[0])
        self.renderer.assert_not_called()
        self.application.assert_not_called()

    def test_missing_config_is_diagnosed(self):
        self.config.unlink()
        with self.assertLogs(cli.__name__, level="ERROR") as logs:
            self.assertEqual(cli.main(self.args()), 1)
        self.assertIn("Cannot read configuration", logs.output[0])
        self.renderer.assert_not_called()

    def test_missing_catalog_logs_reason_and_runs_empty_gallery(self):
        self.image.unlink()
        self.images.rmdir()
        with self.assertLogs(cli.__name__, level="WARNING") as logs:
            self.assertEqual(cli.main(self.args()), 0)
        self.assertIn("Cannot scan image directory", logs.output[0])
        self.gallery.assert_called_once_with([], order="random")
        self.application.return_value.run.assert_called_once_with()

    def test_empty_catalog_is_passed_to_application(self):
        self.image.unlink()
        self.assertEqual(cli.main(self.args()), 0)
        self.gallery.assert_called_once_with([], order="random")

    def test_application_exit_code_is_forwarded(self):
        for code in (1, 130):
            with self.subTest(code=code):
                self.application.return_value.run.return_value = code
                self.assertEqual(cli.main(self.args()), code)

    def test_interrupt_during_composition_returns_130(self):
        with patch.object(cli, "discover_images", side_effect=KeyboardInterrupt):
            self.assertEqual(cli.main(self.args()), 130)
        self.renderer.assert_not_called()

    def test_invalid_rotation_and_windowed_rotation_are_rejected(self):
        for arguments in (["--rotation", "180"], ["--windowed", "--rotation", "90"]):
            with self.subTest(arguments=arguments), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    cli.main(self.args(*arguments))
                self.assertEqual(error.exception.code, 2)
        self.renderer.assert_not_called()

    def test_help_exits_without_constructing_renderer(self):
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            with self.assertRaises(SystemExit) as error:
                cli.main(["--help"])
        self.assertEqual(error.exception.code, 0)
        for name in ("--config", "--windowed", "--rotation"):
            self.assertIn(name, stdout.getvalue())
        self.renderer.assert_not_called()


if __name__ == "__main__":
    unittest.main()
