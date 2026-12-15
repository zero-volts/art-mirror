"""Spike T02: use SDL2 textures to present local JPEG/PNG images."""
import argparse
import ctypes
import math
import os
from pathlib import Path
import resource
import sys
import time


def cover_rect(width, height, target_width, target_height):
    """Centered source crop (integer pixels), no oversized intermediate image."""
    if min(width, height, target_width, target_height) <= 0:
        raise ValueError("Image and output dimensions must be positive")
    if width * target_height > height * target_width:
        crop_width = max(1, height * target_width // target_height)
        return ((width - crop_width) // 2, 0, crop_width, height)
    crop_height = max(1, width * target_height // target_width)
    return (0, (height - crop_height) // 2, width, crop_height)


def peak_rss_mib():
    # ru_maxrss is bytes on macOS and KiB on Linux.
    factor = 1024 ** 2 if sys.platform == "darwin" else 1024
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / factor


def current_rss_mib():
    # Linux only: process RSS, not total memory used by the display/GPU.
    if sys.platform.startswith("linux"):
        with open("/proc/self/status", encoding="utf-8") as status:
            for line in status:
                if line.startswith("VmRSS:"):
                    return f"{int(line.split()[1]) / 1024:.1f} MiB"
    return "n/a (use peak RSS or ps on macOS)"


def positive_seconds(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("Expected finite positive seconds")
    return number


def main():
    fixtures = Path(__file__).resolve().parent / "fixtures"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="*", type=Path,
                        help="Local files; defaults to the two test fixtures")
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--interval", type=positive_seconds, default=5)
    parser.add_argument("--duration", type=positive_seconds, default=None,
                        help="Exit automatically after N seconds (default: ESC)")
    args = parser.parse_args()
    paths = args.images or [fixtures / "landscape.jpg", fixtures / "portrait.png"]

    # Lazy imports: pure geometry and --help work even without SDL.
    import sdl2 as sdl
    import sdl2.sdlimage as img

    def check(result, operation):
        if result < 0:
            raise RuntimeError(f"{operation}: {sdl.SDL_GetError().decode(errors='replace')}")

    def require_pointer(pointer, operation):
        if not pointer:
            raise RuntimeError(f"{operation}: {sdl.SDL_GetError().decode(errors='replace')}")
        return pointer

    window = renderer = texture = None
    image_initialized = False
    cpu_start = time.process_time()
    start = time.monotonic()
    try:
        check(sdl.SDL_Init(sdl.SDL_INIT_VIDEO), "SDL_Init")
        image_initialized = True
        formats = img.IMG_INIT_JPG | img.IMG_INIT_PNG
        if img.IMG_Init(formats) & formats != formats:
            raise RuntimeError(f"JPEG/PNG codecs unavailable: {sdl.SDL_GetError()!r}")

        flags = sdl.SDL_WINDOW_FULLSCREEN_DESKTOP if args.fullscreen else sdl.SDL_WINDOW_RESIZABLE
        window = require_pointer(sdl.SDL_CreateWindow(
            b"Art Mirror - SDL2 spike", sdl.SDL_WINDOWPOS_CENTERED,
            sdl.SDL_WINDOWPOS_CENTERED, 450, 800, flags), "SDL_CreateWindow")
        sdl.SDL_SetHint(sdl.SDL_HINT_RENDER_SCALE_QUALITY, b"linear")
        renderer = require_pointer(sdl.SDL_CreateRenderer(window, -1, 0), "SDL_CreateRenderer")
        if args.fullscreen:
            sdl.SDL_ShowCursor(sdl.SDL_DISABLE)

        version = sdl.SDL_version()
        sdl.SDL_GetVersion(ctypes.byref(version))
        image_version = img.IMG_Linked_Version().contents
        info = sdl.SDL_RendererInfo()
        check(sdl.SDL_GetRendererInfo(renderer, ctypes.byref(info)), "SDL_GetRendererInfo")
        print(f"PID={os.getpid()} Python={sys.version.split()[0]} PySDL2={sdl.__version__}")
        print(f"SDL={version.major}.{version.minor}.{version.patch} "
              f"SDL_image={image_version.major}.{image_version.minor}.{image_version.patch}")
        print(f"video={sdl.SDL_GetCurrentVideoDriver().decode()} renderer={info.name.decode()} "
              f"accelerated={bool(info.flags & sdl.SDL_RENDERER_ACCELERATED)}", flush=True)

        def draw():
            iw, ih, ow, oh = [ctypes.c_int() for _ in range(4)]
            check(sdl.SDL_QueryTexture(texture, None, None, ctypes.byref(iw), ctypes.byref(ih)),
                  "SDL_QueryTexture")
            check(sdl.SDL_GetRendererOutputSize(renderer, ctypes.byref(ow), ctypes.byref(oh)),
                  "SDL_GetRendererOutputSize")
            crop = sdl.SDL_Rect(*cover_rect(iw.value, ih.value, ow.value, oh.value))
            check(sdl.SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255), "SDL_SetRenderDrawColor")
            check(sdl.SDL_RenderClear(renderer), "SDL_RenderClear")
            check(sdl.SDL_RenderCopy(renderer, texture, ctypes.byref(crop), None), "SDL_RenderCopy")
            sdl.SDL_RenderPresent(renderer)
            return f"{iw.value}x{ih.value} -> {ow.value}x{oh.value}"

        index = 0
        event = sdl.SDL_Event()
        until = time.monotonic() + args.duration if args.duration else math.inf
        while True:
            path = paths[index]
            load_start = time.perf_counter()
            next_texture = require_pointer(img.IMG_LoadTexture(renderer, os.fsencode(path)),
                                           f"IMG_LoadTexture({path})")
            # Keep old texture only until the next one loads successfully.
            if texture:
                sdl.SDL_DestroyTexture(texture)
            texture = next_texture
            dimensions = draw()
            elapsed_ms = (time.perf_counter() - load_start) * 1000
            print(f"{path.name}: {dimensions}; load+present={elapsed_ms:.1f} ms; "
                  f"RSS={current_rss_mib()}; peak={peak_rss_mib():.1f} MiB", flush=True)

            idle_start, idle_cpu = time.monotonic(), time.process_time()
            deadline = min(idle_start + args.interval, until) if len(paths) > 1 else until
            quit_requested = False
            while time.monotonic() < deadline:
                # Wait for events instead of redrawing identical frames at 60 FPS.
                wait_ms = max(1, min(250, math.ceil((deadline - time.monotonic()) * 1000))) if math.isfinite(deadline) else 250
                if sdl.SDL_WaitEventTimeout(ctypes.byref(event), wait_ms):
                    if event.type == sdl.SDL_QUIT or (
                        event.type == sdl.SDL_KEYDOWN and event.key.keysym.sym == sdl.SDLK_ESCAPE
                    ):
                        quit_requested = True
                        break
                    if event.type == sdl.SDL_WINDOWEVENT and event.window.event in (
                        sdl.SDL_WINDOWEVENT_EXPOSED, sdl.SDL_WINDOWEVENT_SIZE_CHANGED
                    ):
                        draw()

            idle_elapsed = time.monotonic() - idle_start
            if idle_elapsed > 0:
                cpu_percent = (time.process_time() - idle_cpu) / idle_elapsed * 100
                print(f"static={idle_elapsed:.2f} s; CPU={cpu_percent:.2f}% of one core; "
                      f"RSS={current_rss_mib()}", flush=True)
            if quit_requested or time.monotonic() >= until:
                break
            index = (index + 1) % len(paths)

    finally:
        if texture:
            sdl.SDL_DestroyTexture(texture)
        if renderer:
            sdl.SDL_DestroyRenderer(renderer)
        if window:
            sdl.SDL_DestroyWindow(window)
        if image_initialized:
            img.IMG_Quit()
        sdl.SDL_Quit()
        print(f"total={time.monotonic() - start:.2f} s; "
              f"CPU time={time.process_time() - cpu_start:.3f} s; "
              f"peak RSS={peak_rss_mib():.1f} MiB", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (ImportError, RuntimeError, OSError) as error:
        print(f"Spike error: {error}", file=sys.stderr)
        sys.exit(1)
