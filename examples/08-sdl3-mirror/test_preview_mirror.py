"""Hardware-independent lifecycle and fitting checks for the mirror experiment."""
import contextlib
import ctypes as C
import io
from types import SimpleNamespace
from unittest import TestCase, mock

from preview_mirror import (
    CameraSpec, CaptureTimeline, DisplayMode, Event, Preview, Surface, SDL_PIXELFORMAT_MJPG,
    SDL_PIXELFORMAT_RGBA32, SDL_PIXELFORMAT_YUY2, SDL_EVENT_CAMERA_DEVICE_REMOVED,
    SDL_EVENT_KEY_DOWN, SDL_SCANCODE_ESCAPE, create_preview_window, frame_geometry,
    poll_events, run_live, verify_kms_output,
)


def fields(rect):
    return rect.x, rect.y, rect.w, rect.h


class GeometryTests(TestCase):
    def test_contain_preserves_entire_source_in_portrait(self):
        src, dst = frame_geometry(1280, 720, 900, 1600, 0, "contain")
        self.assertIsNone(src)
        self.assertEqual(fields(dst), (0, 547, 900, 506))

    def test_cover_crops_source_and_fills_portrait(self):
        src, dst = frame_geometry(1280, 720, 900, 1600, 0, "cover")
        self.assertEqual(fields(src), (437, 0, 405, 720))
        self.assertEqual(fields(dst), (0, 0, 900, 1600))

    def test_rotated_cover_uses_logical_portrait(self):
        src, dst = frame_geometry(1280, 720, 1600, 900, 90, "cover")
        self.assertEqual(fields(src), (437, 0, 405, 720))
        self.assertEqual(fields(dst), (350, -350, 900, 1600))


class KmsModeTests(TestCase):
    def setUp(self):
        self.sdl = mock.Mock()
        self.sdl.SDL_GetCurrentVideoDriver.return_value = b"kmsdrm"
        self.sdl.SDL_GetPrimaryDisplay.return_value = 1
        self.current = DisplayMode(1, 0, 1600, 900, 1, 60, 60, 1, None)
        self.sdl.SDL_GetCurrentDisplayMode.return_value = C.pointer(self.current)
        self.sdl.SDL_CreateWindow.return_value = 100
        self.sdl.SDL_GetError.return_value = b"test error"
        def closest(display, width, height, refresh, high_density, mode):
            C.memmove(mode, C.byref(self.current), C.sizeof(self.current))
            return True
        self.sdl.SDL_GetClosestFullscreenDisplayMode.side_effect = closest

    def test_kms_fullscreen_uses_detected_dimensions_before_entering_fullscreen(self):
        with contextlib.redirect_stdout(io.StringIO()):
            window, expected = create_preview_window(self.sdl, fullscreen=True)
        self.assertEqual((window, expected), (100, (1, 1600, 900)))
        self.sdl.SDL_CreateWindow.assert_called_once_with(b"Art Mirror SDL3 preview", 1600, 900, 0)
        self.sdl.SDL_SetWindowFullscreen.assert_called_once_with(100, True)
        self.sdl.SDL_SyncWindow.assert_called_once_with(100)
        call = self.sdl.SDL_SetWindowFullscreenMode.call_args
        self.assertEqual(call.args[0], 100)
        selected = C.cast(call.args[1], C.POINTER(DisplayMode)).contents
        self.assertEqual((selected.w, selected.h), (1600, 900))
        self.assertLess(self.sdl.mock_calls.index(mock.call.SDL_SetWindowFullscreenMode(*call.args)),
                        self.sdl.mock_calls.index(mock.call.SDL_SetWindowFullscreen(100, True)))

    def test_rejects_different_resolution_instead_of_silent_fallback(self):
        def different(display, width, height, refresh, high_density, mode):
            output = C.cast(mode, C.POINTER(DisplayMode)).contents
            output.w, output.h = 1280, 960
            return True
        self.sdl.SDL_GetClosestFullscreenDisplayMode.side_effect = different
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "not available"):
            create_preview_window(self.sdl, fullscreen=True)
        self.sdl.SDL_CreateWindow.assert_not_called()

    def test_fullscreen_configuration_failure_destroys_window(self):
        self.sdl.SDL_SetWindowFullscreenMode.return_value = False
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "SDL_SetWindowFullscreenMode"):
            create_preview_window(self.sdl, fullscreen=True)
        self.sdl.SDL_DestroyWindow.assert_called_once_with(100)
        self.sdl.SDL_SetWindowFullscreen.assert_not_called()

    def test_wayland_fullscreen_remains_unchanged(self):
        self.sdl.SDL_GetCurrentVideoDriver.return_value = b"wayland"
        self.assertEqual(create_preview_window(self.sdl, fullscreen=True), (100, None))
        self.sdl.SDL_CreateWindow.assert_called_once_with(b"Art Mirror SDL3 preview", 450, 800, 1)
        self.sdl.SDL_GetPrimaryDisplay.assert_not_called()

    def test_verify_reports_final_mode_and_renderer_mismatch(self):
        def output(renderer, w, h):
            C.cast(w, C.POINTER(C.c_int)).contents.value = 1280
            C.cast(h, C.POINTER(C.c_int)).contents.value = 960
            return True
        self.sdl.SDL_GetRenderOutputSize.side_effect = output
        with contextlib.redirect_stdout(io.StringIO()) as stream, contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(verify_kms_output(self.sdl, 3, (1, 1600, 900)))
        self.assertIn("native_output_match=false", stream.getvalue())

    def test_verify_accepts_matching_final_mode_and_output(self):
        def output(renderer, w, h):
            C.cast(w, C.POINTER(C.c_int)).contents.value = 1600
            C.cast(h, C.POINTER(C.c_int)).contents.value = 900
            return True
        self.sdl.SDL_GetRenderOutputSize.side_effect = output
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertTrue(verify_kms_output(self.sdl, 3, (1, 1600, 900)))
        self.assertIn("native_output_match=true", stream.getvalue())


