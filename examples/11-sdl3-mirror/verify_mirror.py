"""Native dummy/software pixel checks for the production video renderer."""

import ctypes as C
import os
import time

from art_mirror.capture import PixelFormat, VideoFrame
from art_mirror.geometry import contain_rect, destination_rect
from art_mirror.renderers import sdl3_native as native
from art_mirror.renderers.sdl3_renderer import SDL3Renderer
from art_mirror.renderer import RendererEvent

COLORS = ((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0))


def require(value, message):
    if not value:
        raise RuntimeError(message)


def frame(colors, width=80, height=120):
    # Add padding to verify SDL consumes the actual row pitch.
    rows = [b"".join(bytes((*colors[(2 if y >= height // 2 else 0) +
                                    (1 if x >= width // 2 else 0)], 255))
                     for x in range(width)) + b"\0" * 8 for y in range(height)]
    return VideoFrame(width, height, PixelFormat.RGBA32, width * 4 + 8,
                      b"".join(rows), time.monotonic_ns())


def verify(rotation, fit):
    renderer = SDL3Renderer(fullscreen=bool(rotation), rotation=rotation, fit=fit)
    original = None
    try:
        renderer.initialize()
        sdl = renderer._sdl
        native.bind(sdl, "SDL_RenderReadPixels", C.c_void_p, C.c_void_p, C.c_void_p)
        native.bind(sdl, "SDL_ReadSurfacePixel", C.c_bool, C.c_void_p, C.c_int, C.c_int,
                    *([C.POINTER(C.c_uint8)] * 4))
        native.bind(sdl, "SDL_PushEvent", C.c_bool, C.POINTER(native.Event))
        original = sdl.SDL_RenderPresent
        samples = []
        def inspect(pointer):
            ow, oh = renderer._output_size()
            dest = (contain_rect(80, 120, ow, oh, rotation) if fit == "contain"
                    else destination_rect(ow, oh, rotation))
            surface = renderer._check(sdl.SDL_RenderReadPixels(pointer, None), "SDL_RenderReadPixels")
            try:
                samples.clear()
                for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                    x, y = dx * dest.width / 4, dy * dest.height / 4
                    if rotation == 90:
                        x, y = -y, x
                    elif rotation == 270:
                        x, y = y, -x
                    rgba = [C.c_uint8() for _ in range(4)]
                    renderer._check(sdl.SDL_ReadSurfacePixel(
                        surface, int(ow/2+x), int(oh/2+y), *(C.byref(v) for v in rgba)),
                        "SDL_ReadSurfacePixel")
                    samples.append(tuple(v.value for v in rgba[:3]))
                if fit == "contain":
                    rgba = [C.c_uint8() for _ in range(4)]
                    renderer._check(sdl.SDL_ReadSurfacePixel(
                        surface, 0, 0, *(C.byref(v) for v in rgba)), "SDL_ReadSurfacePixel")
                    require(tuple(v.value for v in rgba[:3]) == (0, 0, 0), "Contain margin not black")
            finally:
                sdl.SDL_DestroySurface(surface)
            return original(pointer)
        sdl.SDL_RenderPresent = inspect

        renderer.present_frame(frame(COLORS))
        texture = renderer._texture
        expected = (COLORS[1], COLORS[0], COLORS[3], COLORS[2])
        require(tuple(samples) == expected, f"{rotation}/{fit} mirror pixels: {samples}")
        other = tuple((b, r, g) for r, g, b in COLORS)
        renderer.present_frame(frame(other))
        require(renderer._texture == texture, "Video texture recreated unnecessarily")
        require(tuple(samples) == (other[1], other[0], other[3], other[2]),
                "Second frame was not updated")

        camera_events = []
        event = native.Event()
        event.camera.type, event.camera.which = native.SDL_EVENT_CAMERA_DEVICE_ADDED, 77
        renderer._check(sdl.SDL_PushEvent(C.byref(event)), "SDL_PushEvent(camera)")
        event = native.Event()
        event.type = native.SDL_EVENT_KEY_DOWN
        event.key.scancode = native.SDL_SCANCODE_ESCAPE
        renderer._check(sdl.SDL_PushEvent(C.byref(event)), "SDL_PushEvent(Escape)")
        require(renderer.poll_events(lambda t, i: camera_events.append((t, i))) is RendererEvent.QUIT,
                "Escape not routed")
        require((native.SDL_EVENT_CAMERA_DEVICE_ADDED, 77) in camera_events, "Camera event not routed")
        print(f"rotation={rotation} fit={fit}: mirrored pixels, padded pitch, texture reuse, event routing passed")
    finally:
        if original is not None:
            renderer._sdl.SDL_RenderPresent = original
        renderer.shutdown()


def main():
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_RENDER_DRIVER"] = "software"
    for rotation in (0, 90, 270):
        for fit in ("cover", "contain"):
            verify(rotation, fit)
    print("Native mirror renderer checks passed; no physical camera/display opened.")


if __name__ == "__main__":
    main()
