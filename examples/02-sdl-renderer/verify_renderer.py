"""T03.6 smoke test for the production adapter (not the application CLI)."""

import argparse
import logging
import math
from pathlib import Path
import tempfile
import time

from art_mirror.renderer import InvalidImageError, RendererError, RendererEvent
from art_mirror.renderers.sdl_renderer import SDLRenderer


def wait_for_quit(renderer, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        remaining = max(0, deadline - time.monotonic())
        if renderer.wait_event(min(250, math.ceil(remaining * 1000))) == RendererEvent.QUIT:
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fullscreen", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    fixtures = Path(__file__).resolve().parents[1] / "01-pysdl2" / "fixtures"
    renderer = SDLRenderer(fullscreen=args.fullscreen)

    try:
        renderer.initialize()
        renderer.present_image(fixtures / "landscape.jpg")
        print("1/4 JPEG presented (center cover).", flush=True)
        if wait_for_quit(renderer, 3):
            return 0

        with tempfile.TemporaryDirectory() as directory:
            bad = Path(directory) / "invalid.jpg"
            bad.write_bytes(b"not an image")
            try:
                renderer.present_image(bad)
            except InvalidImageError as error:
                print(f"2/4 Expected invalid image: {error}", flush=True)
                print("    The previous JPEG should remain visible.", flush=True)
            else:
                raise RendererError("Expected InvalidImageError on invalid.jpg")
            if wait_for_quit(renderer, 2):
                return 0

        renderer.present_image(fixtures / "portrait.png")
        print("3/4 PNG presented.", flush=True)
        if wait_for_quit(renderer, 3):
            return 0

        renderer.present_black()
        print("4/4 Black presented.", flush=True)
        wait_for_quit(renderer, 1)
        print("Smoke test completed.", flush=True)
        return 0
    except (RendererError, InvalidImageError) as error:
        logging.error("Smoke test failed: %s", error)
        return 1
    except KeyboardInterrupt:
        return 130
    finally:
        renderer.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
