"""Exercise the SDL adapter with mocked native calls, without loading SDL."""

import ctypes
import unittest
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from art_mirror.renderer import InvalidImageError, RendererError, RendererEvent
from art_mirror.renderers.sdl_renderer import SDLRenderer


class Rect(ctypes.Structure):
    _fields_ = [(field, ctypes.c_int) for field in ("x", "y", "w", "h")]


class FRect(ctypes.Structure):
    _fields_ = [(field, ctypes.c_float) for field in ("x", "y", "w", "h")]


class RendererInfo(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("flags", ctypes.c_uint),
                ("max_texture_width", ctypes.c_int), ("max_texture_height", ctypes.c_int)]


class KeySym(ctypes.Structure):
    _fields_ = [("sym", ctypes.c_int)]


class Key(ctypes.Structure):
    _fields_ = [("keysym", KeySym)]


class Window(ctypes.Structure):
    _fields_ = [("event", ctypes.c_uint)]


class Event(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint), ("key", Key), ("window", Window)]


class SDLRendererTests(unittest.TestCase):
    def setUp(self):
        self.sdl, self.img = Mock(), Mock()
        constants = {
            "SDL_INIT_VIDEO": 32, "SDL_WINDOW_FULLSCREEN_DESKTOP": 4097,
            "SDL_WINDOW_RESIZABLE": 32, "SDL_WINDOWPOS_CENTERED": 0,
            "SDL_RENDERER_ACCELERATED": 2, "SDL_FLIP_NONE": 0, "SDL_QUERY": -1,
            "SDL_ENABLE": 1, "SDL_DISABLE": 0, "SDL_QUIT": 256,
            "SDL_BLENDMODE_NONE": 0, "SDL_BLENDMODE_BLEND": 1, "SDL_PIXELFORMAT_RGBA32": 32,
            "SDL_KEYDOWN": 768, "SDLK_ESCAPE": 27, "SDL_WINDOWEVENT": 512,
            "SDL_WINDOWEVENT_EXPOSED": 3, "SDL_WINDOWEVENT_SIZE_CHANGED": 6,
            "SDL_WINDOWEVENT_RESTORED": 9, "SDL_WINDOWEVENT_CLOSE": 14,
            "SDL_RENDER_DEVICE_RESET": 8193, "SDL_RENDER_TARGETS_RESET": 8192,
        }
        self.sdl.configure_mock(**constants)
        self.sdl.SDL_Rect = Rect
        self.sdl.SDL_FRect = FRect
        self.sdl.SDL_Event = Event
        self.sdl.SDL_RendererInfo = RendererInfo
        self.sdl.SDL_GetError.return_value = b""
        self.sdl.SDL_InitSubSystem.return_value = 0
        self.img.IMG_INIT_JPG = 1
        self.img.IMG_INIT_PNG = 2
        self.img.IMG_Init.return_value = 3
        self.surface = self.make_surface(1600, 900)
        self.img.IMG_Load.return_value = self.surface
        self.sdl.SDL_HasColorKey.return_value = False
        self.sdl.SDL_SetSurfaceBlendMode.return_value = 0
        self.sdl.SDL_BlitScaled.return_value = 0
        self.sdl.SDL_CreateWindow.return_value = "window"
        self.sdl.SDL_CreateRenderer.return_value = "renderer"
        self.sdl.SDL_CreateTextureFromSurface.return_value = "texture"
        self.sdl.SDL_GetCurrentVideoDriver.return_value = b"mock-video"

        def renderer_info(_, info):
            info._obj.name, info._obj.flags = b"mock-renderer", 2
            info._obj.max_texture_width = info._obj.max_texture_height = 2048
            return 0

        def output_size(_, width, height):
            width._obj.value, height._obj.value = 450, 800
            return 0

        def texture_size(_, fmt, access, width, height):
            width._obj.value, height._obj.value = 1600, 900
            return 0

        self.sdl.SDL_GetRendererInfo.side_effect = renderer_info
        self.sdl.SDL_GetRendererOutputSize.side_effect = output_size
        self.sdl.SDL_QueryTexture.side_effect = texture_size
        for name in ("SDL_SetRenderDrawColor", "SDL_RenderClear", "SDL_RenderCopy",
                     "SDL_RenderCopyExF", "SDL_WaitEventTimeout"):
            getattr(self.sdl, name).return_value = 0
        self.sdl.SDL_ShowCursor.side_effect = lambda toggle: 1 if toggle == -1 else toggle
        self.patch = patch("art_mirror.renderers.sdl_renderer._load_libraries",
                           return_value=(self.sdl, self.img))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.renderer = SDLRenderer(fullscreen=False)
        self.addCleanup(lambda: self.renderer.shutdown())
        self.path = Path("/images/art.jpg")

    @staticmethod
    def make_surface(width, height, *, bits=24, alpha=0, palette=None):
        fmt = SimpleNamespace(BitsPerPixel=bits, format=bits, Amask=alpha, palette=palette)
        return SimpleNamespace(contents=SimpleNamespace(w=width, h=height,
                                                       format=SimpleNamespace(contents=fmt)))

    def initialize(self):
        self.renderer.initialize()

    def set_event(self, kind, *, key=0, window_event=0):
        def wait(event, timeout):
            event._obj.type = kind
            event._obj.key.keysym.sym = key
            event._obj.window.event = window_event
            return 1
        self.sdl.SDL_WaitEventTimeout.side_effect = wait

    def test_initialize_windowed_and_codecs(self):
        self.initialize()
        self.sdl.SDL_InitSubSystem.assert_called_once_with(self.sdl.SDL_INIT_VIDEO)
        self.img.IMG_Init.assert_called_once_with(3)
        self.sdl.SDL_CreateWindow.assert_called_once_with(
            b"Art Mirror", 0, 0, 450, 800, self.sdl.SDL_WINDOW_RESIZABLE)
        self.sdl.SDL_CreateRenderer.assert_called_once_with("window", -1, 0)
        self.sdl.SDL_ShowCursor.assert_not_called()

    def set_output_size(self, width, height):
        def output(_, w, h):
            w._obj.value, h._obj.value = width, height
            return 0
        self.sdl.SDL_GetRendererOutputSize.side_effect = output

    def test_fullscreen_portrait_does_not_rotate(self):
        self.renderer = SDLRenderer(fullscreen=True, rotation=0)
        self.initialize()
        self.renderer.present_image(self.path)
        self.sdl.SDL_RenderCopy.assert_called_once()
        self.sdl.SDL_RenderCopyExF.assert_not_called()

    def test_fullscreen_landscape_requires_explicit_rotation(self):
        self.set_output_size(1600, 900)
        self.renderer = SDLRenderer(fullscreen=True)
        with self.assertRaisesRegex(RendererError, "1600x900.*--rotation"):
            self.initialize()
        self.renderer.shutdown()
        self.sdl.SDL_DestroyRenderer.assert_called_once()
        self.sdl.SDL_RenderPresent.assert_not_called()

    def test_portrait_rejects_double_rotation(self):
        self.renderer = SDLRenderer(fullscreen=True, rotation=90)
        with self.assertRaisesRegex(RendererError, "450x800.*--rotation 0"):
            self.initialize()
        self.sdl.SDL_RenderPresent.assert_not_called()

    def test_square_fullscreen_is_not_a_portrait_output(self):
        self.set_output_size(800, 800)
        self.renderer = SDLRenderer(fullscreen=True)
        with self.assertRaisesRegex(RendererError, "800x800.*portrait"):
            self.initialize()

    def test_landscape_rotations_use_centered_float_destination_and_cover(self):
        self.set_output_size(1601, 900)
        for rotation in (90, 270):
            with self.subTest(rotation=rotation):
                self.renderer = SDLRenderer(fullscreen=True, rotation=rotation)
                self.initialize()
                self.sdl.SDL_RenderCopyExF.reset_mock()
                self.renderer.present_image(self.path)
                self.sdl.SDL_RenderCopyExF.assert_called_once()
                args = self.sdl.SDL_RenderCopyExF.call_args.args
                crop, dest = args[2]._obj, args[3]._obj
                self.assertEqual((crop.x, crop.y, crop.w, crop.h), (547, 0, 505, 900))
                self.assertEqual((dest.x, dest.y, dest.w, dest.h), (350.5, -350.5, 900, 1601))
                self.assertEqual(args[4:], (rotation, None, 0))
                self.sdl.SDL_RenderCopy.assert_not_called()
                self.renderer.shutdown()

    def test_rotation_copy_error_is_fatal_and_frees_new_texture(self):
        self.set_output_size(1600, 900)
        self.renderer = SDLRenderer(fullscreen=True, rotation=90)
        self.initialize()
        self.sdl.SDL_RenderCopyExF.return_value = -1
        self.sdl.SDL_GetError.return_value = b"rotate failed"
        with self.assertRaisesRegex(RendererError, "SDL_RenderCopyExF.*art.jpg.*rotate failed"):
            self.renderer.present_image(self.path)
        self.sdl.SDL_DestroyTexture.assert_called_once_with("texture")
        self.sdl.SDL_RenderPresent.assert_not_called()

    def test_output_orientation_change_does_not_apply_double_rotation(self):
        self.set_output_size(1600, 900)
        self.renderer = SDLRenderer(fullscreen=True, rotation=90)
        self.initialize()
        self.renderer.present_image(self.path)
        self.set_output_size(900, 1600)
        self.set_event(self.sdl.SDL_WINDOWEVENT, window_event=self.sdl.SDL_WINDOWEVENT_SIZE_CHANGED)
        with self.assertRaisesRegex(RendererError, "900x1600.*--rotation 0"):
            self.renderer.wait_event(250)

    def test_windowed_rejects_nonzero_rotation(self):
        with self.assertRaises(ValueError):
            SDLRenderer(fullscreen=False, rotation=90)

    def test_invalid_constructor_rotation(self):
        for rotation in (180, True, 90.0):
            with self.subTest(rotation=rotation), self.assertRaises(ValueError):
                SDLRenderer(rotation=rotation)

    def test_fullscreen_hides_cursor_and_restores_previous_state(self):
        self.renderer = SDLRenderer(fullscreen=True)
        self.initialize()
        self.assertEqual(self.sdl.SDL_CreateWindow.call_args.args[-1], 4097)
        self.renderer.shutdown()
        self.assertEqual([call.args[0] for call in self.sdl.SDL_ShowCursor.call_args_list],
                         [-1, 0, 1])

    def test_fullscreen_restores_previously_hidden_cursor(self):
        self.sdl.SDL_ShowCursor.side_effect = lambda toggle: 0 if toggle == -1 else toggle
        self.renderer = SDLRenderer(fullscreen=True)
        self.initialize()
        self.renderer.shutdown()
        self.assertEqual([call.args[0] for call in self.sdl.SDL_ShowCursor.call_args_list],
                         [-1, 0, 0])

    def test_cursor_restore_failure_does_not_prevent_other_cleanup(self):
        self.renderer = SDLRenderer(fullscreen=True)
        self.initialize()
        self.sdl.SDL_ShowCursor.side_effect = None
        self.sdl.SDL_ShowCursor.return_value = -1
        self.sdl.SDL_GetError.return_value = b"cursor restore failed"
        with self.assertRaisesRegex(RendererError, "SDL_ShowCursor.*cursor restore failed"):
            self.renderer.shutdown()
        self.sdl.SDL_DestroyWindow.assert_called_once_with("window")
        self.img.IMG_Quit.assert_called_once()
        self.sdl.SDL_QuitSubSystem.assert_called_once_with(32)
        self.renderer.shutdown()

    def test_missing_codecs_releases_partial_initialization(self):
        self.img.IMG_Init.return_value = 1
        self.sdl.SDL_GetError.return_value = b"PNG library unavailable"
        with self.assertRaisesRegex(RendererError, "IMG_Init.*PNG library unavailable"):
            self.initialize()
        self.renderer.shutdown()
        self.img.IMG_Quit.assert_called_once()
        self.sdl.SDL_QuitSubSystem.assert_called_once_with(32)
        self.sdl.SDL_DestroyWindow.assert_not_called()

    def test_window_failure_releases_initialized_subsystems(self):
        self.sdl.SDL_CreateWindow.return_value = None
        self.sdl.SDL_GetError.return_value = b"no display"
        with self.assertRaisesRegex(RendererError, "SDL_CreateWindow.*no display"):
            self.initialize()
        self.renderer.shutdown()
        self.img.IMG_Quit.assert_called_once()
        self.sdl.SDL_QuitSubSystem.assert_called_once_with(32)
        self.sdl.SDL_DestroyRenderer.assert_not_called()

    def test_renderer_failure_releases_window(self):
        self.sdl.SDL_CreateRenderer.return_value = None
        self.sdl.SDL_GetError.return_value = b"no driver"
        with self.assertRaisesRegex(RendererError, "SDL_CreateRenderer.*no driver"):
            self.initialize()
        self.renderer.shutdown()
        self.sdl.SDL_DestroyWindow.assert_called_once_with("window")

    def test_present_uses_cover_and_frees_surface_before_render(self):
        self.initialize()
        self.renderer.present_image(self.path)
        self.img.IMG_Load.assert_called_once_with(b"/images/art.jpg")
        self.sdl.SDL_CreateTextureFromSurface.assert_called_once_with("renderer", self.surface)
        self.sdl.SDL_FreeSurface.assert_called_once_with(self.surface)
        crop = self.sdl.SDL_RenderCopy.call_args.args[2]._obj
        self.assertEqual((crop.x, crop.y, crop.w, crop.h), (547, 0, 506, 900))
        self.assertIsNone(self.sdl.SDL_RenderCopy.call_args.args[3])
        self.sdl.SDL_RenderPresent.assert_called_once_with("renderer")
        calls = [call[0] for call in self.sdl.mock_calls]
        self.assertLess(calls.index("SDL_FreeSurface"), calls.index("SDL_RenderCopy"))

    def test_large_surface_is_scaled_before_texture_creation(self):
        self.initialize()
        original = self.make_surface(1920, 2644)
        scaled = self.make_surface(1487, 2048)
        self.img.IMG_Load.return_value = original
        self.sdl.SDL_CreateRGBSurfaceWithFormat.return_value = scaled
        with self.assertLogs("art_mirror.renderers.sdl_renderer", level="INFO") as logs:
            self.renderer.present_image(self.path)
        self.sdl.SDL_CreateRGBSurfaceWithFormat.assert_called_once_with(0, 1487, 2048, 24, 24)
        self.sdl.SDL_BlitScaled.assert_called_once_with(original, None, scaled, None)
        self.sdl.SDL_CreateTextureFromSurface.assert_called_once_with("renderer", scaled)
        self.assertEqual([c.args[0] for c in self.sdl.SDL_FreeSurface.call_args_list], [original, scaled])
        self.assertIn("1920x2644 -> 1487x2048", logs.output[0])
        self.sdl.SDL_ConvertSurfaceFormat.assert_not_called()

    def test_compatible_surface_is_not_scaled(self):
        self.initialize()
        self.renderer.present_image(self.path)
        self.sdl.SDL_CreateRGBSurfaceWithFormat.assert_not_called()
        self.sdl.SDL_BlitScaled.assert_not_called()

    def test_indexed_surface_is_converted_before_scaling(self):
        self.initialize()
        original = self.make_surface(3000, 2000, bits=8, palette=object())
        converted = self.make_surface(3000, 2000, bits=32, alpha=255)
        scaled = self.make_surface(2048, 1365, bits=32, alpha=255)
        self.img.IMG_Load.return_value = original
        self.sdl.SDL_ConvertSurfaceFormat.return_value = converted
        self.sdl.SDL_CreateRGBSurfaceWithFormat.return_value = scaled
        self.renderer.present_image(self.path)
        self.sdl.SDL_ConvertSurfaceFormat.assert_called_once_with(original, 32, 0)
        self.sdl.SDL_BlitScaled.assert_called_once_with(converted, None, scaled, None)
        self.assertEqual([c.args[0] for c in self.sdl.SDL_FreeSurface.call_args_list],
                         [converted, original, scaled])
        self.sdl.SDL_SetSurfaceBlendMode.assert_any_call(scaled, 1)

    def test_scale_failure_releases_surfaces_and_preserves_error(self):
        self.initialize()
        original = self.make_surface(4000, 3000)
        scaled = self.make_surface(2048, 1536)
        self.img.IMG_Load.return_value = original
        self.sdl.SDL_CreateRGBSurfaceWithFormat.return_value = scaled
        self.sdl.SDL_BlitScaled.return_value = -1
        self.sdl.SDL_GetError.return_value = b"scale failed"
        self.sdl.SDL_FreeSurface.side_effect = lambda _: setattr(
            self.sdl.SDL_GetError, "return_value", b"overwritten")
        with self.assertRaisesRegex(RendererError, "SDL_BlitScaled.*scale failed"):
            self.renderer.present_image(self.path)
        self.assertEqual([c.args[0] for c in self.sdl.SDL_FreeSurface.call_args_list], [scaled, original])
        self.sdl.SDL_CreateTextureFromSurface.assert_not_called()

    def test_scale_allocation_failure_releases_original(self):
        self.initialize()
        original = self.make_surface(4000, 3000)
        self.img.IMG_Load.return_value = original
        self.sdl.SDL_CreateRGBSurfaceWithFormat.return_value = None
        self.sdl.SDL_GetError.return_value = b"allocation failed"
        with self.assertRaisesRegex(RendererError, "SDL_CreateRGBSurfaceWithFormat.*allocation failed"):
            self.renderer.present_image(self.path)
        self.sdl.SDL_FreeSurface.assert_called_once_with(original)
        self.sdl.SDL_CreateTextureFromSurface.assert_not_called()

    def test_contain_keeps_entire_source_centered(self):
        self.renderer = SDLRenderer(fullscreen=False, fit="contain")
        self.initialize()
        self.renderer.present_image(self.path)
        args = self.sdl.SDL_RenderCopy.call_args.args
        crop, dest = args[2]._obj, args[3]._obj
        self.assertEqual((crop.x, crop.y, crop.w, crop.h), (0, 0, 1600, 900))
        self.assertEqual((dest.x, dest.y, dest.w, dest.h), (0, 273, 450, 253))

    def test_rotated_contain_keeps_entire_source_centered(self):
        self.set_output_size(1600, 900)
        for rotation in (90, 270):
            with self.subTest(rotation=rotation):
                self.renderer = SDLRenderer(rotation=rotation, fit="contain")
                self.initialize()
                self.renderer.present_image(self.path)
                args = self.sdl.SDL_RenderCopyExF.call_args.args
                crop, dest = args[2]._obj, args[3]._obj
                self.assertEqual((crop.x, crop.y, crop.w, crop.h), (0, 0, 1600, 900))
                self.assertEqual((dest.x, dest.y, dest.w, dest.h), (350, 197, 900, 506))
                self.assertEqual(args[4], rotation)
                self.renderer.shutdown()

    def set_texture_size(self, width, height):
        def texture_size(_, fmt, access, w, h):
            w._obj.value, h._obj.value = width, height
            return 0
        self.sdl.SDL_QueryTexture.side_effect = texture_size

    def test_auto_fit_selects_per_image_and_logs_decision(self):
        self.renderer = SDLRenderer(fullscreen=False, fit="auto")
        self.initialize()
        with self.assertLogs("art_mirror.renderers.sdl_renderer", level="INFO") as logs:
            self.set_texture_size(640, 640)
            self.renderer.present_image(self.path)
            args = self.sdl.SDL_RenderCopy.call_args.args
            crop, dest = args[2]._obj, args[3]._obj
            self.assertEqual((crop.x, crop.y, crop.w, crop.h), (0, 0, 640, 640))
            self.assertEqual((dest.x, dest.y, dest.w, dest.h), (0, 175, 450, 450))
            self.set_texture_size(600, 800)
            self.renderer.present_image(Path("/images/next.jpg"))
            args = self.sdl.SDL_RenderCopy.call_args.args
            crop = args[2]._obj
            self.assertEqual((crop.x, crop.y, crop.w, crop.h), (75, 0, 450, 800))
            self.assertIsNone(args[3])
        self.assertEqual(len(logs.output), 2)
        self.assertIn("cover_crop=43.8% | limit=40% | selected=contain", logs.output[0])
        self.assertIn("cover_crop=25.0% | limit=40% | selected=cover", logs.output[1])

    def test_auto_fit_uses_custom_crop_limit(self):
        self.renderer = SDLRenderer(fullscreen=False, fit="auto", auto_crop_limit_percent=45)
        self.initialize()
        self.set_texture_size(640, 640)
        self.renderer.present_image(self.path)
        self.assertIsNone(self.sdl.SDL_RenderCopy.call_args.args[3])

    def test_auto_fit_recomputes_on_window_resize_without_reloading_or_relogging(self):
        self.renderer = SDLRenderer(fullscreen=False, fit="auto")
        self.initialize()
        with self.assertLogs("art_mirror.renderers.sdl_renderer", level="INFO") as logs:
            self.set_texture_size(1600, 900)
            self.renderer.present_image(self.path)
            self.assertIsNotNone(self.sdl.SDL_RenderCopy.call_args.args[3])
            self.set_output_size(1600, 900)
            self.set_event(self.sdl.SDL_WINDOWEVENT, window_event=self.sdl.SDL_WINDOWEVENT_SIZE_CHANGED)
            self.renderer.wait_event(250)
            self.assertIsNone(self.sdl.SDL_RenderCopy.call_args.args[3])
        self.assertEqual(len(logs.output), 1)
        self.img.IMG_Load.assert_called_once()

    def test_rotated_auto_fit_uses_logical_portrait_dimensions(self):
        self.set_output_size(1600, 900)
        for rotation in (90, 270):
            with self.subTest(rotation=rotation):
                self.renderer = SDLRenderer(rotation=rotation, fit="auto")
                self.initialize()
                self.set_texture_size(600, 800)
                self.renderer.present_image(self.path)
                args = self.sdl.SDL_RenderCopyExF.call_args.args
                crop = args[2]._obj
                self.assertEqual((crop.x, crop.y, crop.w, crop.h), (75, 0, 450, 800))
                self.set_texture_size(640, 640)
                self.renderer.present_image(Path("/images/next.jpg"))
                args = self.sdl.SDL_RenderCopyExF.call_args.args
                crop, dest = args[2]._obj, args[3]._obj
                self.assertEqual((crop.x, crop.y, crop.w, crop.h), (0, 0, 640, 640))
                self.assertEqual((dest.x, dest.y, dest.w, dest.h), (350, 0, 900, 900))
                self.renderer.shutdown()

    def test_invalid_auto_crop_limit_is_rejected(self):
        for limit in (-1, 101, True, "40", float("nan")):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                SDLRenderer(fit="auto", auto_crop_limit_percent=limit)

    def test_invalid_fit_is_rejected(self):
        for fit in ("stretch", None, True):
            with self.subTest(fit=fit), self.assertRaises(ValueError):
                SDLRenderer(fit=fit)

    def test_replaces_old_texture_only_after_new_presentation(self):
        self.initialize()
        self.sdl.SDL_CreateTextureFromSurface.side_effect = ["old", "new"]
        self.renderer.present_image(self.path)
        self.sdl.reset_mock()
        self.renderer.present_image(Path("/images/next.png"))
        self.sdl.SDL_DestroyTexture.assert_called_once_with("old")
        calls = [call[0] for call in self.sdl.mock_calls]
        self.assertLess(calls.index("SDL_RenderPresent"), calls.index("SDL_DestroyTexture"))

    def test_corrupt_image_preserves_current_and_reports_native_cause(self):
        self.initialize()
        self.renderer.present_image(self.path)
        self.sdl.reset_mock()
        self.img.IMG_Load.return_value = None
        self.sdl.SDL_GetError.return_value = b"Corrupt PNG"
        with self.assertRaisesRegex(InvalidImageError, "IMG_Load.*broken.png.*Corrupt PNG"):
            self.renderer.present_image(Path("/images/broken.png"))
        self.sdl.SDL_DestroyTexture.assert_not_called()
        self.sdl.SDL_RenderClear.assert_not_called()
        self.sdl.SDL_RenderPresent.assert_not_called()
        self.set_event(self.sdl.SDL_WINDOWEVENT, window_event=self.sdl.SDL_WINDOWEVENT_EXPOSED)
        self.assertEqual(self.renderer.wait_event(250), RendererEvent.NONE)
        self.assertEqual(self.sdl.SDL_RenderCopy.call_args.args[1], "texture")

    def test_unsupported_format_is_invalid(self):
        self.initialize()
        self.img.IMG_Load.return_value = None
        self.sdl.SDL_GetError.return_value = b"Unsupported image format"
        with self.assertRaisesRegex(InvalidImageError, "Unsupported image format"):
            self.renderer.present_image(self.path)

    def test_missing_file_error_is_invalid(self):
        self.initialize()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing.jpg"
            self.img.IMG_Load.return_value = None
            self.sdl.SDL_GetError.return_value = b"Couldn't open missing.jpg"
            with self.assertRaisesRegex(InvalidImageError, "Couldn't open"):
                self.renderer.present_image(path)

    def test_open_error_for_accessible_file_is_not_assumed_invalid(self):
        self.initialize()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "art.jpg"
            path.write_bytes(b"data")
            self.img.IMG_Load.return_value = None
            self.sdl.SDL_GetError.return_value = b"Couldn't open art.jpg: Too many open files"
            with self.assertRaisesRegex(RendererError, "Too many open files"):
                self.renderer.present_image(path)

    def test_ambiguous_or_resource_load_error_is_fatal(self):
        self.initialize()
        self.img.IMG_Load.return_value = None
        for message in (b"Out of memory", b"", b"Unknown decoder error"):
            with self.subTest(message=message):
                self.sdl.SDL_GetError.return_value = message
                with self.assertRaises(RendererError):
                    self.renderer.present_image(self.path)

    def test_texture_failure_captures_error_before_freeing_surface(self):
        self.initialize()
        self.sdl.SDL_CreateTextureFromSurface.return_value = None
        self.sdl.SDL_GetError.return_value = b"GPU allocation failed"
        self.sdl.SDL_FreeSurface.side_effect = lambda _: setattr(
            self.sdl.SDL_GetError, "return_value", b"overwritten")
        with self.assertRaisesRegex(RendererError, "SDL_CreateTextureFromSurface.*art.jpg.*GPU allocation failed"):
            self.renderer.present_image(self.path)
        self.sdl.SDL_FreeSurface.assert_called_once_with(self.surface)
        self.sdl.SDL_RenderPresent.assert_not_called()

    def test_render_failure_destroys_new_texture_and_retains_old_until_shutdown(self):
        self.initialize()
        self.sdl.SDL_CreateTextureFromSurface.side_effect = ["old", "new"]
        self.renderer.present_image(self.path)
        self.sdl.SDL_RenderCopy.return_value = -1
        self.sdl.SDL_GetError.return_value = b"copy failed"
        with self.assertRaisesRegex(RendererError, "SDL_RenderCopy.*next.png.*copy failed"):
            self.renderer.present_image(Path("/images/next.png"))
        self.sdl.SDL_DestroyTexture.assert_called_once_with("new")
        self.renderer.shutdown()
        self.assertEqual([call.args[0] for call in self.sdl.SDL_DestroyTexture.call_args_list],
                         ["new", "old"])

    def test_present_black_frees_texture_and_redraws_black_when_exposed(self):
        self.initialize()
        self.renderer.present_image(self.path)
        self.sdl.reset_mock()
        self.renderer.present_black()
        self.sdl.SDL_SetRenderDrawColor.assert_called_once_with("renderer", 0, 0, 0, 255)
        self.sdl.SDL_RenderClear.assert_called_once_with("renderer")
        self.sdl.SDL_RenderCopy.assert_not_called()
        self.sdl.SDL_DestroyTexture.assert_called_once_with("texture")
        self.set_event(self.sdl.SDL_WINDOWEVENT, window_event=self.sdl.SDL_WINDOWEVENT_EXPOSED)
        self.renderer.wait_event(250)
        self.assertEqual(self.sdl.SDL_RenderPresent.call_count, 2)
        self.sdl.SDL_RenderCopy.assert_not_called()

    def test_timeout_does_not_redraw_or_reload(self):
        self.initialize()
        self.renderer.present_image(self.path)
        self.sdl.reset_mock()
        self.img.IMG_Load.reset_mock()
        self.assertEqual(self.renderer.wait_event(250), RendererEvent.NONE)
        self.sdl.SDL_WaitEventTimeout.assert_called_once()
        self.sdl.SDL_ClearError.assert_called_once()
        self.sdl.SDL_RenderPresent.assert_not_called()
        self.img.IMG_Load.assert_not_called()

    def test_wait_error_is_reported(self):
        self.initialize()
        self.sdl.SDL_GetError.return_value = b"event backend lost"
        with self.assertRaisesRegex(RendererError, "SDL_WaitEventTimeout.*event backend lost"):
            self.renderer.wait_event(0)

    def test_escape_close_and_quit_return_quit(self):
        self.initialize()
        for kind, key, window_event in [
            (self.sdl.SDL_KEYDOWN, self.sdl.SDLK_ESCAPE, 0),
            (self.sdl.SDL_WINDOWEVENT, 0, self.sdl.SDL_WINDOWEVENT_CLOSE),
            (self.sdl.SDL_QUIT, 0, 0),
        ]:
            with self.subTest(kind=kind):
                self.set_event(kind, key=key, window_event=window_event)
                self.assertEqual(self.renderer.wait_event(250), RendererEvent.QUIT)

    def test_resize_redraws_existing_texture_with_new_cover(self):
        self.initialize()
        self.renderer.present_image(self.path)

        def landscape(_, width, height):
            width._obj.value, height._obj.value = 1600, 900
            return 0
        self.sdl.SDL_GetRendererOutputSize.side_effect = landscape
        self.set_event(self.sdl.SDL_WINDOWEVENT, window_event=self.sdl.SDL_WINDOWEVENT_SIZE_CHANGED)
        self.assertEqual(self.renderer.wait_event(250), RendererEvent.NONE)
        crop = self.sdl.SDL_RenderCopy.call_args.args[2]._obj
        self.assertEqual((crop.x, crop.y, crop.w, crop.h), (0, 0, 1600, 900))
        self.img.IMG_Load.assert_called_once()

    def test_device_reset_is_fatal(self):
        self.initialize()
        self.set_event(self.sdl.SDL_RENDER_DEVICE_RESET)
        with self.assertRaisesRegex(RendererError, "SDL_RENDER_DEVICE_RESET"):
            self.renderer.wait_event(250)

    def test_shutdown_is_idempotent(self):
        self.initialize()
        self.renderer.present_image(self.path)
        self.renderer.shutdown()
        self.renderer.shutdown()
        self.sdl.SDL_DestroyTexture.assert_called_once_with("texture")
        self.sdl.SDL_DestroyRenderer.assert_called_once_with("renderer")
        self.sdl.SDL_DestroyWindow.assert_called_once_with("window")
        self.img.IMG_Quit.assert_called_once()
        self.sdl.SDL_QuitSubSystem.assert_called_once_with(32)
        calls = [call[0] for call in self.sdl.mock_calls]
        self.assertLess(calls.index("SDL_DestroyTexture"), calls.index("SDL_DestroyRenderer"))
        self.assertLess(calls.index("SDL_DestroyRenderer"), calls.index("SDL_DestroyWindow"))

    def test_video_init_failure_never_attempts_to_create_window(self):
        self.sdl.SDL_InitSubSystem.return_value = -1
        self.sdl.SDL_GetError.return_value = b"no video backend"
        with self.assertRaisesRegex(RendererError, "SDL_InitSubSystem.*no video backend"):
            self.initialize()
        self.renderer.shutdown()
        self.img.IMG_Init.assert_not_called()
        self.sdl.SDL_CreateWindow.assert_not_called()

    def test_calls_before_initialize_are_diagnosed(self):
        for function, args in [
            (self.renderer.present_image, (self.path,)),
            (self.renderer.present_black, ()),
            (self.renderer.wait_event, (0,)),
        ]:
            with self.subTest(function=function.__name__):
                with self.assertRaisesRegex(RendererError, "not initialized"):
                    function(*args)

    def test_shutdown_before_initialize_is_safe(self):
        self.renderer.shutdown()
        self.sdl.SDL_QuitSubSystem.assert_not_called()


if __name__ == "__main__":
    unittest.main()
