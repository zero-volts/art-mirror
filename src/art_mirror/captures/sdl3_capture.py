"""SDL3 capture adapter with owned RGBA32 frames."""

import ctypes as C
import logging
import time
from typing import Optional

from ..capture import CaptureError, PixelFormat, VideoFrame
from ..sdl3_common import SDL_PIXELFORMAT_RGBA32, Surface, decode
from . import sdl3_camera_native as native
from .profiles import CameraProfile, rank_modes, select_mode

LOG = logging.getLogger(__name__)


def _surface(pointer):
    return C.cast(pointer, C.POINTER(Surface)).contents


class SDL3Capture:
    """Main-thread camera access with standalone or injected event ownership.

    The injected pump receives handle_camera_event and must route camera events.
    When provided, capture never independently consumes the SDL event queue.
    An optional mode selector may choose a different advertised YUY2/MJPG
    mode (e.g. low-workload detection); default mirror profile policy is unchanged.
    """

    def __init__(self, profile=CameraProfile.AUTO, camera_index=0, *, event_pump=None,
                 mode_selector=None):
        if type(camera_index) is not int or camera_index < 0:
            raise ValueError("Camera index must be a nonnegative integer")
        if not isinstance(profile, CameraProfile):
            raise ValueError("Unsupported camera profile")
        self._event_pump = event_pump
        self._mode_selector = mode_selector
        self.profile = profile
        self.camera_index = camera_index
        self.devices = ()
        self.device = self.selected_mode = self.effective_mode = None
        self.last_conversion_ms = self.last_copy_ms = 0.0
        self.last_camera_timestamp_ns = 0
        self._sdl = self._image = self._camera = None
        self._owns_subsystem = False
        self._failure = None

    def initialize(self):
        if self._owns_subsystem:
            raise CaptureError("Capture already initialized")
        self.devices = ()
        self.device = self.selected_mode = self.effective_mode = None
        self._failure = None
        self.last_conversion_ms = self.last_copy_ms = 0.0
        self.last_camera_timestamp_ns = 0
        try:
            self._sdl, self._image = native.load_libraries()
            sdl = self._sdl
            native.check(sdl, sdl.SDL_InitSubSystem(native.SDL_INIT_CAMERA), "SDL_InitSubSystem(camera)")
            self._owns_subsystem = True
            self.devices = native.discover(sdl)
            if self.camera_index >= len(self.devices):
                raise CaptureError("No camera available at the requested index")
            self.device = self.devices[self.camera_index]
            if self.device.format_error:
                raise CaptureError(self.device.format_error)
            if self._mode_selector is None:
                self.selected_mode = select_mode(self.device.modes, self.profile)
            else:
                self.selected_mode = self._mode_selector(self.device.modes)
                if (self.selected_mode not in self.device.modes
                        or self.selected_mode.encoding not in ("YUY2", "MJPG")
                        or self.selected_mode.fps is None
                        or min(self.selected_mode.width, self.selected_mode.height) <= 0):
                    raise CaptureError("Mode selector returned an unsupported native mode")
            spec = native.to_spec(self.selected_mode)
            LOG.info("Camera: %s | driver=%s | requested=%s", self.device.name,
                     decode(sdl.SDL_GetCurrentCameraDriver()), self.selected_mode)
            self._camera = native.check(sdl, sdl.SDL_OpenCamera(self.device.instance_id, C.byref(spec)),
                                        "SDL_OpenCamera")
            self._wait_permission()
            actual = native.CameraSpec()
            native.check(sdl, sdl.SDL_GetCameraFormat(self._camera, C.byref(actual)), "SDL_GetCameraFormat")
            self.effective_mode = native.to_mode(sdl, actual)
            if self._mode_selector is None and not rank_modes([self.effective_mode], self.profile):
                raise CaptureError(f"Effective camera mode outside profile: {self.effective_mode}")
            if (self.effective_mode.width, self.effective_mode.height, self.effective_mode.encoding,
                    self.effective_mode.fps) != (self.selected_mode.width, self.selected_mode.height,
                                                 self.selected_mode.encoding, self.selected_mode.fps):
                raise CaptureError(f"Unexpected effective camera mode: {self.effective_mode}")
            LOG.info("Camera effective mode: %s", self.effective_mode)
        except BaseException:
            self.shutdown()
            raise

    def handle_camera_event(self, event_type, instance_id):
        """Route a native camera event for the selected instance only."""
        if self.device is None or instance_id != self.device.instance_id:
            return
        if event_type == native.SDL_EVENT_CAMERA_DEVICE_REMOVED:
            self._failure = "Selected camera disconnected"
        elif event_type == native.SDL_EVENT_CAMERA_DEVICE_DENIED:
            self._failure = "Camera access denied"
        if self._failure is not None:
            raise CaptureError(self._failure)

    def _check_events(self):
        if self._event_pump is not None:
            self._event_pump(self.handle_camera_event)
        else:
            for event_type, instance_id in native.camera_events(self._sdl):
                self.handle_camera_event(event_type, instance_id)

    def _wait_permission(self):
        deadline = time.monotonic() + 10
        while True:
            self._check_events()
            state = self._sdl.SDL_GetCameraPermissionState(self._camera)
            if state > 0:
                return
            if state < 0:
                raise CaptureError("Camera access denied")
            if time.monotonic() >= deadline:
                raise CaptureError("Camera permission timed out")
            time.sleep(0.05)

    def read_frame(self) -> Optional[VideoFrame]:
        if not self._camera:
            raise CaptureError("Capture not initialized")
        if self._failure is not None:
            raise CaptureError(self._failure)
        sdl = self._sdl
        try:
            self._check_events()
            sdl.SDL_ClearError()
            timestamp = C.c_uint64()
            frame = sdl.SDL_AcquireCameraFrame(self._camera, C.byref(timestamp))
            if not frame:
                error = sdl.SDL_GetError()
                if error:
                    raise CaptureError(f"SDL_AcquireCameraFrame: {decode(error)}")
                return None
            try:
                received_at_ns = time.monotonic_ns()
                self.last_camera_timestamp_ns = timestamp.value
                return self._normalize(frame, received_at_ns)
            finally:
                sdl.SDL_ReleaseCameraFrame(self._camera, frame)
        except MemoryError as error:
            self._failure = "Unable to allocate owned camera frame"
            raise CaptureError(self._failure) from error
        except CaptureError as error:
            self._failure = str(error)
            raise

    def _normalize(self, frame, received_at_ns):
        sdl = self._sdl
        info = _surface(frame)
        width, height = self.effective_mode.width, self.effective_mode.height
        expected_format = native.to_spec(self.effective_mode).format
        if ((info.w, info.h, info.format) != (width, height, expected_format)
                or not info.pixels or info.pitch <= 0):
            raise CaptureError("Invalid or unexpected camera surface")
        if info.format == native.SDL_PIXELFORMAT_YUY2 and info.pitch < width * 2:
            raise CaptureError("Invalid YUY2 camera pitch")
        decoded = converted = None
        started = time.perf_counter()
        try:
            source = frame
            if info.format == native.SDL_PIXELFORMAT_MJPG:
                locked_input = False
                try:
                    if info.flags & native.SDL_SURFACE_LOCK_NEEDED:
                        native.check(sdl, sdl.SDL_LockSurface(frame), "SDL_LockSurface(MJPG)")
                        locked_input = True
                        info = _surface(frame)
                    if not info.pixels or info.pitch <= 0:
                        raise CaptureError("Invalid compressed camera data")
                    stream = native.check(sdl, sdl.SDL_IOFromConstMem(info.pixels, info.pitch),
                                          "SDL_IOFromConstMem")
                    decoded = native.check(sdl, self._image.IMG_LoadTyped_IO(stream, True, b"JPG"),
                                           "IMG_LoadTyped_IO(MJPG)")
                finally:
                    if locked_input:
                        sdl.SDL_UnlockSurface(frame)
                source = decoded
            source_info = _surface(source)
            if (source_info.w, source_info.h) != (width, height):
                raise CaptureError("Decoded camera dimensions differ from the effective mode")
            if source_info.format != SDL_PIXELFORMAT_RGBA32:
                converted = native.check(sdl, sdl.SDL_ConvertSurface(source, SDL_PIXELFORMAT_RGBA32),
                                         "SDL_ConvertSurface(RGBA32)")
                source = converted
            ready = time.perf_counter()
            rgba = _surface(source)
            locked = False
            try:
                if rgba.flags & native.SDL_SURFACE_LOCK_NEEDED:
                    native.check(sdl, sdl.SDL_LockSurface(source), "SDL_LockSurface")
                    locked = True
                    rgba = _surface(source)
                if ((rgba.w, rgba.h, rgba.format) != (width, height, SDL_PIXELFORMAT_RGBA32)
                        or not rgba.pixels or rgba.pitch < width * 4):
                    raise CaptureError("Invalid decoded RGBA32 camera surface")
                pixels = C.string_at(rgba.pixels, rgba.pitch * height)
                pitch = rgba.pitch
                copied = time.perf_counter()
            finally:
                if locked:
                    sdl.SDL_UnlockSurface(source)
            self.last_conversion_ms = (ready - started) * 1000
            self.last_copy_ms = (copied - ready) * 1000
            return VideoFrame(width, height, PixelFormat.RGBA32, pitch, pixels, received_at_ns)
        finally:
            if converted:
                sdl.SDL_DestroySurface(converted)
            if decoded:
                sdl.SDL_DestroySurface(decoded)

    def shutdown(self):
        try:
            if self._camera:
                self._sdl.SDL_CloseCamera(self._camera)
        finally:
            self._camera = None
            try:
                if self._owns_subsystem:
                    self._sdl.SDL_QuitSubSystem(native.SDL_INIT_CAMERA)
            finally:
                self._owns_subsystem = False
                self._sdl = self._image = None
                self._failure = None
