"""SDL3 adapter contract tests with native calls replaced by mocks."""

import ctypes as C
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from art_mirror.capture import VideoFrame, PixelFormat
from art_mirror.config import MatConfig
from art_mirror.renderer import InvalidImageError, RendererError, RendererEvent
from art_mirror.renderers import sdl3_native as n
from art_mirror.renderers.sdl3_renderer import SDL3Renderer


class SDL3RendererTests(unittest.TestCase):
    def setUp(self):
        self.sdl, self.img = Mock(), Mock()
        self.sdl.SDL_GetVersion.return_value = 3002010
        self.img.IMG_Version.return_value = 3002004
        self.sdl.SDL_GetError.return_value = b""
        self.sdl.SDL_GetCurrentVideoDriver.return_value = b"dummy"
        self.sdl.SDL_GetRendererName.return_value = b"software"
        self.sdl.SDL_CreateWindow.return_value = 100
        self.sdl.SDL_CreateRenderer.return_value = 200
        self.sdl.SDL_GetRendererProperties.return_value = 3
        self.sdl.SDL_GetNumberProperty.return_value = 2048
        self.sdl.SDL_GetSurfacePalette.return_value = None
        self.sdl.SDL_SurfaceHasColorKey.return_value = False
        self.sdl.SDL_CursorVisible.return_value = True
        self.sdl.SDL_WaitEventTimeout.return_value = False
        self.sdl.SDL_CreateTextureFromSurface.return_value = 300
        self.surface = n.Surface(0, n.SDL_PIXELFORMAT_RGBA32, 1600, 900, 6400, None)
        self.pointer = C.addressof(self.surface)
        self.img.IMG_Load.return_value = self.pointer
        self.set_output(450, 800)
        self.set_texture_size(1600, 900)
        self.patch = patch.object(n, "load_libraries", return_value=(self.sdl, self.img))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.adapter = SDL3Renderer(fullscreen=False)
        self.addCleanup(lambda: self.adapter.shutdown())
        self.path = Path("/images/a.jpg")

    def set_output(self, width, height):
        def output(_, w, h):
            w._obj.value, h._obj.value = width, height
            return True
        self.sdl.SDL_GetRenderOutputSize.side_effect = output

    def set_texture_size(self, width, height):
        def size(_, w, h):
            w._obj.value, h._obj.value = width, height
            return True
        self.sdl.SDL_GetTextureSize.side_effect = size

    def emit(self, kind, *, scancode=0):
        def wait(event, timeout):
            event._obj.type = kind
            event._obj.key.scancode = scancode
            return True
        self.sdl.SDL_WaitEventTimeout.side_effect = wait

    def test_initialize_only_video(self):
        self.adapter.initialize()
        self.sdl.SDL_InitSubSystem.assert_called_once_with(n.SDL_INIT_VIDEO)
        self.sdl.SDL_CreateWindow.assert_called_once_with(b"Art Mirror", 450, 800, n.SDL_WINDOW_RESIZABLE)
        self.sdl.SDL_CreateRenderer.assert_called_once_with(100, None)
        self.sdl.SDL_GetNumberProperty.assert_called_once_with(3, n.MAX_TEXTURE_SIZE_PROPERTY, 0)
        self.sdl.SDL_HideCursor.assert_not_called()

    def configure_wayland(self, width, height):
        self.sdl.SDL_GetCurrentVideoDriver.return_value = b"wayland"
        self.sdl.SDL_GetPrimaryDisplay.return_value = 1

        def bounds(display_id, result):
            result._obj.w, result._obj.h = width, height
            return True

        self.sdl.SDL_GetDisplayBounds.side_effect = bounds

    def test_wayland_fullscreen_requests_desktop_dimensions_before_renderer(self):
        self.configure_wayland(900, 1600)
        self.set_output(900, 1600)
        self.adapter = SDL3Renderer(fullscreen=True)
        self.adapter.initialize()
        self.sdl.SDL_CreateWindow.assert_called_once_with(
            b"Art Mirror", 900, 1600, n.SDL_WINDOW_FULLSCREEN)
        self.sdl.SDL_SyncWindow.assert_called_once_with(100)
        names = [call[0] for call in self.sdl.mock_calls]
        self.assertLess(names.index("SDL_GetDisplayBounds"), names.index("SDL_CreateWindow"))
        self.assertLess(names.index("SDL_SyncWindow"), names.index("SDL_CreateRenderer"))
        self.sdl.SDL_SetWindowFullscreenMode.assert_not_called()

    def test_wayland_fullscreen_uses_window_coordinates_not_renderer_pixels(self):
        self.configure_wayland(600, 1067)
        self.set_output(900, 1600)
        self.adapter = SDL3Renderer(fullscreen=True)
        self.adapter.initialize()
        self.sdl.SDL_CreateWindow.assert_called_once_with(
            b"Art Mirror", 600, 1067, n.SDL_WINDOW_FULLSCREEN)
        self.adapter.present_image(self.path)
        dest = self.sdl.SDL_RenderTexture.call_args.args[3]._obj
        self.assertEqual((dest.w, dest.h), (900, 1600))

    def test_wayland_windowed_ignores_display_bounds(self):
        self.configure_wayland(900, 1600)
        self.adapter.initialize()
        self.sdl.SDL_GetDisplayBounds.assert_not_called()
        self.sdl.SDL_CreateWindow.assert_called_once_with(
            b"Art Mirror", 450, 800, n.SDL_WINDOW_RESIZABLE)

    def test_wayland_invalid_bounds_fail_before_window_creation(self):
        self.configure_wayland(0, 1600)
        self.adapter = SDL3Renderer(fullscreen=True)
        with self.assertRaisesRegex(RendererError, "Invalid Wayland display bounds"):
            self.adapter.initialize()
        self.sdl.SDL_CreateWindow.assert_not_called()

    def test_wayland_failed_display_query_fails_before_window(self):
        self.configure_wayland(900, 1600)
        self.sdl.SDL_GetDisplayBounds.side_effect = None
        self.sdl.SDL_GetDisplayBounds.return_value = False
        self.adapter = SDL3Renderer(fullscreen=True)
        with self.assertRaisesRegex(RendererError, "SDL_GetDisplayBounds"):
            self.adapter.initialize()
        self.sdl.SDL_CreateWindow.assert_not_called()

    def test_cover_uses_center_crop(self):
        self.adapter.initialize()
        self.adapter.present_image(self.path)
        args = self.sdl.SDL_RenderTexture.call_args.args
        r, d = args[2]._obj, args[3]._obj
        self.assertEqual((r.x, r.y, r.w, r.h), (547, 0, 506, 900))
        self.assertEqual((d.x, d.y, d.w, d.h), (0, 0, 450, 800))
        self.sdl.SDL_DestroySurface.assert_called_once_with(self.pointer)
        self.sdl.SDL_SetTextureScaleMode.assert_called_once_with(300, n.SDL_SCALEMODE_LINEAR)

    def test_enabled_mat_preserves_complete_source_for_every_fit_and_rotation(self):
        for fit in ("cover", "contain", "auto"):
            for rotation in (0, 90, 270):
                with self.subTest(fit=fit, rotation=rotation):
                    self.set_output(*((800, 450) if rotation else (450, 800)))
                    self.adapter = SDL3Renderer(fullscreen=bool(rotation), rotation=rotation,
                                                fit=fit, mat=MatConfig(enabled=True))
                    self.adapter.initialize()
                    self.adapter.present_image(self.path)
                    render = (self.sdl.SDL_RenderTextureRotated if rotation
                              else self.sdl.SDL_RenderTexture)
                    args = render.call_args.args
                    self.assertIsNone(args[2])  # Full texture, never a source crop.
                    d = args[3]._obj
                    self.assertEqual((d.w, d.h), (360, 202))
                    expected_center = (400, 225) if rotation else (225, 400)
                    self.assertEqual((d.x + d.w / 2, d.y + d.h / 2), expected_center)
                    self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 234, 228, 216, 255)
                    self.adapter.shutdown()

    def test_mat_forces_contain_only_for_artwork_not_cover_mirror(self):
        self.adapter = SDL3Renderer(fullscreen=False, fit="cover",
                                    mat=MatConfig(enabled=True))
        self.adapter.initialize()
        self.adapter.present_image(self.path)
        self.assertIsNone(self.sdl.SDL_RenderTexture.call_args.args[2])
        self.sdl.SDL_CreateTexture.return_value = 600
        frame = self.video_frame(4, 4)
        self.set_texture_size(frame.width, frame.height)
        self.adapter.present_frame(frame)
        args = self.sdl.SDL_RenderTextureRotated.call_args.args
        self.assertIsNotNone(args[2])
        d = args[3]._obj
        self.assertEqual((d.x, d.y, d.w, d.h), (0, 0, 450, 800))
        self.assertEqual(args[-1], n.SDL_FLIP_HORIZONTAL)
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 0, 0, 0, 255)
        self.set_texture_size(1600, 900)
        self.adapter.present_image(self.path)
        self.assertIsNone(self.sdl.SDL_RenderTexture.call_args.args[2])

    def set_sample_color(self, color):
        def read(surface, x, y, *channels):
            self.assertTrue(0 <= x < self.surface.w and 0 <= y < self.surface.h)
            for channel, value in zip(channels, color):
                channel._obj.value = value
            return True
        self.sdl.SDL_ReadSurfacePixel.side_effect = read

    def test_solid_mat_does_not_sample(self):
        self.adapter = SDL3Renderer(fullscreen=False, mat=MatConfig(enabled=True))
        self.adapter.initialize()
        self.adapter.present_image(self.path)
        self.sdl.SDL_ReadSurfacePixel.assert_not_called()

    def test_adaptive_mat_samples_once_and_restores_after_mirror(self):
        self.adapter = SDL3Renderer(fullscreen=False, mat=MatConfig(True, "#000000", 3, "adaptive"))
        self.adapter.initialize()
        self.set_sample_color((80, 120, 200, 255))
        self.adapter.present_image(self.path)
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 60, 90, 150, 255)
        count = self.sdl.SDL_ReadSurfacePixel.call_count
        self.assertEqual(count, 60)
        self.emit(0x207)
        self.adapter.wait_event(0)
        self.assertEqual(self.sdl.SDL_ReadSurfacePixel.call_count, count)
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 60, 90, 150, 255)
        self.sdl.SDL_CreateTexture.return_value = 600
        self.set_texture_size(4, 4)
        self.adapter.present_frame(self.video_frame(4, 4))
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 0, 0, 0, 255)
        self.assertEqual(self.sdl.SDL_ReadSurfacePixel.call_count, count)
        self.set_texture_size(1600, 900)
        self.adapter.present_image(self.path)
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 60, 90, 150, 255)
        self.set_sample_color((200, 40, 80, 255))
        self.adapter.present_image(Path("/images/b.png"))
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 150, 30, 60, 255)
        self.adapter.present_black()
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 0, 0, 0, 255)

    def test_adaptive_mat_fallback_for_transparency_read_failure_and_color_key(self):
        self.adapter = SDL3Renderer(fullscreen=False, mat=MatConfig(True, "#123456", 3, "adaptive"))
        self.adapter.initialize()
        self.set_sample_color((200, 40, 80, 0))
        self.adapter.present_image(self.path)
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 18, 52, 86, 255)
        self.sdl.SDL_ReadSurfacePixel.side_effect = None
        self.sdl.SDL_ReadSurfacePixel.return_value = False
        with self.assertLogs("art_mirror.renderers.sdl3_renderer", level="WARNING"):
            self.adapter.present_image(self.path)
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 18, 52, 86, 255)
        self.sdl.SDL_SurfaceHasColorKey.return_value = True
        self.sdl.SDL_ReadSurfacePixel.reset_mock()
        self.adapter.present_image(self.path)
        self.sdl.SDL_ReadSurfacePixel.assert_not_called()
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 18, 52, 86, 255)

    def test_adaptive_mat_keeps_previous_color_after_failed_present(self):
        self.adapter = SDL3Renderer(fullscreen=False, mat=MatConfig(True, "#000000", 3, "adaptive"))
        self.adapter.initialize()
        self.set_sample_color((80, 120, 200, 255))
        self.adapter.present_image(self.path)
        self.set_sample_color((200, 40, 80, 255))
        self.sdl.SDL_CreateTextureFromSurface.return_value = 301
        self.sdl.SDL_RenderPresent.return_value = False
        with self.assertRaises(RendererError):
            self.adapter.present_image(Path("/images/b.png"))
        self.sdl.SDL_RenderPresent.return_value = True
        self.emit(0x207)
        self.adapter.wait_event(0)
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 60, 90, 150, 255)
        self.assertEqual(self.adapter._texture, 300)

    def test_adaptive_edges_uploads_once_resizes_and_releases_before_mirror(self):
        self.adapter = SDL3Renderer(fullscreen=False, mat=MatConfig(True, "#000000", 3, "adaptive_edges"))
        self.adapter.initialize()
        self.set_sample_color((80, 120, 200, 255))
        self.sdl.SDL_CreateTexture.return_value = 500
        self.adapter.present_image(self.path)
        self.assertEqual(self.sdl.SDL_ReadSurfacePixel.call_count, 60)
        self.sdl.SDL_CreateTexture.assert_called_once_with(200, n.SDL_PIXELFORMAT_RGBA32,
                                                         n.SDL_TEXTUREACCESS_STREAMING, 64, 64)
        self.assertEqual([call.args[1] for call in self.sdl.SDL_RenderTexture.call_args_list], [500, 300])
        self.assertEqual(self.sdl.SDL_UpdateTexture.call_count, 1)
        self.emit(0x207)
        self.adapter.wait_event(0)
        self.assertEqual(self.sdl.SDL_UpdateTexture.call_count, 1)
        self.set_output(600, 800)
        self.adapter.wait_event(0)
        self.assertEqual(self.sdl.SDL_UpdateTexture.call_count, 2)
        self.assertEqual(self.sdl.SDL_ReadSurfacePixel.call_count, 60)
        self.sdl.SDL_CreateTexture.return_value = 600
        self.set_texture_size(4, 4)
        self.adapter.present_frame(self.video_frame(4, 4))
        self.assertIsNone(self.adapter._edge_texture)
        self.assertIsNone(self.adapter._edge_samples)
        self.sdl.SDL_DestroyTexture.assert_any_call(500)
        self.assertEqual(self.sdl.SDL_ReadSurfacePixel.call_count, 60)
        self.set_texture_size(1600, 900)
        self.sdl.SDL_CreateTexture.return_value = 501
        self.adapter.present_image(self.path)
        self.assertEqual(self.adapter._edge_texture, 501)
        self.adapter.present_black()
        self.assertIsNone(self.adapter._edge_texture)
        self.sdl.SDL_DestroyTexture.assert_any_call(501)

    def test_adaptive_edges_transparent_fallback_releases_old_background(self):
        self.adapter = SDL3Renderer(fullscreen=False, mat=MatConfig(True, "#123456", 3, "adaptive_edges"))
        self.adapter.initialize()
        self.sdl.SDL_CreateTexture.return_value = 500
        self.set_sample_color((80, 120, 200, 255))
        self.adapter.present_image(self.path)
        self.set_sample_color((255, 0, 0, 0))
        self.sdl.SDL_CreateTextureFromSurface.return_value = 301
        self.adapter.present_image(Path("/images/transparent.png"))
        self.assertIsNone(self.adapter._edge_texture)
        self.sdl.SDL_DestroyTexture.assert_any_call(500)
        self.sdl.SDL_SetRenderDrawColor.assert_called_with(200, 18, 52, 86, 255)

    def test_adaptive_edges_failed_first_present_releases_both_textures(self):
        self.adapter = SDL3Renderer(fullscreen=False, mat=MatConfig(True, "#000000", 3, "adaptive_edges"))
        self.adapter.initialize()
        self.sdl.SDL_CreateTexture.return_value = 500
        self.set_sample_color((80, 120, 200, 255))
        self.sdl.SDL_UpdateTexture.return_value = False
        with self.assertRaisesRegex(RendererError, "SDL_UpdateTexture"):
            self.adapter.present_image(self.path)
        self.assertIsNone(self.adapter._edge_texture)
        self.assertIsNone(self.adapter._texture)
        self.sdl.SDL_DestroyTexture.assert_any_call(300)
        self.sdl.SDL_DestroyTexture.assert_any_call(500)

    def test_adaptive_edges_failed_present_recovers_previous_layout_on_redraw(self):
        self.adapter = SDL3Renderer(fullscreen=False, mat=MatConfig(True, "#000000", 3, "adaptive_edges"))
        self.adapter.initialize()
        self.sdl.SDL_CreateTexture.return_value = 500
        self.set_sample_color((80, 120, 200, 255))
        self.adapter.present_image(self.path)
        previous = self.adapter._edge_samples
        self.sdl.SDL_CreateTextureFromSurface.return_value = 301
        self.set_sample_color((200, 40, 80, 255))
        self.sdl.SDL_RenderPresent.return_value = False
        with self.assertRaises(RendererError):
            self.adapter.present_image(Path("/images/b.png"))
        self.assertEqual(self.adapter._edge_samples, previous)
        self.assertEqual(self.adapter._texture, 300)
        self.sdl.SDL_RenderPresent.return_value = True
        self.emit(0x207)
        self.adapter.wait_event(0)
        self.assertEqual(self.adapter._edge_key[0], previous)
        self.assertEqual(self.sdl.SDL_UpdateTexture.call_count, 3)

    def test_contain_and_auto_recompute_without_reload(self):
        self.adapter = SDL3Renderer(fullscreen=False, fit="auto", auto_crop_limit_percent=40)
        self.adapter.initialize()
        self.adapter.present_image(self.path)
        args = self.sdl.SDL_RenderTexture.call_args.args
        self.assertIsNone(args[2])
        d = args[3]._obj
        self.assertEqual((d.x, d.y, d.w, d.h), (0, 273.5, 450, 253))
        self.set_output(800, 450)
        self.emit(0x207)
        self.assertEqual(self.adapter.wait_event(25), RendererEvent.NONE)
        self.assertIsNotNone(self.sdl.SDL_RenderTexture.call_args.args[2])
        self.img.IMG_Load.assert_called_once()

    def test_fullscreen_rotates_and_restores_cursor(self):
        for degrees in (90, 270):
            with self.subTest(degrees=degrees):
                self.adapter = SDL3Renderer(fullscreen=True, rotation=degrees, fit="contain")
                self.set_output(1601, 900)
                self.adapter.initialize()
                self.adapter.present_image(self.path)
                args = self.sdl.SDL_RenderTextureRotated.call_args.args
                self.assertEqual(args[4:], (degrees, None, n.SDL_FLIP_NONE))
                d = args[3]._obj
                self.assertEqual((d.x, d.y, d.w, d.h), (350.5, 197, 900, 506))
                self.adapter.shutdown()
        self.assertEqual(self.sdl.SDL_ShowCursor.call_count, 2)

    def test_portrait_validation(self):
        for dims, rotation in (((1600, 900), 0), ((900, 1600), 90), ((800, 800), 0)):
            with self.subTest(dims=dims, rotation=rotation):
                self.set_output(*dims)
                self.adapter = SDL3Renderer(fullscreen=True, rotation=rotation)
                with self.assertRaises(RendererError):
                    self.adapter.initialize()
                self.adapter.shutdown()

    def test_invalid_image_preserves_texture_and_unknown_failure_is_fatal(self):
        self.adapter.initialize()
        self.adapter.present_image(self.path)
        self.img.IMG_Load.return_value = None
        self.sdl.SDL_GetError.return_value = b"Unsupported image format"
        with self.assertRaises(InvalidImageError):
            self.adapter.present_image(Path("/images/invalid.jpg"))
        self.assertEqual(self.adapter._texture, 300)
        self.sdl.SDL_DestroyTexture.assert_not_called()
        self.sdl.SDL_RenderPresent.assert_called_once()
        self.sdl.SDL_GetError.return_value = b"Out of memory"
        with self.assertRaises(RendererError):
            self.adapter.present_image(self.path)

    def test_missing_image_is_recoverable(self):
        self.adapter.initialize()
        self.img.IMG_Load.return_value = None
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing.png"
            self.sdl.SDL_GetError.return_value = b"Couldn't open file"
            with self.assertRaises(InvalidImageError):
                self.adapter.present_image(path)

    def test_present_failure_destroys_new_texture_not_old(self):
        self.adapter.initialize()
        self.adapter.present_image(self.path)
        self.sdl.SDL_CreateTextureFromSurface.return_value = 301
        self.sdl.SDL_RenderPresent.return_value = False
        with self.assertRaisesRegex(RendererError, "SDL_RenderPresent"):
            self.adapter.present_image(Path("/images/next.png"))
        self.sdl.SDL_DestroyTexture.assert_called_once_with(301)
        self.assertEqual(self.adapter._texture, 300)

    def test_success_replaces_old_texture_and_black_releases_new(self):
        self.adapter.initialize()
        self.adapter.present_image(self.path)
        self.sdl.SDL_CreateTextureFromSurface.return_value = 301
        self.adapter.present_image(self.path)
        self.sdl.SDL_DestroyTexture.assert_called_once_with(300)
        self.adapter.present_black()
        self.sdl.SDL_DestroyTexture.assert_called_with(301)
        self.assertIsNone(self.adapter._texture)

    def test_downscale_and_release_both_surfaces(self):
        self.sdl.SDL_GetNumberProperty.return_value = 1024
        self.sdl.SDL_ScaleSurface.return_value = 444
        self.adapter.initialize()
        self.adapter.present_image(self.path)
        self.sdl.SDL_ScaleSurface.assert_called_once_with(self.pointer, 1024, 576, n.SDL_SCALEMODE_LINEAR)
        self.sdl.SDL_CreateTextureFromSurface.assert_called_once_with(200, 444)
        self.assertEqual([call.args for call in self.sdl.SDL_DestroySurface.call_args_list],
                         [(self.pointer,), (444,)])

    def test_indexed_surface_conversion_cleanup_on_scale_failure(self):
        self.sdl.SDL_GetNumberProperty.return_value = 1024
        self.sdl.SDL_GetSurfacePalette.return_value = 333
        self.sdl.SDL_ConvertSurface.return_value = 444
        self.sdl.SDL_ScaleSurface.return_value = None
        self.adapter.initialize()
        with self.assertRaisesRegex(RendererError, "SDL_ScaleSurface"):
            self.adapter.present_image(self.path)
        self.sdl.SDL_ConvertSurface.assert_called_once_with(self.pointer, n.SDL_PIXELFORMAT_RGBA32)
        self.assertEqual([call.args for call in self.sdl.SDL_DestroySurface.call_args_list],
                         [(444,), (self.pointer,)])
        self.sdl.SDL_CreateTextureFromSurface.assert_not_called()

    def test_texture_allocation_failure_releases_surface(self):
        self.adapter.initialize()
        self.sdl.SDL_CreateTextureFromSurface.return_value = None
        with self.assertRaises(RendererError):
            self.adapter.present_image(self.path)
        self.sdl.SDL_DestroySurface.assert_called_once_with(self.pointer)

    def test_events_and_timeout(self):
        self.adapter.initialize()
        self.assertEqual(self.adapter.wait_event(25), RendererEvent.NONE)
        for event, key in ((n.SDL_EVENT_QUIT, 0), (n.SDL_EVENT_WINDOW_CLOSE_REQUESTED, 0),
                           (n.SDL_EVENT_KEY_DOWN, n.SDL_SCANCODE_ESCAPE)):
            self.emit(event, scancode=key)
            self.assertEqual(self.adapter.wait_event(25), RendererEvent.QUIT)
        self.emit(n.SDL_EVENT_KEY_DOWN, scancode=40)
        self.assertEqual(self.adapter.wait_event(25), RendererEvent.NONE)
        for event in (n.SDL_EVENT_RENDER_DEVICE_RESET, n.SDL_EVENT_RENDER_DEVICE_LOST):
            self.emit(event)
            with self.assertRaises(RendererError):
                self.adapter.wait_event(25)

    def test_wait_error_not_timeout(self):
        self.adapter.initialize()
        self.sdl.SDL_GetError.return_value = b"event failure"
        with self.assertRaisesRegex(RendererError, "event failure"):
            self.adapter.wait_event(25)

    def test_partial_init_and_idempotent_shutdown(self):
        self.sdl.SDL_CreateRenderer.return_value = None
        with self.assertRaises(RendererError):
            self.adapter.initialize()
        self.adapter.shutdown()
        self.adapter.shutdown()
        self.sdl.SDL_DestroyWindow.assert_called_once_with(100)
        self.sdl.SDL_QuitSubSystem.assert_called_once_with(n.SDL_INIT_VIDEO)

    def test_failed_video_init_does_not_quit_unowned_subsystem(self):
        self.sdl.SDL_InitSubSystem.return_value = False
        with self.assertRaises(RendererError):
            self.adapter.initialize()
        self.adapter.shutdown()
        self.sdl.SDL_QuitSubSystem.assert_not_called()

    def configure_kms(self, closest=(1600, 900)):
        self.sdl.SDL_GetCurrentVideoDriver.return_value = b"kmsdrm"
        self.sdl.SDL_GetPrimaryDisplay.return_value = 1
        mode = n.DisplayMode(1, 0, 1600, 900, 1.0, 59.97, 0, 0, None)
        self.sdl.SDL_GetCurrentDisplayMode.return_value = C.pointer(mode)
        def closest_mode(display, width, height, refresh, high_density, result):
            result._obj.w, result._obj.h = closest
            result._obj.refresh_rate = refresh
            return True
        self.sdl.SDL_GetClosestFullscreenDisplayMode.side_effect = closest_mode
        self.set_output(1600, 900)
        self.adapter = SDL3Renderer(fullscreen=True, rotation=90)

    def test_kms_preserves_current_mode(self):
        self.configure_kms()
        self.adapter.initialize()
        self.sdl.SDL_CreateWindow.assert_called_once_with(b"Art Mirror", 1600, 900, 0)
        self.sdl.SDL_SetWindowFullscreenMode.assert_called_once()
        self.sdl.SDL_SetWindowFullscreen.assert_called_once_with(100, True)
        self.adapter.present_image(self.path)
        self.set_output(1280, 960)
        with self.assertRaisesRegex(RendererError, "KMSDRM output changed"):
            self.adapter.present_image(self.path)

    def test_kms_rejects_different_mode_before_window_creation(self):
        self.configure_kms(closest=(1280, 960))
        with self.assertRaisesRegex(RendererError, "original resolution"):
            self.adapter.initialize()
        self.sdl.SDL_CreateWindow.assert_not_called()

    def test_kms_fullscreen_setup_failure_releases_window(self):
        self.configure_kms()
        self.sdl.SDL_SetWindowFullscreenMode.return_value = False
        with self.assertRaises(RendererError):
            self.adapter.initialize()
        self.adapter.shutdown()
        self.sdl.SDL_DestroyWindow.assert_called_once_with(100)

    def video_frame(self, width=4, height=4):
        pitch = width * 4 + 4
        return VideoFrame(width, height, PixelFormat.RGBA32, pitch,
                          bytes(range(pitch * height)), 0)

    def test_streaming_texture_reused_and_pitch_honored(self):
        self.adapter.initialize()
        frame = self.video_frame()
        self.set_texture_size(frame.width, frame.height)
        self.sdl.SDL_CreateTexture.return_value = 600
        def upload(texture, rect, pointer, pitch):
            self.assertEqual(pitch, frame.pitch)
            self.assertEqual(C.string_at(pointer, len(frame.pixels)), frame.pixels)
            return True
        self.sdl.SDL_UpdateTexture.side_effect = upload
        self.adapter.present_frame(frame)
        self.adapter.present_frame(frame)
        self.sdl.SDL_CreateTexture.assert_called_once_with(
            200, n.SDL_PIXELFORMAT_RGBA32, n.SDL_TEXTUREACCESS_STREAMING, 4, 4)
        self.assertEqual(self.sdl.SDL_UpdateTexture.call_count, 2)
        self.assertEqual(self.sdl.SDL_RenderTextureRotated.call_args.args[-1], n.SDL_FLIP_HORIZONTAL)
        self.adapter.shutdown()
        self.sdl.SDL_DestroyTexture.assert_called_once_with(600)

    def test_video_recreates_texture_when_size_changes(self):
        self.adapter.initialize()
        self.sdl.SDL_CreateTexture.side_effect = [600, 601]
        self.set_texture_size(4, 4)
        self.adapter.present_frame(self.video_frame())
        self.set_texture_size(8, 4)
        self.adapter.present_frame(self.video_frame(8, 4))
        self.sdl.SDL_DestroyTexture.assert_called_once_with(600)

    def test_video_texture_failure_destroys_new_texture(self):
        self.adapter.initialize()
        self.sdl.SDL_CreateTexture.return_value = 600
        self.sdl.SDL_UpdateTexture.return_value = False
        with self.assertRaisesRegex(RendererError, "SDL_UpdateTexture"):
            self.adapter.present_frame(self.video_frame())
        self.sdl.SDL_DestroyTexture.assert_called_once_with(600)
        self.assertIsNone(self.adapter._texture)

    def test_video_texture_limit(self):
        self.adapter.initialize()
        self.adapter._max_texture_size = 2
        with self.assertRaisesRegex(RendererError, "texture limit"):
            self.adapter.present_frame(self.video_frame())
        self.sdl.SDL_CreateTexture.assert_not_called()

    def test_gallery_after_video_does_not_flip(self):
        self.adapter.initialize()
        self.sdl.SDL_CreateTexture.return_value = 600
        self.set_texture_size(4, 4)
        self.adapter.present_frame(self.video_frame())
        self.adapter.present_image(self.path)
        self.assertIsNone(self.adapter._video_size)
        self.sdl.SDL_RenderTexture.assert_called_once()

    def test_poll_dispatches_camera_event_and_quit(self):
        self.adapter.initialize()
        handler = Mock()
        events = iter([(0x1401, 55), (n.SDL_EVENT_QUIT, 0)])
        def poll(pointer):
            try:
                kind, which = next(events)
            except StopIteration:
                return False
            pointer._obj.camera.type = kind
            pointer._obj.camera.which = which
            return True
        self.sdl.SDL_PollEvent.side_effect = poll
        self.assertEqual(self.adapter.poll_events(handler), RendererEvent.QUIT)
        handler.assert_called_once_with(0x1401, 55)
        self.sdl.SDL_WaitEventTimeout.assert_not_called()

    def test_poll_routes_simulation_keys_only_when_enabled(self):
        self.adapter.initialize()
        handler, simulation = Mock(), Mock()

        def events():
            keys = iter((n.SDL_SCANCODE_M, n.SDL_SCANCODE_G, n.SDL_SCANCODE_ESCAPE))
            def poll(pointer):
                try:
                    key = next(keys)
                except StopIteration:
                    return False
                pointer._obj.key.type = n.SDL_EVENT_KEY_DOWN
                pointer._obj.key.scancode = key
                return True
            return poll

        self.sdl.SDL_PollEvent.side_effect = events()
        self.assertEqual(self.adapter.poll_events(handler, simulation_handler=simulation),
                         RendererEvent.QUIT)
        self.assertEqual([call.args for call in simulation.call_args_list], [(True,), (False,)])
        handler.assert_not_called()
        self.sdl.SDL_PollEvent.side_effect = events()
        self.assertEqual(self.adapter.poll_events(handler), RendererEvent.QUIT)

    def test_redraw_video_retains_flip(self):
        self.adapter.initialize()
        self.set_texture_size(4, 4)
        self.sdl.SDL_CreateTexture.return_value = 600
        self.adapter.present_frame(self.video_frame())
        self.emit(0x204)
        self.adapter.wait_event(0)
        self.assertEqual(self.sdl.SDL_RenderTextureRotated.call_count, 2)
        self.assertEqual(self.sdl.SDL_RenderTextureRotated.call_args.args[-1], n.SDL_FLIP_HORIZONTAL)

    def test_invalid_constructor_arguments(self):
        for kwargs in ({"rotation": True}, {"rotation": 180}, {"fullscreen": False, "rotation": 90},
                       {"fit": "stretch"}, {"auto_crop_limit_percent": -1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                SDL3Renderer(**kwargs)


if __name__ == "__main__":
    unittest.main()
