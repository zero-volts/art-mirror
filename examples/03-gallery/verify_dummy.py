"""Optional native smoke checks for T03.7/T04; use only SDL dummy (no display)."""

import ctypes
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import zlib
from unittest.mock import patch

from art_mirror.__main__ import main as gallery_main
from art_mirror.renderers.sdl_renderer import SDLRenderer
from art_mirror.renderer import InvalidImageError


FIXTURES = Path(__file__).resolve().parents[1] / "01-pysdl2" / "fixtures"


def verify_composition(sdl):
    """Run the actual CLI, with real SDL loads and a synthetic ESC."""
    original = SDLRenderer.present_image
    shown, invalid = [], []

    def present(renderer, path):
        try:
            original(renderer, path)
        except InvalidImageError:
            invalid.append(path.name)
            raise
        shown.append(path.name)
        if len(shown) == 3:
            event = sdl.SDL_Event()
            event.type = sdl.SDL_KEYDOWN
            event.key.keysym.sym = sdl.SDLK_ESCAPE
            assert sdl.SDL_PushEvent(ctypes.byref(event)) == 1

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        images = root / "images"
        images.mkdir()
        for name in ("landscape.jpg", "portrait.png"):
            shutil.copyfile(FIXTURES / name, images / name)
        (images / "invalid.jpg").write_bytes(b"not an image")
        config = root / "config.json"
        config.write_text(json.dumps({"images_directory": "images", "interval_seconds": 0.02}),
                          encoding="utf-8")
        with patch.object(SDLRenderer, "present_image", present):
            assert gallery_main(["--config", str(config), "--windowed"]) == 0

    assert len(shown) == 3 and shown[0] != shown[1] and shown[1] != shown[2], shown
    assert invalid == ["invalid.jpg"], invalid
    print(f"Native CLI: {shown}; invalid skipped once; synthetic ESC closed cleanly.")


def verify_rotation(sdl):
    """Sample the software renderer before present; not an HDMI/visual test."""
    actual_present = sdl.SDL_RenderPresent
    results = {}
    for rotation in (90, 270):
        def read(native):
            w, h = ctypes.c_int(), ctypes.c_int()
            assert sdl.SDL_GetRendererOutputSize(native, ctypes.byref(w), ctypes.byref(h)) == 0
            assert w.value > h.value
            # Paired coordinates symmetric under a 180-degree rotation.
            xs = [0, w.value//4, w.value//2-1, w.value-w.value//2,
                  w.value-1-w.value//4, w.value-1]
            ys = [0, h.value//4, h.value//2-1, h.value-h.value//2,
                  h.value-1-h.value//4, h.value-1]
            rows = []
            for y in ys:
                row = []
                for x in xs:
                    rect = sdl.SDL_Rect(x, y, 1, 1)
                    pixel = (ctypes.c_ubyte * 4)()
                    assert sdl.SDL_RenderReadPixels(
                        native, ctypes.byref(rect), sdl.SDL_PIXELFORMAT_RGBA32, pixel, 4) == 0
                    row.append(tuple(pixel))
                rows.append(row)
            results[rotation] = rows
            actual_present(native)

        renderer = SDLRenderer(rotation=rotation)
        with patch.object(sdl, "SDL_RenderPresent", side_effect=read):
            try:
                renderer.initialize()
                renderer.present_image(FIXTURES / "portrait.png")
            finally:
                renderer.shutdown()

    # The reference fixture has a colored perimeter and asymmetric markings.
    assert len(set(pixel for row in results[90] for pixel in row)) > 1
    assert results[90] != results[270]
    assert results[90] == [row[::-1] for row in results[270][::-1]]
    for rows in results.values():
        assert all(any(pixel[:3]) for row in rows for pixel in row)
    print("Native rotation: 36 samples per angle, 90°/270° opposite and nonblack.")


def verify_texture_limits_and_contain(sdl):
    """Exercise real SDL scaling with an emulated Pi texture limit."""
    from sdl2 import sdlimage

    actual_info = sdl.SDL_GetRendererInfo

    def limited_info(native, info):
        result = actual_info(native, info)
        if result == 0:
            info._obj.max_texture_width = info._obj.max_texture_height = 2048
        return result

    def png_chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    with tempfile.TemporaryDirectory() as directory, patch.object(
            sdl, "SDL_GetRendererInfo", side_effect=limited_info):
        root = Path(directory)
        renderer = SDLRenderer(fullscreen=False, fit="contain")
        try:
            renderer.initialize()
            width, height = 1920, 2644
            # Generate the test images at runtime; no personal files or extra dependencies.
            for extension, pixel_format, depth in (
                    ("jpg", sdl.SDL_PIXELFORMAT_RGB24, 24),
                    ("png", sdl.SDL_PIXELFORMAT_RGBA32, 32)):
                path = root / f"large.{extension}"
                surface = sdl.SDL_CreateRGBSurfaceWithFormat(0, width, height, depth, pixel_format)
                assert surface
                try:
                    fmt = surface.contents.format
                    red = sdl.SDL_MapRGBA(fmt, 255, 0, 0, 255)
                    assert sdl.SDL_FillRect(surface, None, red) == 0
                    if extension == "png":
                        transparent = sdl.SDL_MapRGBA(fmt, 255, 0, 0, 0)
                        edge = sdl.SDL_Rect(0, 0, 500, height)
                        assert sdl.SDL_FillRect(surface, ctypes.byref(edge), transparent) == 0
                        assert sdlimage.IMG_SavePNG(surface, os.fsencode(path)) == 0
                    else:
                        assert sdlimage.IMG_SaveJPG(surface, os.fsencode(path), 85) == 0
                finally:
                    sdl.SDL_FreeSurface(surface)

            # Indexed PNG with a transparent palette entry exercises conversion.
            header = struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0)
            row = b"\0" + bytes(500) + bytes([1]) * (width - 500)
            (root / "indexed.png").write_bytes(
                b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header)
                + png_chunk(b"PLTE", bytes([255, 0, 0, 255, 0, 0]))
                + png_chunk(b"tRNS", bytes([0, 255]))
                + png_chunk(b"IDAT", zlib.compress(row * height))
                + png_chunk(b"IEND", b""))

            actual_present = sdl.SDL_RenderPresent
            for name in ("large.jpg", "large.png", "indexed.png"):
                path = root / name
                original = path.read_bytes()

                def check(native):
                    # A 450x800 window must show black top/bottom margins; PNG
                    # transparency at the left edge must survive conversion/scaling.
                    for x, y, black in ((225, 30, True), (225, 770, True),
                                        (30, 400, name.endswith(".png")),
                                        (225, 400, False), (440, 400, False)):
                        rect = sdl.SDL_Rect(x, y, 1, 1)
                        pixel = (ctypes.c_ubyte * 4)()
                        assert sdl.SDL_RenderReadPixels(
                            native, ctypes.byref(rect), sdl.SDL_PIXELFORMAT_RGBA32, pixel, 4) == 0
                        if black:
                            assert max(pixel[:3]) < 5, (name, x, y, tuple(pixel))
                        else:
                            assert pixel[0] > 240 and max(pixel[1:3]) < 15, (name, x, y, tuple(pixel))
                    actual_present(native)

                with patch.object(sdl, "SDL_RenderPresent", side_effect=check):
                    renderer.present_image(path)
                w, h = ctypes.c_int(), ctypes.c_int()
                assert sdl.SDL_QueryTexture(renderer._texture, None, None,
                                            ctypes.byref(w), ctypes.byref(h)) == 0
                assert (w.value, h.value) == (1487, 2048)
                assert path.read_bytes() == original
                print(f"Native texture limit: {name} 1920x2644 -> {w.value}x{h.value}; "
                      "contain margins, transparency where applicable, original unchanged.")
        finally:
            renderer.shutdown()


