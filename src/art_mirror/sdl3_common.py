"""Shared SDL3 ABI primitives; no native initialization at import time."""

import ctypes as C
from ctypes.util import find_library
from pathlib import Path
import sys

SDL_EVENT_CAMERA_DEVICE_ADDED = 0x1400
SDL_EVENT_CAMERA_DEVICE_REMOVED = 0x1401
SDL_EVENT_CAMERA_DEVICE_APPROVED = 0x1402
SDL_EVENT_CAMERA_DEVICE_DENIED = 0x1403

SDL_PIXELFORMAT_RGBA32 = 0x16762004 if sys.byteorder == "little" else 0x16462004


class Surface(C.Structure):
    """Public prefix of SDL_Surface; the remaining fields stay SDL-owned."""
    _fields_ = [("flags", C.c_uint32), ("format", C.c_uint32),
                ("w", C.c_int), ("h", C.c_int), ("pitch", C.c_int),
                ("pixels", C.c_void_p)]


def decode(value):
    return value.decode("utf-8", errors="replace") if value else "(unavailable)"


def version(value):
    return f"{value // 1000000}.{value // 1000 % 1000}.{value % 1000}"


def _load_library(name):
    if sys.platform == "darwin":
        package = "sdl3_image" if name == "SDL3_image" else "sdl3"
        for prefix in ("/opt/homebrew", "/usr/local"):
            candidate = Path(prefix) / "opt" / package / "lib" / f"lib{name}.dylib"
            if candidate.is_file():
                return C.CDLL(str(candidate))
    resolved = find_library(name)
    if resolved:
        return C.CDLL(resolved)
    raise OSError(f"Native {name} library not found")


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = list(arguments)
    return function


class CameraDeviceEvent(C.Structure):
    """Public SDL 3.2 camera-device event ABI."""
    _fields_ = [("type", C.c_uint32), ("reserved", C.c_uint32),
                ("timestamp", C.c_uint64), ("which", C.c_uint32)]
