"""Independent SDL3 runtime, image loader and rendering smoke test.

Uses only ctypes and native SDL3 libraries; never initializes the camera subsystem.
"""
import argparse
import ctypes as C
from ctypes.util import find_library
import os
from pathlib import Path
import sys
import time

from art_mirror.geometry import contain_rect


PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = PROJECT_ROOT / "examples" / "01-pysdl2" / "fixtures"
SDL_INIT_VIDEO = 0x20
SDL_WINDOW_HIDDEN = 0x8
SDL_EVENT_QUIT = 0x100


class FRect(C.Structure):
    _fields_ = [("x", C.c_float), ("y", C.c_float),
                ("w", C.c_float), ("h", C.c_float)]


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = list(arguments)
    return function


def load_library(name, explicit=None):
    if explicit:
        return C.CDLL(explicit)
    if sys.platform == "darwin":
        package = "sdl3_image" if name == "SDL3_image" else "sdl3"
        for prefix in ("/opt/homebrew", "/usr/local"):
            candidate = Path(prefix) / "opt" / package / "lib" / f"lib{name}.dylib"
            if candidate.is_file():
                return C.CDLL(str(candidate))
    resolved = find_library(name)
    if resolved:
        return C.CDLL(resolved)
    raise RuntimeError(f"Native {name} library not found; pass its path explicitly.")


def decode(value):
    return value.decode("utf-8", errors="replace") if value else "(unavailable)"


def version(value):
    return f"{value // 1000000}.{value // 1000 % 1000}.{value % 1000}"


def configure_sdl(sdl):
    ptr = C.c_void_p
    boolean = C.c_bool
    int_ptr = C.POINTER(C.c_int)
    byte_ptr = C.POINTER(C.c_uint8)
    for name, result, arguments in (
        ("SDL_GetVersion", C.c_int, ()),
        ("SDL_GetError", C.c_char_p, ()),
        ("SDL_GetNumCameraDrivers", C.c_int, ()),
        ("SDL_GetCameraDriver", C.c_char_p, (C.c_int,)),
        ("SDL_Init", boolean, (C.c_uint32,)),
        ("SDL_Quit", None, ()),
        ("SDL_GetCurrentVideoDriver", C.c_char_p, ()),
        ("SDL_CreateWindow", ptr, (C.c_char_p, C.c_int, C.c_int, C.c_uint64)),
        ("SDL_DestroyWindow", None, (ptr,)),
        ("SDL_CreateRenderer", ptr, (ptr, C.c_char_p)),
        ("SDL_DestroyRenderer", None, (ptr,)),
        ("SDL_GetRendererName", C.c_char_p, (ptr,)),
        ("SDL_GetRenderOutputSize", boolean, (ptr, int_ptr, int_ptr)),
        ("SDL_GetTextureSize", boolean, (ptr, C.POINTER(C.c_float), C.POINTER(C.c_float))),
        ("SDL_DestroyTexture", None, (ptr,)),
        ("SDL_SetRenderDrawColor", boolean, (ptr, C.c_uint8, C.c_uint8, C.c_uint8, C.c_uint8)),
        ("SDL_RenderClear", boolean, (ptr,)),
        ("SDL_RenderTexture", boolean, (ptr, ptr, C.POINTER(FRect), C.POINTER(FRect))),
        ("SDL_RenderReadPixels", ptr, (ptr, ptr)),
        ("SDL_ReadSurfacePixel", boolean, (ptr, C.c_int, C.c_int, byte_ptr, byte_ptr, byte_ptr, byte_ptr)),
        ("SDL_DestroySurface", None, (ptr,)),
        ("SDL_RenderPresent", boolean, (ptr,)),
        ("SDL_PumpEvents", None, ()),
        ("SDL_HasEvent", boolean, (C.c_uint32,)),
    ):
        bind(sdl, name, result, *arguments)


def check(sdl, result, operation):
    """SDL3 reports true for success; pointer operations must be non-null."""
    if not result:
        raise RuntimeError(f"{operation}: {decode(sdl.SDL_GetError())}")
    return result