def verify_adaptive_fit(sdl):
    """Verify cover and contain pixels with the same auto renderer."""
    from sdl2 import sdlimage

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        renderer = SDLRenderer(fullscreen=False, fit="auto", auto_crop_limit_percent=40)
        actual_present = sdl.SDL_RenderPresent
        try:
            renderer.initialize()
            for width, height, expected_margin in ((600, 800, False), (640, 640, True),
                                                   (750, 800, False)):
                path = root / f"{width}x{height}.png"
                surface = sdl.SDL_CreateRGBSurfaceWithFormat(
                    0, width, height, 32, sdl.SDL_PIXELFORMAT_RGBA32)
                assert surface
                try:
                    red = sdl.SDL_MapRGBA(surface.contents.format, 255, 0, 0, 255)
                    assert sdl.SDL_FillRect(surface, None, red) == 0
                    assert sdlimage.IMG_SavePNG(surface, os.fsencode(path)) == 0
                finally:
                    sdl.SDL_FreeSurface(surface)

                def check(native):
                    # The square must have top/bottom margins; the other
                    # two images (25% and exactly 40% crop) must fill the output.
                    for x, y, black in ((225, 0, expected_margin), (225, 400, False),
                                        (225, 799, expected_margin)):
                        rect = sdl.SDL_Rect(x, y, 1, 1)
                        pixel = (ctypes.c_ubyte * 4)()
                        assert sdl.SDL_RenderReadPixels(
                            native, ctypes.byref(rect), sdl.SDL_PIXELFORMAT_RGBA32, pixel, 4) == 0
                        assert tuple(pixel[:3]) == ((0, 0, 0) if black else (255, 0, 0)), (
                            width, height, x, y, tuple(pixel))
                    actual_present(native)

                with patch.object(sdl, "SDL_RenderPresent", side_effect=check):
                    renderer.present_image(path)
                print(f"Native auto fit: {width}x{height} -> "
                      f"{'contain' if expected_margin else 'cover'} at 40% limit.")
        finally:
            renderer.shutdown()


if __name__ == "__main__":
    if os.environ.get("SDL_VIDEODRIVER") != "dummy":
        raise SystemExit("Set SDL_VIDEODRIVER=dummy for this test.")
    import sdl2
    verify_composition(sdl2)
    verify_rotation(sdl2)
    verify_texture_limits_and_contain(sdl2)
    verify_adaptive_fit(sdl2)