class PreviewTests(TestCase):
    def setUp(self):
        self.sdl, self.image = mock.Mock(), mock.Mock()
        self.sdl.SDL_GetError.return_value = b"simulated failure"
        self.sdl.SDL_CreateTexture.return_value = 77
        self.preview = Preview(self.sdl, self.image, 10, 2, 2, 0, "contain")
        self.addCleanup(self.preview.close)
        self.buf = C.create_string_buffer(16)
        self.rgba = Surface(0, SDL_PIXELFORMAT_RGBA32, 2, 2, 8, C.addressof(self.buf))
        self.yuy2 = Surface(0, SDL_PIXELFORMAT_YUY2, 2, 2, 4, C.addressof(self.buf))
        self.mjpg = Surface(0, SDL_PIXELFORMAT_MJPG, 2, 2, 12, C.addressof(self.buf))
        self.sdl.SDL_ConvertSurface.return_value = C.addressof(self.rgba)
        self.image.IMG_LoadTyped_IO.return_value = C.addressof(self.yuy2)
        self.sdl.SDL_IOFromConstMem.return_value = 99

    def test_texture_reused_and_borrowed_rgba_not_destroyed(self):
        self.preview.upload(C.byref(self.rgba))
        self.preview.upload(C.byref(self.rgba))
        self.sdl.SDL_CreateTexture.assert_called_once()
        self.assertEqual(self.sdl.SDL_UpdateTexture.call_count, 2)
        self.sdl.SDL_DestroySurface.assert_not_called()
        self.preview.close()
        self.preview.close()
        self.sdl.SDL_DestroyTexture.assert_called_once_with(77)

    def test_yuy2_conversion_releases_temporary_on_upload_error(self):
        self.sdl.SDL_UpdateTexture.return_value = False
        with self.assertRaisesRegex(RuntimeError, "SDL_UpdateTexture"):
            self.preview.upload(C.byref(self.yuy2))
        self.sdl.SDL_DestroySurface.assert_called_once_with(C.addressof(self.rgba))

    def test_mjpg_uses_compressed_length_and_releases_both_surfaces(self):
        self.preview.upload(C.byref(self.mjpg))
        self.sdl.SDL_IOFromConstMem.assert_called_once_with(C.addressof(self.buf), 12)
        self.image.IMG_LoadTyped_IO.assert_called_once_with(99, True, b"JPG")
        self.sdl.SDL_DestroySurface.assert_has_calls([
            mock.call(C.addressof(self.rgba)), mock.call(C.addressof(self.yuy2))])

    def test_mjpg_decode_failure_does_not_upload(self):
        self.image.IMG_LoadTyped_IO.return_value = None
        with self.assertRaisesRegex(RuntimeError, "IMG_LoadTyped_IO"):
            self.preview.upload(C.byref(self.mjpg))
        self.sdl.SDL_UpdateTexture.assert_not_called()
        self.sdl.SDL_DestroySurface.assert_not_called()

    def test_present_separates_draw_submission_and_present_call(self):
        with mock.patch.object(self.preview, "draw") as draw, mock.patch(
                "preview_mirror.time.perf_counter", side_effect=(1.0, 1.002, 1.082)):
            draw_time, present_time = self.preview.present()
        draw.assert_called_once_with()
        self.sdl.SDL_RenderPresent.assert_called_once_with(10)
        self.assertAlmostEqual(draw_time, 0.002)
        self.assertAlmostEqual(present_time, 0.08)

    def test_wrong_frame_dimensions_rejected(self):
        self.rgba.w = 3
        with self.assertRaisesRegex(RuntimeError, "Unexpected frame dimensions"):
            self.preview.upload(C.byref(self.rgba))
        self.sdl.SDL_UpdateTexture.assert_not_called()


