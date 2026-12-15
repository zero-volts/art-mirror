"""Optional native smoke checks for T03.7; use only SDL dummy (no display)."""

import ctypes
import json
import os
from pathlib import Path
import shutil
import tempfile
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


if __name__ == "__main__":
    if os.environ.get("SDL_VIDEODRIVER") != "dummy":
        raise SystemExit("Set SDL_VIDEODRIVER=dummy for this test.")
    import sdl2
    verify_composition(sdl2)
    verify_rotation(sdl2)
