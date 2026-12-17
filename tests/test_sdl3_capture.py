"""Test native camera ownership and errors without accessing physical hardware."""

import ctypes as C
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch, call

from art_mirror.capture import CaptureError, PixelFormat
from art_mirror.captures import sdl3_camera_native as n
from art_mirror.captures.profiles import CameraMode, CameraProfile
from art_mirror.captures.sdl3_capture import SDL3Capture
from art_mirror.sdl3_common import Surface, SDL_PIXELFORMAT_RGBA32

VGA = CameraMode(640, 480, "YUY2", 15, 1)
HD = CameraMode(1280, 720, "MJPG", 15, 1)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.sdl, self.image = Mock(), Mock()
        self.sdl.SDL_InitSubSystem.return_value = True
        self.sdl.SDL_OpenCamera.return_value = 123
        self.sdl.SDL_GetCameraPermissionState.return_value = 1
        self.sdl.SDL_GetCurrentCameraDriver.return_value = b"test"
        self.sdl.SDL_GetError.return_value = b""
        self.sdl.SDL_AcquireCameraFrame.return_value = None
        self.sdl.SDL_GetCameraFormat.side_effect = self.effective
        self.mode = VGA
        self.device = n.CameraDevice(23, "Test camera", (VGA,))
        for name, value in (("load_libraries", (self.sdl, self.image)),
                            ("discover", (self.device,)), ("camera_events", ())):
            patcher = patch.object(n, name, return_value=value)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.capture = SDL3Capture()
        self.addCleanup(self.capture.shutdown)

    def effective(self, camera, pointer):
        C.memmove(pointer, C.byref(n.to_spec(self.mode)), C.sizeof(n.CameraSpec))
        return True

    def surfaces(self, mjpg=False, padded=False):
        width, height = self.mode.width, self.mode.height
        raw_pitch = 16 if mjpg else width * 2
        raw_data = C.create_string_buffer(16 if mjpg else raw_pitch * height)
        pitch = width * 4 + (8 if padded else 0)
        data = C.create_string_buffer(b"\x7f" * (pitch * height))
        raw = Surface(0, n.SDL_PIXELFORMAT_MJPG if mjpg else n.SDL_PIXELFORMAT_YUY2,
                      width, height, raw_pitch, C.addressof(raw_data))
        rgba = Surface(0, SDL_PIXELFORMAT_RGBA32, width, height, pitch, C.addressof(data))
        raw_pointer, rgba_pointer = C.pointer(raw), C.pointer(rgba)
        self.sdl.SDL_AcquireCameraFrame.return_value = raw_pointer
        self.sdl.SDL_ConvertSurface.return_value = rgba_pointer
        return raw_pointer, rgba_pointer, raw_data, data

    def test_lifecycle_and_no_frame(self):
        with self.assertRaises(CaptureError):
            self.capture.read_frame()
        self.capture.initialize()
        self.assertEqual(self.capture.selected_mode, VGA)
        self.assertIsNone(self.capture.read_frame())
        with self.assertRaises(CaptureError):
            self.capture.initialize()
        self.capture.shutdown()
        self.capture.shutdown()
        self.sdl.SDL_CloseCamera.assert_called_once_with(123)
        self.sdl.SDL_QuitSubSystem.assert_called_once_with(n.SDL_INIT_CAMERA)
        self.capture.initialize()
        self.assertEqual(self.sdl.SDL_OpenCamera.call_count, 2)

    def test_auto_hd_native_spec(self):
        self.mode = HD
        self.discover.return_value = (replace(self.device, modes=(VGA, HD)),)
        self.capture.initialize()
        device_id, spec = self.sdl.SDL_OpenCamera.call_args.args
        self.assertEqual(device_id, 23)
        self.assertEqual(n.to_mode(self.sdl, C.cast(spec, C.POINTER(n.CameraSpec)).contents), HD)

    def test_lightweight_and_device_selection(self):
        capture = SDL3Capture(CameraProfile.LIGHTWEIGHT, 1)
        self.addCleanup(capture.shutdown)
        self.discover.return_value = (self.device, n.CameraDevice(99, "Other", (HD, VGA)))
        capture.initialize()
        self.assertEqual(capture.device.instance_id, 99)
        self.assertEqual(capture.selected_mode, VGA)

    def test_explicit_diagnostic_low_mode_is_not_production_profile(self):
        low = CameraMode(320, 240, "YUY2", 5, 1)
        self.mode = low
        self.discover.return_value = (replace(self.device, modes=(VGA, low)),)
        capture = SDL3Capture(mode_selector=lambda modes: low)
        self.addCleanup(capture.shutdown)
        capture.initialize()
        self.assertEqual(capture.effective_mode, low)

    def test_selector_must_return_advertised_mode(self):
        capture = SDL3Capture(mode_selector=lambda modes: HD)
        self.addCleanup(capture.shutdown)
        with self.assertRaisesRegex(CaptureError, "unsupported native mode"):
            capture.initialize()
        self.sdl.SDL_OpenCamera.assert_not_called()

    def test_diagnostic_effective_mode_must_match_selection(self):
        low = CameraMode(320, 240, "YUY2", 5, 1)
        self.discover.return_value = (replace(self.device, modes=(VGA, low)),)
        capture = SDL3Capture(mode_selector=lambda modes: low)
        self.addCleanup(capture.shutdown)
        with self.assertRaisesRegex(CaptureError, "Unexpected effective"):
            capture.initialize()

    def test_no_devices(self):
        self.discover.return_value = ()
        with self.assertRaisesRegex(CaptureError, "No camera"):
            self.capture.initialize()
        self.sdl.SDL_QuitSubSystem.assert_called_once()
        self.sdl.SDL_OpenCamera.assert_not_called()

    def test_unavailable_format_list(self):
        self.discover.return_value = (replace(self.device, modes=(), format_error="Discovery error"),)
        with self.assertRaisesRegex(CaptureError, "Discovery error"):
            self.capture.initialize()
        self.sdl.SDL_QuitSubSystem.assert_called_once()

    def test_no_supported_profile(self):
        self.discover.return_value = (replace(self.device, modes=(replace(VGA, fps_numerator=30),)),)
        with self.assertRaisesRegex(CaptureError, "No supported"):
            self.capture.initialize()
        self.sdl.SDL_OpenCamera.assert_not_called()

    def test_failed_init_does_not_quit_unowned_subsystem(self):
        self.sdl.SDL_InitSubSystem.return_value = False
        with self.assertRaisesRegex(CaptureError, "SDL_InitSubSystem"):
            self.capture.initialize()
        self.sdl.SDL_QuitSubSystem.assert_not_called()

    def test_failed_open_releases_subsystem(self):
        self.sdl.SDL_OpenCamera.return_value = None
        with self.assertRaisesRegex(CaptureError, "SDL_OpenCamera"):
            self.capture.initialize()
        self.sdl.SDL_CloseCamera.assert_not_called()
        self.sdl.SDL_QuitSubSystem.assert_called_once()

    def test_denied_permission_releases_camera(self):
        self.sdl.SDL_GetCameraPermissionState.return_value = -1
        with self.assertRaisesRegex(CaptureError, "denied"):
            self.capture.initialize()
        self.sdl.SDL_CloseCamera.assert_called_once_with(123)
        self.sdl.SDL_QuitSubSystem.assert_called_once()

    def test_permission_timeout(self):
        self.sdl.SDL_GetCameraPermissionState.return_value = 0
        with patch("art_mirror.captures.sdl3_capture.time.monotonic", side_effect=[0, 11]):
            with self.assertRaisesRegex(CaptureError, "timed out"):
                self.capture.initialize()
        self.sdl.SDL_CloseCamera.assert_called_once()

    def test_unexpected_effective_mode_rejected(self):
        self.mode = replace(VGA, fps_numerator=10)
        with self.assertRaisesRegex(CaptureError, "Unexpected effective"):
            self.capture.initialize()
        self.sdl.SDL_CloseCamera.assert_called_once()

    def test_out_of_budget_effective_mode_rejected(self):
        self.mode = replace(VGA, fps_numerator=30)
        with self.assertRaisesRegex(CaptureError, "outside profile"):
            self.capture.initialize()
        self.sdl.SDL_CloseCamera.assert_called_once()

    def test_owned_padded_frame_survives_release(self):
        self.capture.initialize()
        raw, rgba, _, data = self.surfaces(padded=True)
        self.sdl.SDL_ReleaseCameraFrame.side_effect = lambda *args: C.memset(data, 0, C.sizeof(data))
        frame = self.capture.read_frame()
        self.assertIs(frame.pixel_format, PixelFormat.RGBA32)
        self.assertEqual(frame.pitch, VGA.width * 4 + 8)
        self.assertEqual(frame.pixels, b"\x7f" * (frame.pitch * frame.height))
        self.sdl.SDL_DestroySurface.assert_called_once_with(rgba)
        self.sdl.SDL_ReleaseCameraFrame.assert_called_once_with(123, raw)

    def test_mjpg_owns_only_decoded_surfaces(self):
        self.discover.return_value = (replace(self.device, modes=(HD,)),)
        self.mode = HD
        self.capture.initialize()
        raw, rgba, _, data = self.surfaces(mjpg=True)
        decoded = C.pointer(Surface(0, 0x123, HD.width, HD.height, HD.width * 4, C.addressof(data)))
        self.sdl.SDL_IOFromConstMem.return_value = 777
        self.image.IMG_LoadTyped_IO.return_value = decoded
        frame = self.capture.read_frame()
        self.assertEqual(len(frame.pixels), HD.width * HD.height * 4)
        self.image.IMG_LoadTyped_IO.assert_called_once_with(777, True, b"JPG")
        self.assertEqual(self.sdl.SDL_DestroySurface.call_args_list, [call(rgba), call(decoded)])
        self.sdl.SDL_ReleaseCameraFrame.assert_called_once_with(123, raw)

    def test_mjpg_decode_failure_releases_borrowed_surface(self):
        self.mode = HD
        self.discover.return_value = (replace(self.device, modes=(HD,)),)
        self.capture.initialize()
        raw, _, _, _ = self.surfaces(mjpg=True)
        self.sdl.SDL_IOFromConstMem.return_value = 777
        self.image.IMG_LoadTyped_IO.return_value = None
        with self.assertRaisesRegex(CaptureError, "IMG_LoadTyped_IO"):
            self.capture.read_frame()
        self.image.IMG_LoadTyped_IO.assert_called_once_with(777, True, b"JPG")
        self.sdl.SDL_DestroySurface.assert_not_called()
        self.sdl.SDL_ReleaseCameraFrame.assert_called_once_with(123, raw)

    def test_interrupt_during_permission_releases_resources(self):
        self.sdl.SDL_GetCameraPermissionState.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.capture.initialize()
        self.sdl.SDL_CloseCamera.assert_called_once()
        self.sdl.SDL_QuitSubSystem.assert_called_once()

    def test_conversion_failure_releases_borrowed_surface(self):
        self.capture.initialize()
        raw, _, _, _ = self.surfaces()
        self.sdl.SDL_ConvertSurface.return_value = None
        with self.assertRaisesRegex(CaptureError, "ConvertSurface"):
            self.capture.read_frame()
        self.sdl.SDL_ReleaseCameraFrame.assert_called_once_with(123, raw)
        self.sdl.SDL_DestroySurface.assert_not_called()

    def test_copy_failure_cleans_up(self):
        self.capture.initialize()
        raw, rgba, _, _ = self.surfaces()
        with patch("art_mirror.captures.sdl3_capture.C.string_at", side_effect=MemoryError):
            with self.assertRaisesRegex(CaptureError, "allocate"):
                self.capture.read_frame()
        self.sdl.SDL_DestroySurface.assert_called_once_with(rgba)
        self.sdl.SDL_ReleaseCameraFrame.assert_called_once_with(123, raw)

    def test_invalid_pitch_releases_resources(self):
        self.capture.initialize()
        raw, rgba, _, _ = self.surfaces()
        rgba.contents.pitch = 1
        with self.assertRaisesRegex(CaptureError, "Invalid decoded"):
            self.capture.read_frame()
        self.sdl.SDL_DestroySurface.assert_called_once_with(rgba)
        self.sdl.SDL_ReleaseCameraFrame.assert_called_once_with(123, raw)

    def test_locked_surface_is_unlocked(self):
        self.capture.initialize()
        raw, rgba, _, _ = self.surfaces()
        rgba.contents.flags = n.SDL_SURFACE_LOCK_NEEDED
        self.sdl.SDL_LockSurface.return_value = True
        self.capture.read_frame()
        self.sdl.SDL_LockSurface.assert_called_once_with(rgba)
        self.sdl.SDL_UnlockSurface.assert_called_once_with(rgba)

    def test_removal_latches_failure_and_prevents_acquisition(self):
        self.capture.initialize()
        self.camera_events.return_value = ((n.SDL_EVENT_CAMERA_DEVICE_REMOVED, 23),)
        with self.assertRaisesRegex(CaptureError, "disconnected"):
            self.capture.read_frame()
        self.camera_events.return_value = ()
        with self.assertRaisesRegex(CaptureError, "disconnected"):
            self.capture.read_frame()
        self.sdl.SDL_AcquireCameraFrame.assert_not_called()

    def test_unrelated_removal_does_not_interrupt(self):
        self.capture.initialize()
        self.camera_events.return_value = ((n.SDL_EVENT_CAMERA_DEVICE_REMOVED, 99),)
        self.assertIsNone(self.capture.read_frame())

    def test_permission_event_denied(self):
        self.capture.initialize()
        self.camera_events.return_value = ((n.SDL_EVENT_CAMERA_DEVICE_DENIED, 23),)
        with self.assertRaisesRegex(CaptureError, "denied"):
            self.capture.read_frame()

    def test_external_event_pump_owns_queue(self):
        pump = Mock()
        capture = SDL3Capture(event_pump=pump)
        self.addCleanup(capture.shutdown)
        capture.initialize()
        self.assertIsNone(capture.read_frame())
        self.assertGreaterEqual(pump.call_count, 2)
        self.camera_events.assert_not_called()
        def removal(handler):
            handler(n.SDL_EVENT_CAMERA_DEVICE_REMOVED, self.device.instance_id)
        pump.side_effect = removal
        with self.assertRaisesRegex(CaptureError, "disconnected"):
            capture.read_frame()
        self.camera_events.assert_not_called()

    def test_null_with_sdl_error_is_not_no_frame(self):
        self.capture.initialize()
        self.sdl.SDL_GetError.return_value = b"allocation failure"
        with self.assertRaisesRegex(CaptureError, "allocation failure"):
            self.capture.read_frame()


