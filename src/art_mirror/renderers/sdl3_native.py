"""Minimal ctypes bindings for the SDL/SDL_image 3.2 gallery API.

Native libraries are loaded lazily; importing this module does not initialize SDL.
"""
import ctypes as C

from ..renderer import RendererError
from ..sdl3_common import (
    CameraDeviceEvent, SDL_EVENT_CAMERA_DEVICE_ADDED, SDL_EVENT_CAMERA_DEVICE_DENIED,
    SDL_PIXELFORMAT_RGBA32, Surface, _load_library, bind, decode, version,
)


SDL_INIT_VIDEO = 0x20
SDL_WINDOW_FULLSCREEN = 0x1
SDL_WINDOW_RESIZABLE = 0x20
SDL_SCALEMODE_LINEAR = 1
SDL_BLENDMODE_NONE = 0
SDL_FLIP_NONE = 0
SDL_FLIP_HORIZONTAL = 1
SDL_TEXTUREACCESS_STREAMING = 1
SDL_EVENT_QUIT = 0x100
SDL_EVENT_WINDOW_CLOSE_REQUESTED = 0x210
SDL_EVENT_KEY_DOWN = 0x300
SDL_SCANCODE_G = 10
SDL_SCANCODE_M = 16
SDL_SCANCODE_ESCAPE = 41
SDL_EVENT_RENDER_TARGETS_RESET = 0x2000
SDL_EVENT_RENDER_DEVICE_RESET = 0x2001
SDL_EVENT_RENDER_DEVICE_LOST = 0x2002
REDRAW_EVENTS = frozenset((0x204, 0x206, 0x207, 0x20B, 0x213,
                           SDL_EVENT_RENDER_TARGETS_RESET))
MAX_TEXTURE_SIZE_PROPERTY = b"SDL.renderer.max_texture_size"


class Rect(C.Structure):
    _fields_ = [(field, C.c_int) for field in ("x", "y", "w", "h")]


class FRect(C.Structure):
    _fields_ = [(field, C.c_float) for field in ("x", "y", "w", "h")]


class DisplayMode(C.Structure):
    _fields_ = [("display_id", C.c_uint32), ("format", C.c_uint32),
                ("w", C.c_int), ("h", C.c_int), ("pixel_density", C.c_float),
                ("refresh_rate", C.c_float), ("refresh_rate_numerator", C.c_int),
                ("refresh_rate_denominator", C.c_int), ("internal", C.c_void_p)]


class KeyboardEvent(C.Structure):
    _fields_ = [("type", C.c_uint32), ("reserved", C.c_uint32),
                ("timestamp", C.c_uint64), ("window_id", C.c_uint32),
                ("which", C.c_uint32), ("scancode", C.c_int)]


class Event(C.Union):
    # SDL_Event has a 128-byte ABI and requires pointer/64-bit alignment.
    _fields_ = [("type", C.c_uint32), ("key", KeyboardEvent), ("camera", CameraDeviceEvent),
                ("padding", C.c_uint64 * 16)]


