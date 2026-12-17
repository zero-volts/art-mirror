"""Exercise the production SDL3Capture adapter without rendering or recording."""

import argparse
import ctypes as C
import logging
import math
from pathlib import Path
import resource
import sys
import time

from art_mirror.capture import CaptureError
from art_mirror.captures import sdl3_camera_native as native
from art_mirror.captures.profiles import CameraMode, CameraProfile, rank_modes
from art_mirror.captures.sdl3_capture import SDL3Capture
from art_mirror.sdl3_common import Surface, bind, version


def duration(value):
    seconds = float(value)
    if not math.isfinite(seconds) or not 0 < seconds <= 120:
        raise argparse.ArgumentTypeError("Duration must be greater than 0 and at most 120 seconds")
    return seconds


def list_devices(profile):
    sdl, image = native.load_libraries()
    print(f"SDL={version(sdl.SDL_GetVersion())} SDL_image={version(image.IMG_Version())}")
    native.check(sdl, sdl.SDL_InitSubSystem(native.SDL_INIT_CAMERA), "SDL_InitSubSystem(camera)")
    try:
        devices = native.discover(sdl)
        print(f"Camera count: {len(devices)}")
        for index, device in enumerate(devices):
            print(f"[{index}] {device.name}: {len(device.modes)} advertised modes")
            if device.format_error:
                print(f"  {device.format_error}")
            eligible = rank_modes(device.modes, profile)
            for mode in device.modes:
                print(f"  {mode}" + (" [eligible]" if mode in eligible else ""))
            print(f"  Preferred: {eligible[0] if eligible else 'None'}")
    finally:
        sdl.SDL_QuitSubSystem(native.SDL_INIT_CAMERA)


def synthetic():
    """Real native conversion and copy with synthetic data; no camera access."""
    sdl, image = native.load_libraries()
    print(f"SDL={version(sdl.SDL_GetVersion())} SDL_image={version(image.IMG_Version())}")
    ptr = C.c_void_p
    bind(sdl, "SDL_CreateSurfaceFrom", ptr, C.c_int, C.c_int, C.c_uint32, ptr, C.c_int)
    capture = SDL3Capture()
    capture._sdl, capture._image = sdl, image
    width, height = 320, 240
    raw = C.create_string_buffer(bytes([40, 128, 220, 128]) * (width * height // 2))
    surface = native.check(sdl, sdl.SDL_CreateSurfaceFrom(width, height, native.SDL_PIXELFORMAT_YUY2,
                           raw, width * 2), "SDL_CreateSurfaceFrom(YUY2)")
    try:
        capture.effective_mode = CameraMode(width, height, "YUY2", 15, 1)
        frame = capture._normalize(surface, time.monotonic_ns())
    finally:
        sdl.SDL_DestroySurface(surface)
    C.memset(raw, 0, C.sizeof(raw))
    if not (frame.pixels[0] < frame.pixels[4] and frame.pixels[3] == frame.pixels[7] == 255):
        raise CaptureError("Synthetic YUY2 pixel check failed")
    print(f"YUY2: owned RGBA32 {frame.width}x{frame.height}, pitch={frame.pitch}, pixel check passed")

    # The fixture is synthetic, not a real camera image.
    fixture = Path(__file__).resolve().parents[1] / "01-pysdl2" / "fixtures" / "landscape.jpg"
    jpeg = fixture.read_bytes()
    data = C.create_string_buffer(jpeg)
    mjpg = Surface(0, native.SDL_PIXELFORMAT_MJPG, 1600, 900, len(jpeg), C.addressof(data))
    capture.effective_mode = CameraMode(1600, 900, "MJPG", 15, 1)
    frame = capture._normalize(C.byref(mjpg), time.monotonic_ns())
    C.memset(data, 0, C.sizeof(data))
    offset = (frame.height // 2) * frame.pitch + (frame.width // 2) * 4
    if not any(frame.pixels[offset:offset + 3]) or frame.pixels[offset + 3] != 255:
        raise CaptureError("Synthetic MJPG pixel check failed")
    print(f"MJPG: owned RGBA32 {frame.width}x{frame.height}, pitch={frame.pitch}, pixel check passed")
    print("Native synthetic conversion passed; no camera opened.")


def measure(args, profile):
    capture = SDL3Capture(profile, args.camera)
    try:
        capture.initialize()
        print(f"Selected: {capture.selected_mode}\nEffective: {capture.effective_mode}", flush=True)
        count = size = 0
        conversion = copy = 0.0
        first = None
        start, cpu_start = time.monotonic(), time.process_time()
        last = start
        next_progress = start + 5
        interrupted = False
        print(f"Capturing for {args.duration:g} seconds; no video window will open.", flush=True)
        try:
            while time.monotonic() - start < args.duration:
                frame = capture.read_frame()
                now = time.monotonic()
                if frame is None:
                    if now - last >= 3:
                        raise CaptureError("No frame received for three seconds")
                    time.sleep(0.005)
                else:
                    if first is None:
                        first = now
                        print(f"First frame: {frame.width}x{frame.height} {frame.pixel_format.value} "
                              f"pitch={frame.pitch}", flush=True)
                    last = now
                    count += 1
                    size += len(frame.pixels)
                    conversion += capture.last_conversion_ms
                    copy += capture.last_copy_ms
                    del frame
                if now >= next_progress:
                    print(f"Progress: elapsed={now - start:.1f}s frames={count} "
                          f"mean_fps={count / (now - start):.2f}", flush=True)
                    next_progress = now + 5
        except KeyboardInterrupt:
            interrupted = True
        elapsed, cpu = time.monotonic() - start, time.process_time() - cpu_start
        if count == 0:
            if interrupted:
                print("Interrupted before any frame was acquired.", flush=True)
                raise KeyboardInterrupt
            raise CaptureError("No frames received during measurement")
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 ** 2 if sys.platform == "darwin" else 1024)
        print("\n=== SDL3Capture summary ===")
        print(f"reason={'interrupted' if interrupted else 'duration_reached'}")
        print(f"frames={count} elapsed={elapsed:.3f}s mean_fps={count / elapsed:.2f}")
        if count > 1 and last > first:
            print(f"delivery_fps={(count - 1) / (last - first):.2f}")
        print(f"first_frame_delay_ms={(first - start) * 1000:.1f}")
        print(f"mean_conversion_ms={conversion / count:.3f} mean_owned_copy_ms={copy / count:.3f}")
        print(f"owned_payload_mib_per_second={size / elapsed / 1024**2:.2f}")
        print(f"cpu_percent_one_core={100 * cpu / elapsed:.2f} peak_RSS_mib={peak:.2f}")
        print("No frames displayed, saved or transmitted.", flush=True)
        if interrupted:
            raise KeyboardInterrupt
    finally:
        capture.shutdown()
        print("Capture shutdown completed.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="List modes without opening a camera")
    group.add_argument("--self-test", action="store_true", help="Convert synthetic frames without a camera")
    parser.add_argument("--camera", type=int, default=0, help="Current enumeration index")
    parser.add_argument("--profile", choices=[p.value for p in CameraProfile], default="auto")
    parser.add_argument("--duration", type=duration, default=10.0)
    args = parser.parse_args()
    if args.camera < 0:
        parser.error("Camera index must be nonnegative")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        profile = CameraProfile(args.profile)
        if args.self_test:
            synthetic()
        elif args.list:
            list_devices(profile)
        else:
            measure(args, profile)
        return 0
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except (CaptureError, OSError, ValueError) as error:
        print(f"Capture diagnostic failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
