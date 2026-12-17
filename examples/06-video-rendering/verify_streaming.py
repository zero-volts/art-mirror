"""Native SDL dummy experiment for streaming textures and logical mirror orientation."""

import ctypes
import os

import sdl2 as sdl

from art_mirror.geometry import contain_rect


FRAME_WIDTH, FRAME_HEIGHT = 160, 120
COLORS = ((255, 0, 0, 255), (0, 255, 0, 255),
          (0, 0, 255, 255), (255, 255, 0, 255))


def checked(result, operation):
    if result < 0:
        raise RuntimeError(f"{operation}: {sdl.SDL_GetError().decode(errors='replace')}")


def require_pointer(pointer, operation):
    if not pointer:
        raise RuntimeError(f"{operation}: {sdl.SDL_GetError().decode(errors='replace')}")
    return pointer


def synthetic_frame(number):
    """Produce an asymmetric RGBA frame; shift colors to detect stale uploads."""
    colors = COLORS[number:] + COLORS[:number]
    top = bytes(colors[0]) * (FRAME_WIDTH // 2) + bytes(colors[1]) * (FRAME_WIDTH // 2)
    bottom = bytes(colors[2]) * (FRAME_WIDTH // 2) + bytes(colors[3]) * (FRAME_WIDTH // 2)
    return top * (FRAME_HEIGHT // 2) + bottom * (FRAME_HEIGHT // 2), colors


def physical_point(cx, cy, dx, dy, rotation):
    """Resolve a point relative to the logical center into native output coordinates."""
    if rotation == 90:
        dx, dy = -dy, dx
    elif rotation == 270:
        dx, dy = dy, -dx
    return int(cx + dx), int(cy + dy)


def read_pixel(renderer, point):
    rect = sdl.SDL_Rect(*point, 1, 1)
    rgba = (ctypes.c_ubyte * 4)()
    checked(sdl.SDL_RenderReadPixels(renderer, ctypes.byref(rect),
                                     sdl.SDL_PIXELFORMAT_RGBA32, rgba, 4),
            "SDL_RenderReadPixels")
    return tuple(rgba)[:3]


def upload_frame(texture, raw, method):
    """Compare direct updates with writes to a locked streaming texture."""
    pitch = FRAME_WIDTH * 4
    buffer = ctypes.create_string_buffer(raw, len(raw))
    if method == "update":
        checked(sdl.SDL_UpdateTexture(texture, None, buffer, pitch),
                "SDL_UpdateTexture")
        return

    pixels, texture_pitch = ctypes.c_void_p(), ctypes.c_int()
    checked(sdl.SDL_LockTexture(texture, None, ctypes.byref(pixels),
                                ctypes.byref(texture_pitch)), "SDL_LockTexture")
    try:
        if texture_pitch.value == pitch:
            ctypes.memmove(pixels, buffer, len(raw))
        else:
            # Respect any row padding in the texture's actual pitch.
            for y in range(FRAME_HEIGHT):
                ctypes.memmove(pixels.value + y * texture_pitch.value,
                               ctypes.addressof(buffer) + y * pitch, pitch)
    finally:
        sdl.SDL_UnlockTexture(texture)


def verify_rotation(rotation, method):
    """Upload and render three frames using a single streaming texture."""
    width, height = (180, 320) if rotation == 0 else (320, 180)
    window = renderer = texture = None
    try:
        window = require_pointer(sdl.SDL_CreateWindow(
            b"Art Mirror synthetic video", 0, 0, width, height, sdl.SDL_WINDOW_HIDDEN),
            "SDL_CreateWindow")
        renderer = require_pointer(sdl.SDL_CreateRenderer(
            window, -1, sdl.SDL_RENDERER_SOFTWARE), "SDL_CreateRenderer")
        texture = require_pointer(sdl.SDL_CreateTexture(
            renderer, sdl.SDL_PIXELFORMAT_RGBA32, sdl.SDL_TEXTUREACCESS_STREAMING,
            FRAME_WIDTH, FRAME_HEIGHT), "SDL_CreateTexture")
        checked(sdl.SDL_SetTextureBlendMode(texture, sdl.SDL_BLENDMODE_NONE),
                "SDL_SetTextureBlendMode")
        native_width, native_height = ctypes.c_int(), ctypes.c_int()
        checked(sdl.SDL_GetRendererOutputSize(renderer, ctypes.byref(native_width),
                                               ctypes.byref(native_height)),
                "SDL_GetRendererOutputSize")
        width, height = native_width.value, native_height.value
        rect = contain_rect(FRAME_WIDTH, FRAME_HEIGHT, width, height, rotation)
        dest = sdl.SDL_FRect(*rect)
        cx, cy = width / 2, height / 2

        for index in range(3):
            raw, colors = synthetic_frame(index)
            upload_frame(texture, raw, method)
            checked(sdl.SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255),
                    "SDL_SetRenderDrawColor")
            checked(sdl.SDL_RenderClear(renderer), "SDL_RenderClear")
            checked(sdl.SDL_RenderCopyExF(renderer, texture, None, ctypes.byref(dest),
                                          float(rotation), None, sdl.SDL_FLIP_HORIZONTAL),
                    "SDL_RenderCopyExF")

            # Horizontal flip is evaluated in logical portrait coordinates.
            expected = (colors[1], colors[0], colors[3], colors[2])
            for (dx_sign, dy_sign), color in zip(
                    ((-1, -1), (1, -1), (-1, 1), (1, 1)), expected):
                point = physical_point(cx, cy, dx_sign * rect.width / 4,
                                       dy_sign * rect.height / 4, rotation)
                actual = read_pixel(renderer, point)
                if actual != color[:3]:
                    raise AssertionError((rotation, index, point, actual, color[:3]))
            margin = physical_point(cx, cy, 0, -rect.height / 2 - 10, rotation)
            if read_pixel(renderer, margin) != (0, 0, 0):
                raise AssertionError(f"Expected black margin at rotation {rotation}")
            sdl.SDL_RenderPresent(renderer)
    finally:
        if texture:
            sdl.SDL_DestroyTexture(texture)
        if renderer:
            sdl.SDL_DestroyRenderer(renderer)
        if window:
            sdl.SDL_DestroyWindow(window)
    print(f"{method}, rotation {rotation}: three uploads, one texture, mirrored quadrants and margin verified.")


def main():
    if os.environ.get("SDL_VIDEODRIVER") != "dummy":
        raise SystemExit("Set SDL_VIDEODRIVER=dummy for this off-screen verification.")
    checked(sdl.SDL_Init(sdl.SDL_INIT_VIDEO), "SDL_Init")
    try:
        for method in ("update", "lock"):
            for rotation in (0, 90, 270):
                verify_rotation(rotation, method)
    finally:
        sdl.SDL_Quit()
    print("Synthetic streaming texture verification passed.")


if __name__ == "__main__":
    main()