def verify_image(sdl, image, renderer, path):
    texture = check(sdl, image.IMG_LoadTexture(renderer, os.fsencode(path)),
                    f"IMG_LoadTexture({path.name})")
    try:
        w, h = C.c_float(), C.c_float()
        check(sdl, sdl.SDL_GetTextureSize(texture, C.byref(w), C.byref(h)), "SDL_GetTextureSize")
        output_w, output_h = C.c_int(), C.c_int()
        check(sdl, sdl.SDL_GetRenderOutputSize(renderer, C.byref(output_w), C.byref(output_h)),
              "SDL_GetRenderOutputSize")
        destination = contain_rect(int(w.value), int(h.value), output_w.value, output_h.value)
        dest = FRect(*destination)
        check(sdl, sdl.SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255), "SDL_SetRenderDrawColor")
        check(sdl, sdl.SDL_RenderClear(renderer), "SDL_RenderClear")
        check(sdl, sdl.SDL_RenderTexture(renderer, texture, None, C.byref(dest)), "SDL_RenderTexture")

        # Read back the real rendered frame before presentation.
        surface = check(sdl, sdl.SDL_RenderReadPixels(renderer, None), "SDL_RenderReadPixels")
        try:
            samples = []
            for fraction in (0.2, 0.5, 0.8):
                x = int(destination.x + fraction * destination.width)
                y = int(destination.y + fraction * destination.height)
                r, g, b, a = (C.c_uint8() for _ in range(4))
                check(sdl, sdl.SDL_ReadSurfacePixel(surface, x, y, C.byref(r), C.byref(g),
                                                   C.byref(b), C.byref(a)), "SDL_ReadSurfacePixel")
                samples.append((r.value, g.value, b.value))
            if not any(any(color) for color in samples):
                raise RuntimeError(f"{path.name}: all sampled image pixels are black")
        finally:
            sdl.SDL_DestroySurface(surface)
        check(sdl, sdl.SDL_RenderPresent(renderer), "SDL_RenderPresent")
        print(f"{path.name}: {int(w.value)}x{int(h.value)} -> "
              f"{output_w.value}x{output_h.value}; rendered pixel samples {samples}", flush=True)
    finally:
        sdl.SDL_DestroyTexture(texture)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdl-library", help="Explicit SDL3 shared library path")
    parser.add_argument("--image-library", help="Explicit SDL3_image shared library path")
    parser.add_argument("--visible", action="store_true",
                        help="Show a native window for about four seconds; default is off-screen dummy")
    args = parser.parse_args(argv)
    if not args.visible:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    try:
        sdl = load_library("SDL3", args.sdl_library)
        image = load_library("SDL3_image", args.image_library)
        configure_sdl(sdl)
        bind(image, "IMG_Version", C.c_int)
        bind(image, "IMG_LoadTexture", C.c_void_p, C.c_void_p, C.c_char_p)
        sdl_version, image_version = sdl.SDL_GetVersion(), image.IMG_Version()
        if sdl_version < 3002000 or image_version < 3002000:
            raise RuntimeError("SDL3 and SDL3_image 3.2 or later are required")
        print(f"Python={sys.version.split()[0]} SDL={version(sdl_version)} "
              f"SDL_image={version(image_version)}", flush=True)
        drivers = [decode(sdl.SDL_GetCameraDriver(i)) for i in range(sdl.SDL_GetNumCameraDrivers())]
        print(f"Compiled camera drivers (not activated): {', '.join(drivers) or '(none)'}", flush=True)
        check(sdl, sdl.SDL_Init(SDL_INIT_VIDEO), "SDL_Init")
        window = renderer = None
        try:
            window = check(sdl, sdl.SDL_CreateWindow(b"Art Mirror SDL3 spike", 450, 800,
                           0 if args.visible else SDL_WINDOW_HIDDEN), "SDL_CreateWindow")
            renderer = check(sdl, sdl.SDL_CreateRenderer(window, None if args.visible else b"software"),
                             "SDL_CreateRenderer")
            print(f"video={decode(sdl.SDL_GetCurrentVideoDriver())} "
                  f"renderer={decode(sdl.SDL_GetRendererName(renderer))}", flush=True)
            for path in (FIXTURES / "landscape.jpg", FIXTURES / "portrait.png"):
                verify_image(sdl, image, renderer, path)
                if args.visible:
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline:
                        sdl.SDL_PumpEvents()
                        if sdl.SDL_HasEvent(SDL_EVENT_QUIT):
                            print("Closed before full verification.")
                            return 1
                        time.sleep(0.05)
            print("SDL3 runtime and JPEG/PNG rendering smoke test passed.")
        finally:
            if renderer:
                sdl.SDL_DestroyRenderer(renderer)
            if window:
                sdl.SDL_DestroyWindow(window)
            sdl.SDL_Quit()
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, AttributeError, RuntimeError, ValueError) as error:
        print(f"SDL3 smoke test failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
