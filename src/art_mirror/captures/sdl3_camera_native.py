"""Minimal SDL3 camera and SDL3_image bindings for the 3.2 ABI."""

import ctypes as C
from dataclasses import dataclass
from typing import Optional, Tuple

from ..capture import CaptureError
from ..sdl3_common import (
    CameraDeviceEvent, SDL_EVENT_CAMERA_DEVICE_ADDED, SDL_EVENT_CAMERA_DEVICE_REMOVED,
    SDL_EVENT_CAMERA_DEVICE_APPROVED, SDL_EVENT_CAMERA_DEVICE_DENIED, _load_library, bind, decode,
)
from .profiles import CameraMode

SDL_INIT_CAMERA = 0x00010000
SDL_GETEVENT = 2
SDL_PIXELFORMAT_YUY2 = 0x32595559
SDL_PIXELFORMAT_MJPG = 0x47504A4D
SDL_SURFACE_LOCK_NEEDED = 0x2
_FORMATS = {"YUY2": SDL_PIXELFORMAT_YUY2, "MJPG": SDL_PIXELFORMAT_MJPG}


class CameraSpec(C.Structure):
    _fields_ = [("format", C.c_uint32), ("colorspace", C.c_uint32),
                ("width", C.c_int), ("height", C.c_int),
                ("framerate_numerator", C.c_int), ("framerate_denominator", C.c_int)]


class Event(C.Union):
    _fields_ = [("type", C.c_uint32), ("camera", CameraDeviceEvent),
                ("padding", C.c_uint64 * 16)]


@dataclass(frozen=True)
class CameraDevice:
    instance_id: int
    name: str
    modes: Tuple[CameraMode, ...]
    format_error: Optional[str] = None


def load_libraries():
    """Bind camera and conversion APIs without initializing video or SDL2."""
    try:
        sdl, image = _load_library("SDL3"), _load_library("SDL3_image")
        ptr, u32, integer, boolean = C.c_void_p, C.c_uint32, C.c_int, C.c_bool
        spec_ptr = C.POINTER(CameraSpec)
        for name, result, arguments in (
            ("SDL_GetVersion", integer, ()),
            ("SDL_InitSubSystem", boolean, (u32,)),
            ("SDL_QuitSubSystem", None, (u32,)),
            ("SDL_GetError", C.c_char_p, ()),
            ("SDL_ClearError", boolean, ()),
            ("SDL_free", None, (ptr,)),
            ("SDL_GetCurrentCameraDriver", C.c_char_p, ()),
            ("SDL_GetCameras", C.POINTER(u32), (C.POINTER(integer),)),
            ("SDL_GetCameraName", C.c_char_p, (u32,)),
            ("SDL_GetCameraSupportedFormats", C.POINTER(spec_ptr), (u32, C.POINTER(integer))),
            ("SDL_GetPixelFormatName", C.c_char_p, (u32,)),
            ("SDL_OpenCamera", ptr, (u32, spec_ptr)),
            ("SDL_GetCameraPermissionState", integer, (ptr,)),
            ("SDL_GetCameraFormat", boolean, (ptr, spec_ptr)),
            ("SDL_AcquireCameraFrame", ptr, (ptr, C.POINTER(C.c_uint64))),
            ("SDL_ReleaseCameraFrame", None, (ptr, ptr)),
            ("SDL_CloseCamera", None, (ptr,)),
            ("SDL_PumpEvents", None, ()),
            ("SDL_PeepEvents", integer, (C.POINTER(Event), integer, integer, u32, u32)),
            ("SDL_ConvertSurface", ptr, (ptr, u32)),
            ("SDL_DestroySurface", None, (ptr,)),
            ("SDL_LockSurface", boolean, (ptr,)),
            ("SDL_UnlockSurface", None, (ptr,)),
            ("SDL_IOFromConstMem", ptr, (ptr, C.c_size_t)),
        ):
            bind(sdl, name, result, *arguments)
        bind(image, "IMG_Version", integer)
        bind(image, "IMG_LoadTyped_IO", ptr, ptr, boolean, C.c_char_p)
        if min(sdl.SDL_GetVersion(), image.IMG_Version()) < 3002000:
            raise CaptureError("SDL3 and SDL3_image 3.2 or later are required")
        return sdl, image
    except (OSError, AttributeError, RuntimeError) as error:
        raise CaptureError(f"Cannot load SDL3 camera libraries: {error}") from error


def check(sdl, result, operation):
    if not result:
        raise CaptureError(f"{operation}: {decode(sdl.SDL_GetError())}")
    return result


def to_mode(sdl, spec):
    encoding = next((name for name, value in _FORMATS.items() if value == spec.format), None)
    if encoding is None:
        encoding = decode(sdl.SDL_GetPixelFormatName(spec.format))
    return CameraMode(spec.width, spec.height, encoding, spec.framerate_numerator,
                      spec.framerate_denominator, spec.colorspace)


def to_spec(mode):
    return CameraSpec(_FORMATS[mode.encoding], mode.colorspace, mode.width, mode.height,
                      mode.fps_numerator, mode.fps_denominator)


def discover(sdl):
    """Copy native capabilities; SDL owns the original allocations."""
    count = C.c_int()
    ids = check(sdl, sdl.SDL_GetCameras(C.byref(count)), "SDL_GetCameras")
    try:
        instance_ids = tuple(ids[i] for i in range(count.value))
    finally:
        sdl.SDL_free(ids)
    devices = []
    for instance_id in instance_ids:
        name = decode(sdl.SDL_GetCameraName(instance_id))
        count = C.c_int()
        specs = sdl.SDL_GetCameraSupportedFormats(instance_id, C.byref(count))
        if not specs:
            devices.append(CameraDevice(instance_id, name, (),
                           f"SDL_GetCameraSupportedFormats({name}): {decode(sdl.SDL_GetError())}"))
            continue
        try:
            modes = tuple(to_mode(sdl, specs[i].contents) for i in range(count.value))
        finally:
            sdl.SDL_free(specs)
        devices.append(CameraDevice(instance_id, name, modes))
    return tuple(devices)


def camera_events(sdl):
    """Standalone queue ownership: drain only camera events, not UI events."""
    sdl.SDL_PumpEvents()
    event = Event()
    while True:
        result = sdl.SDL_PeepEvents(C.byref(event), 1, SDL_GETEVENT,
                                   SDL_EVENT_CAMERA_DEVICE_ADDED, SDL_EVENT_CAMERA_DEVICE_DENIED)
        if result < 0:
            raise CaptureError(f"SDL_PeepEvents: {decode(sdl.SDL_GetError())}")
        if not result:
            return
        yield event.type, event.camera.which