class NativeTests(unittest.TestCase):
    def test_camera_event_range_and_device_id(self):
        sdl = Mock()
        def peep(pointer, count, action, lo, hi):
            self.assertEqual((count, action, lo, hi), (1, n.SDL_GETEVENT, 0x1400, 0x1403))
            event = C.cast(pointer, C.POINTER(n.Event)).contents
            event.camera.type, event.camera.which = n.SDL_EVENT_CAMERA_DEVICE_REMOVED, 77
            return 1
        sdl.SDL_PeepEvents.side_effect = peep
        events = n.camera_events(sdl)
        self.assertEqual(next(events), (n.SDL_EVENT_CAMERA_DEVICE_REMOVED, 77))
        sdl.SDL_PeepEvents.side_effect = None
        sdl.SDL_PeepEvents.return_value = 0
        self.assertEqual(list(events), [])

    def test_discovery_copies_and_frees_lists(self):
        sdl = Mock()
        ids = (C.c_uint32 * 1)(23)
        spec = n.to_spec(HD)
        specs = (C.POINTER(n.CameraSpec) * 1)(C.pointer(spec))
        def get_ids(count):
            C.cast(count, C.POINTER(C.c_int)).contents.value = 1
            return ids
        def get_specs(device, count):
            C.cast(count, C.POINTER(C.c_int)).contents.value = 1
            return specs
        sdl.SDL_GetCameras.side_effect = get_ids
        sdl.SDL_GetCameraSupportedFormats.side_effect = get_specs
        sdl.SDL_GetCameraName.return_value = b"Test"
        devices = n.discover(sdl)
        spec.width = 1
        self.assertEqual(devices, (n.CameraDevice(23, "Test", (HD,)),))
        self.assertEqual(sdl.SDL_free.call_args_list, [call(ids), call(specs)])