def load_libraries():
    """Load the graphics API only; do not load SDL2 or initialize any subsystem."""
    try:
        sdl, image = _load_library("SDL3"), _load_library("SDL3_image")
        bind(sdl, "SDL_GetVersion", C.c_int)
        bind(image, "IMG_Version", C.c_int)
        if min(sdl.SDL_GetVersion(), image.IMG_Version()) < 3002000:
            raise RendererError("SDL3 and SDL3_image 3.2 or later are required")
        ptr, boolean = C.c_void_p, C.c_bool
        u32, integer = C.c_uint32, C.c_int
        int_ptr, float_ptr = C.POINTER(integer), C.POINTER(C.c_float)
        byte_ptr = C.POINTER(C.c_uint8)
        mode_ptr, rect_ptr = C.POINTER(DisplayMode), C.POINTER(FRect)
        for name, result, arguments in (
            ("SDL_InitSubSystem", boolean, (u32,)),
            ("SDL_QuitSubSystem", None, (u32,)),
            ("SDL_GetError", C.c_char_p, ()),
            ("SDL_ClearError", boolean, ()),
            ("SDL_GetCurrentVideoDriver", C.c_char_p, ()),
            ("SDL_CreateWindow", ptr, (C.c_char_p, integer, integer, C.c_uint64)),
            ("SDL_DestroyWindow", None, (ptr,)),
            ("SDL_GetPrimaryDisplay", u32, ()),
            ("SDL_GetDisplayBounds", boolean, (u32, C.POINTER(Rect))),
            ("SDL_GetCurrentDisplayMode", mode_ptr, (u32,)),
            ("SDL_GetClosestFullscreenDisplayMode", boolean,
             (u32, integer, integer, C.c_float, boolean, mode_ptr)),
            ("SDL_SetWindowFullscreenMode", boolean, (ptr, mode_ptr)),
            ("SDL_SetWindowFullscreen", boolean, (ptr, boolean)),
            ("SDL_SyncWindow", boolean, (ptr,)),
            ("SDL_CreateRenderer", ptr, (ptr, C.c_char_p)),
            ("SDL_DestroyRenderer", None, (ptr,)),
            ("SDL_GetRendererName", C.c_char_p, (ptr,)),
            ("SDL_GetRendererProperties", u32, (ptr,)),
            ("SDL_GetNumberProperty", C.c_int64, (u32, C.c_char_p, C.c_int64)),
            ("SDL_GetRenderOutputSize", boolean, (ptr, int_ptr, int_ptr)),
            ("SDL_CursorVisible", boolean, ()),
            ("SDL_ShowCursor", boolean, ()),
            ("SDL_HideCursor", boolean, ()),
            ("SDL_CreateTextureFromSurface", ptr, (ptr, ptr)),
            ("SDL_CreateTexture", ptr, (ptr, u32, integer, integer, integer)),
            ("SDL_UpdateTexture", boolean, (ptr, ptr, ptr, integer)),
            ("SDL_SetTextureBlendMode", boolean, (ptr, u32)),
            ("SDL_DestroyTexture", None, (ptr,)),
            ("SDL_GetTextureSize", boolean, (ptr, float_ptr, float_ptr)),
            ("SDL_SetTextureScaleMode", boolean, (ptr, integer)),
            ("SDL_DestroySurface", None, (ptr,)),
            ("SDL_ReadSurfacePixel", boolean, (ptr, integer, integer, byte_ptr, byte_ptr, byte_ptr, byte_ptr)),
            ("SDL_GetSurfacePalette", ptr, (ptr,)),
            ("SDL_SurfaceHasColorKey", boolean, (ptr,)),
            ("SDL_ConvertSurface", ptr, (ptr, u32)),
            ("SDL_GetSurfaceBlendMode", boolean, (ptr, C.POINTER(u32))),
            ("SDL_SetSurfaceBlendMode", boolean, (ptr, u32)),
            ("SDL_ScaleSurface", ptr, (ptr, integer, integer, integer)),
            ("SDL_SetRenderDrawColor", boolean, (ptr, C.c_uint8, C.c_uint8, C.c_uint8, C.c_uint8)),
            ("SDL_RenderClear", boolean, (ptr,)),
            ("SDL_RenderTexture", boolean, (ptr, ptr, rect_ptr, rect_ptr)),
            ("SDL_RenderTextureRotated", boolean, (ptr, ptr, rect_ptr, rect_ptr, C.c_double, ptr, integer)),
            ("SDL_RenderPresent", boolean, (ptr,)),
            ("SDL_WaitEventTimeout", boolean, (C.POINTER(Event), integer)),
            ("SDL_PollEvent", boolean, (C.POINTER(Event),)),
        ):
            bind(sdl, name, result, *arguments)
        bind(image, "IMG_Load", ptr, C.c_char_p)
        return sdl, image
    except (OSError, AttributeError, RuntimeError) as error:
        raise RendererError(f"Cannot load SDL3/SDL3_image: {error}") from error
