"""Hardware-independent tests for the SDL3 camera diagnostic."""
import contextlib
import ctypes as C
import io
from unittest import TestCase, mock

from probe_camera import CameraInfo, CameraSpec, capture, list_cameras


def set_count(pointer, value):
    C.cast(pointer, C.POINTER(C.c_int)).contents.value = value


class ProbeTests(TestCase):
    def setUp(self):
        self.sdl = mock.Mock()
        self.spec = CameraSpec(123, 0, 640, 480, 15, 1)
        self.device = CameraInfo(7, "Test camera", (self.spec,))
        self.sdl.SDL_GetError.return_value = b"test error"
        self.sdl.SDL_GetPixelFormatName.return_value = b"test-format"
        self.sdl.SDL_GetCurrentCameraDriver.return_value = b"test"
        self.sdl.SDL_OpenCamera.return_value = 123
        self.sdl.SDL_GetCameraPermissionState.return_value = 1
        self.sdl.SDL_HasEvent.return_value = False

        def get_format(camera, spec):
            C.memmove(spec, C.byref(self.spec), C.sizeof(self.spec))
            return True
        self.sdl.SDL_GetCameraFormat.side_effect = get_format

    def test_discovery_copies_and_frees_native_lists(self):
        ids = (C.c_uint32 * 1)(7)
        formats = (C.POINTER(CameraSpec) * 1)(C.pointer(self.spec))

        def get_cameras(count):
            set_count(count, 1)
            return ids

        def get_formats(camera, count):
            set_count(count, 1)
            return formats

        self.sdl.SDL_GetCameras.side_effect = get_cameras
        self.sdl.SDL_GetCameraName.return_value = b"Test camera"
        self.sdl.SDL_GetCameraSupportedFormats.side_effect = get_formats
        result = list_cameras(self.sdl)
        self.assertEqual(result[0].instance_id, 7)
        self.assertEqual(result[0].name, "Test camera")
        self.spec.width = 123
        self.assertEqual(result[0].formats[0].width, 640)
        self.assertEqual(self.sdl.SDL_free.call_count, 2)
        self.sdl.SDL_OpenCamera.assert_not_called()

    def test_capture_releases_every_frame_and_camera(self):
        self.sdl.SDL_AcquireCameraFrame.side_effect = [456, None, 789] + [None] * 30
        with contextlib.redirect_stdout(io.StringIO()):
            capture(self.sdl, self.device, self.spec, 0.03)
        self.sdl.SDL_ReleaseCameraFrame.assert_has_calls([mock.call(123, 456), mock.call(123, 789)])
        self.assertEqual(self.sdl.SDL_ReleaseCameraFrame.call_count, 2)
        self.sdl.SDL_CloseCamera.assert_called_once_with(123)

    def test_zero_frames_is_failure_but_closes_camera(self):
        self.sdl.SDL_AcquireCameraFrame.return_value = None
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "No frame"):
            capture(self.sdl, self.device, self.spec, 0.01)
        self.sdl.SDL_ReleaseCameraFrame.assert_not_called()
        self.sdl.SDL_CloseCamera.assert_called_once_with(123)

    def test_removal_is_failure_before_counting_blank_frames(self):
        self.sdl.SDL_HasEvent.return_value = True
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "removed"):
            capture(self.sdl, self.device, self.spec, 0.01)
        self.sdl.SDL_AcquireCameraFrame.assert_not_called()
        self.sdl.SDL_CloseCamera.assert_called_once_with(123)

    def test_permission_denial_closes_camera(self):
        self.sdl.SDL_GetCameraPermissionState.return_value = -1
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "denied"):
            capture(self.sdl, self.device, self.spec, 0.01)
        self.sdl.SDL_CloseCamera.assert_called_once_with(123)
