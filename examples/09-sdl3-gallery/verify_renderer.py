"""Native SDL3 gallery smoke test using off-screen rendering; no camera or SDL2."""
import ctypes as C
import logging
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import zlib

from art_mirror.renderer import InvalidImageError, RendererEvent
from art_mirror.renderers import sdl3_native as native
from art_mirror.renderers.sdl3_renderer import SDL3Renderer


FIXTURES = Path(__file__).resolve().parents[1] / "01-pysdl2" / "fixtures"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def png(path, width, height, pixel):
    """Write a synthetic RGBA PNG without external dependencies."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))
    rows = b"".join(b"\0" + b"".join(bytes(pixel(x, y)) for x in range(width))
                    for y in range(height))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" +
                     chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class PixelProbe:
    """Test-only hook: read pixels before SDL_RenderPresent invalidates the backbuffer."""

    def __init__(self, renderer):
        self.renderer = renderer
        self.sdl = renderer._sdl
        self.present = self.sdl.SDL_RenderPresent
        pointer = C.c_void_p
        byte_ptr = C.POINTER(C.c_uint8)
        native.bind(self.sdl, "SDL_RenderReadPixels", pointer, pointer, pointer)
        native.bind(self.sdl, "SDL_ReadSurfacePixel", C.c_bool, pointer, C.c_int, C.c_int,
                    byte_ptr, byte_ptr, byte_ptr, byte_ptr)
        native.bind(self.sdl, "SDL_PushEvent", C.c_bool, C.POINTER(native.Event))
        self.points = [(0.5, 0.5)]
        self.samples = []
        self.sdl.SDL_RenderPresent = self.read_and_present

    def read_and_present(self, pointer):
        w, h = self.renderer._output_size()
        surface = self.renderer._check(self.sdl.SDL_RenderReadPixels(pointer, None),
                                       "SDL_RenderReadPixels")
        try:
            samples = []
            for x, y in self.points:
                rgba = [C.c_uint8() for _ in range(4)]
                self.renderer._check(self.sdl.SDL_ReadSurfacePixel(
                    surface, int(w*x), int(h*y), *(C.byref(v) for v in rgba)),
                    "SDL_ReadSurfacePixel")
                samples.append(tuple(v.value for v in rgba[:3]))
            self.samples = samples
        finally:
            self.sdl.SDL_DestroySurface(surface)
        return self.present(pointer)

    def close(self):
        self.sdl.SDL_RenderPresent = self.present


def verify_windowed(directory):
    for fit in ("cover", "contain", "auto"):
        r = SDL3Renderer(fullscreen=False, fit=fit)
        probe = None
        try:
            r.initialize()
            probe = PixelProbe(r)
            probe.points = [(0.5, 0.05), (0.5, 0.5)]
            r.present_image(FIXTURES / "landscape.jpg")
            require(probe.samples[1] != (0, 0, 0), "JPEG center is black")
            require((probe.samples[0] == (0, 0, 0)) == (fit != "cover"),
                    f"Unexpected {fit} landscape top sample: {probe.samples}")
            invalid = directory / "invalid.jpg"
            invalid.write_bytes(b"not an image")
            texture, samples = r._texture, probe.samples[:]
            for bad in (invalid, directory / "missing.png"):
                try:
                    r.present_image(bad)
                except InvalidImageError:
                    pass
                else:
                    raise RuntimeError("Invalid image accepted")
                require(r._texture == texture and probe.samples == samples,
                        "Invalid image replaced current texture")
            r.present_image(FIXTURES / "portrait.png")
            require(all(sample != (0, 0, 0) for sample in probe.samples),
                    "Portrait PNG must fill portrait output")
            print(f"{fit}: JPEG/PNG and invalid-image preservation passed")
            r.present_black()
            require(probe.samples == [(0, 0, 0)] * 2 and r._texture is None, "Black presentation failed")
            # Exercise transparent high-resolution surfaces with a deliberately small test bound.
            alpha = directory / "alpha.png"
            png(alpha, 128, 128, lambda x, y: (255, 0, 0, 128) if x < 64 else (0, 255, 0, 0))
            r._max_texture_size = 32
            probe.points = [(0.4, 0.5), (0.6, 0.5)]
            r.present_image(alpha)
            tw, th = C.c_float(), C.c_float()
            require(r._sdl.SDL_GetTextureSize(r._texture, C.byref(tw), C.byref(th)), "Texture size query")
            require((tw.value, th.value) == (32, 32), "Unexpected scaled texture size")
            red, black = probe.samples
            require(115 <= red[0] <= 140 and red[1:] == (0, 0) and black == (0, 0, 0),
                    f"Alpha was lost or blended incorrectly: {probe.samples}")
            print(f"{fit}: bounded alpha PNG and black output passed")
            event = native.Event()
            event.key.type, event.key.scancode = native.SDL_EVENT_KEY_DOWN, native.SDL_SCANCODE_ESCAPE
            require(r._sdl.SDL_PushEvent(C.byref(event)), "Could not push Escape")
            require(any(r.wait_event(0) == RendererEvent.QUIT for _ in range(100)),
                    "Escape event not recognized")
        finally:
            if probe:
                probe.close()
            r.shutdown()
            r.shutdown()


def verify_rotation(directory):
    # Distinct quadrants let the native software renderer demonstrate orientation.
    colors = ((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0))
    image = directory / "quadrants.png"
    png(image, 80, 120,
        lambda x, y: (*colors[(2 if y >= 60 else 0) + (1 if x >= 40 else 0)], 255))
    for rotation, expected in ((90, (colors[2], colors[0], colors[3], colors[1])),
                               (270, (colors[1], colors[3], colors[0], colors[2]))):
        r = SDL3Renderer(fullscreen=True, rotation=rotation, fit="cover")
        probe = None
        try:
            r.initialize()
            require(r._output_size()[0] > r._output_size()[1], "Rotation test requires landscape dummy output")
            probe = PixelProbe(r)
            probe.points = [(0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)]
            r.present_image(image)
            require(tuple(probe.samples) == expected, f"Rotation {rotation}: {probe.samples} != {expected}")
            print(f"Rotation {rotation}: native quadrant checks passed")
        finally:
            if probe:
                probe.close()
            r.shutdown()


def main():
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_RENDER_DRIVER"] = "software"
    logging.basicConfig(level=logging.INFO)
    with TemporaryDirectory(prefix="art-mirror-sdl3-") as directory:
        verify_windowed(Path(directory))
        verify_rotation(Path(directory))
    print("SDL3 gallery native smoke test passed (dummy/software).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