class EventTests(TestCase):
    def poll(self, event_type, scancode=0):
        sdl = mock.Mock()
        event = Event()
        event.type = event_type
        event.key.scancode = scancode
        def next_event(pointer):
            C.memmove(pointer, C.byref(event), C.sizeof(event))
            sdl.SDL_PollEvent.side_effect = None
            sdl.SDL_PollEvent.return_value = False
            return True
        sdl.SDL_PollEvent.side_effect = next_event
        return poll_events(sdl)

    def test_escape_requests_exit(self):
        self.assertTrue(self.poll(SDL_EVENT_KEY_DOWN, SDL_SCANCODE_ESCAPE))

    def test_camera_removal_is_failure(self):
        with self.assertRaisesRegex(RuntimeError, "removed"):
            self.poll(SDL_EVENT_CAMERA_DEVICE_REMOVED)


class CaptureLifecycleTests(TestCase):
    def test_upload_failure_releases_camera_frame_then_camera(self):
        sdl, image = mock.Mock(), mock.Mock()
        spec = CameraSpec(SDL_PIXELFORMAT_YUY2, 0, 2, 2, 15, 1)
        device = SimpleNamespace(instance_id=3)
        args = SimpleNamespace(rotation=0, fit="contain", duration=0.1)
        sdl.SDL_OpenCamera.return_value = 11
        sdl.SDL_GetCameraPermissionState.return_value = 1
        sdl.SDL_HasEvent.return_value = False
        sdl.SDL_PollEvent.return_value = False
        sdl.SDL_GetPixelFormatName.return_value = b"YUY2"
        sdl.SDL_CreateTexture.return_value = 33
        sdl.SDL_GetError.return_value = b"test"
        def negotiate(camera, output):
            C.memmove(output, C.byref(spec), C.sizeof(spec))
            return True
        sdl.SDL_GetCameraFormat.side_effect = negotiate
        frame = Surface(0, SDL_PIXELFORMAT_YUY2, 2, 2, 4, None)
        sdl.SDL_AcquireCameraFrame.return_value = C.addressof(frame)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "no accessible"):
            run_live(sdl, image, 22, device, spec, args)
        sdl.SDL_ReleaseCameraFrame.assert_called_once_with(11, C.addressof(frame))
        sdl.SDL_DestroyTexture.assert_called_once_with(33)
        sdl.SDL_CloseCamera.assert_called_once_with(11)
        self.assertLess(sdl.mock_calls.index(mock.call.SDL_ReleaseCameraFrame(11, C.addressof(frame))),
                        sdl.mock_calls.index(mock.call.SDL_CloseCamera(11)))

    def test_interrupt_after_frame_reports_partial_summary_and_releases_resources(self):
        sdl, image = mock.Mock(), mock.Mock()
        spec = CameraSpec(SDL_PIXELFORMAT_RGBA32, 0, 2, 2, 15, 1)
        device = SimpleNamespace(instance_id=3)
        args = SimpleNamespace(rotation=0, fit="cover", duration=20)
        sdl.SDL_OpenCamera.return_value = 11
        sdl.SDL_GetCameraPermissionState.return_value = 1
        sdl.SDL_HasEvent.return_value = False
        sdl.SDL_PollEvent.return_value = False
        sdl.SDL_GetPixelFormatName.return_value = b"RGBA32"
        sdl.SDL_GetCurrentCameraDriver.return_value = b"test"
        sdl.SDL_CreateTexture.return_value = 33
        def negotiate(camera, output):
            C.memmove(output, C.byref(spec), C.sizeof(spec))
            return True
        sdl.SDL_GetCameraFormat.side_effect = negotiate
        buf = C.create_string_buffer(16)
        frame = Surface(0, SDL_PIXELFORMAT_RGBA32, 2, 2, 8, C.addressof(buf))
        sdl.SDL_AcquireCameraFrame.side_effect = [C.addressof(frame), KeyboardInterrupt]
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.object(Preview, "present", return_value=(0.002, 0.008)):
            self.assertEqual(run_live(sdl, image, 22, device, spec, args), 130)
        self.assertIn("reason=sigint", output.getvalue())
        self.assertIn("acquired=1 presented=1", output.getvalue())
        self.assertIn("partial measurements only", output.getvalue())
        self.assertIn("mean_render_present_ms=10.00 mean_draw_ms=2.00 mean_present_call_ms=8.00", output.getvalue())
        sdl.SDL_ReleaseCameraFrame.assert_called_once_with(11, C.addressof(frame))
        sdl.SDL_DestroyTexture.assert_called_once_with(33)
        sdl.SDL_CloseCamera.assert_called_once_with(11)


class TimelineTests(TestCase):
    def test_relative_delay_uses_differences_not_clock_epoch(self):
        timeline = CaptureTimeline()
        timeline.observe(1000.0, 2000000000)
        timeline.observe(1000.2, 2100000000)
        self.assertIn("relative_capture_delay_ms=100.0", timeline.describe())
        timeline.observe(1000.3, 2300000000)
        self.assertIn("relative_capture_delay_max_ms=100.0", timeline.describe())

    def test_unavailable_or_regressing_timestamps_disable_metric(self):
        for bad in (0, 99):
            timeline = CaptureTimeline()
            timeline.observe(1.0, 100)
            timeline.observe(1.1, bad)
            self.assertIn("relative_capture_delay_ms=n/a", timeline.describe())
