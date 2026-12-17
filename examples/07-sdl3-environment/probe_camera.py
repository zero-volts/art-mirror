"""SDL3 camera discovery and optional bounded capture without saving frames."""
import argparse
import ctypes as C
from dataclasses import dataclass
import math
import os
import resource
import sys
import time

from verify_sdl3 import bind, check, decode, load_library, version


SDL_INIT_CAMERA = 0x00010000
SDL_EVENT_CAMERA_DEVICE_REMOVED = 0x1401


class CameraSpec(C.Structure):
    _fields_ = [
        ("format", C.c_uint32), ("colorspace", C.c_uint32),
        ("width", C.c_int), ("height", C.c_int),
        ("framerate_numerator", C.c_int), ("framerate_denominator", C.c_int),
    ]


@dataclass(frozen=True)
class CameraInfo:
    instance_id: int
    name: str
    formats: tuple


def configure_camera_api(sdl):
    ptr = C.c_void_p
    count_ptr = C.POINTER(C.c_int)
    spec_ptr = C.POINTER(CameraSpec)
    for name, result, arguments in (
        ("SDL_GetVersion", C.c_int, ()),
        ("SDL_GetError", C.c_char_p, ()),
        ("SDL_Init", C.c_bool, (C.c_uint32,)),
        ("SDL_Quit", None, ()),
        ("SDL_free", None, (ptr,)),
        ("SDL_GetCurrentCameraDriver", C.c_char_p, ()),
        ("SDL_GetCameras", C.POINTER(C.c_uint32), (count_ptr,)),
        ("SDL_GetCameraName", C.c_char_p, (C.c_uint32,)),
        ("SDL_GetCameraSupportedFormats", C.POINTER(spec_ptr), (C.c_uint32, count_ptr)),
        ("SDL_GetPixelFormatName", C.c_char_p, (C.c_uint32,)),
        ("SDL_OpenCamera", ptr, (C.c_uint32, spec_ptr)),
        ("SDL_GetCameraPermissionState", C.c_int, (ptr,)),
        ("SDL_GetCameraFormat", C.c_bool, (ptr, spec_ptr)),
        ("SDL_AcquireCameraFrame", ptr, (ptr, C.POINTER(C.c_uint64))),
        ("SDL_ReleaseCameraFrame", None, (ptr, ptr)),
        ("SDL_CloseCamera", None, (ptr,)),
        ("SDL_PumpEvents", None, ()),
        ("SDL_HasEvent", C.c_bool, (C.c_uint32,)),
    ):
        bind(sdl, name, result, *arguments)


def list_cameras(sdl):
    """Copy device and format data before freeing SDL's allocated lists."""
    count = C.c_int()
    ids = check(sdl, sdl.SDL_GetCameras(C.byref(count)), "SDL_GetCameras")
    try:
        devices = [ids[n] for n in range(count.value)]
    finally:
        sdl.SDL_free(ids)

    cameras = []
    for instance_id in devices:
        name = decode(sdl.SDL_GetCameraName(instance_id))
        format_count = C.c_int()
        specs = sdl.SDL_GetCameraSupportedFormats(instance_id, C.byref(format_count))
        if not specs:
            print(f"Warning: {name}: SDL_GetCameraSupportedFormats: "
                  f"{decode(sdl.SDL_GetError())}", file=sys.stderr)
            formats = ()
        else:
            try:
                formats = tuple(CameraSpec.from_buffer_copy(specs[i].contents)
                                for i in range(format_count.value))
            finally:
                sdl.SDL_free(specs)
        cameras.append(CameraInfo(instance_id, name, formats))
    return cameras


def describe(sdl, spec):
    numerator, denominator = spec.framerate_numerator, spec.framerate_denominator
    rate = (f"{numerator / denominator:g} FPS ({numerator}/{denominator})"
            if denominator > 0 and numerator > 0 else "unspecified FPS")
    return (f"{spec.width}x{spec.height} "
            f"{decode(sdl.SDL_GetPixelFormatName(spec.format))} {rate}")


def check_removal(sdl):
    # Do not mistake SDL's fallback blank frames after a disconnect for valid video.
    sdl.SDL_PumpEvents()
    if sdl.SDL_HasEvent(SDL_EVENT_CAMERA_DEVICE_REMOVED):
        raise RuntimeError("A camera was removed during the test; no successful result claimed.")


def wait_permission(sdl, camera):
    deadline = time.monotonic() + 10
    while True:
        check_removal(sdl)
        state = sdl.SDL_GetCameraPermissionState(camera)
        if state > 0:
            return
        if state < 0:
            raise RuntimeError("Camera permission denied.")
        if time.monotonic() >= deadline:
            raise RuntimeError("Camera permission was not granted within 10 seconds.")
        time.sleep(0.05)


def peak_rss_mib():
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # ru_maxrss is bytes on macOS and KiB on Linux.
    return rss / (1024 * 1024 if sys.platform == "darwin" else 1024)


def capture(sdl, device, spec, duration):
    """Count returned surfaces without copying, decoding externally or storing data."""
    print(f"Opening: {device.name}; requested: {describe(sdl, spec)}", flush=True)
    camera = check(sdl, sdl.SDL_OpenCamera(device.instance_id, C.byref(spec)), "SDL_OpenCamera")
    try:
        wait_permission(sdl, camera)
        actual = CameraSpec()
        check(sdl, sdl.SDL_GetCameraFormat(camera, C.byref(actual)), "SDL_GetCameraFormat")
        print(f"Negotiated: {describe(sdl, actual)}", flush=True)

        count = 0
        first_delay = None
        first_timestamp = last_timestamp = 0
        first_capture_time = last_capture_time = None
        wall_start, cpu_start = time.monotonic(), time.process_time()
        while time.monotonic() - wall_start < duration:
            check_removal(sdl)
            timestamp = C.c_uint64()
            surface = sdl.SDL_AcquireCameraFrame(camera, C.byref(timestamp))
            if not surface:
                time.sleep(0.005)
                continue
            try:
                now = time.monotonic()
                if first_capture_time is None:
                    first_capture_time = now
                    first_delay = now - wall_start
                    first_timestamp = timestamp.value
                last_capture_time = now
                last_timestamp = timestamp.value
                count += 1
            finally:
                sdl.SDL_ReleaseCameraFrame(camera, surface)
        check_removal(sdl)
        elapsed = time.monotonic() - wall_start
        cpu = time.process_time() - cpu_start
        if count == 0:
            raise RuntimeError("No frame returned during the capture window.")
        observed_fps = (
            (count - 1) / (last_capture_time - first_capture_time)
            if count > 1 and last_capture_time > first_capture_time else 0.0)
        timestamp_span = (last_timestamp - first_timestamp) / 1e9 if last_timestamp >= first_timestamp else 0
        print("\n=== Capture-only summary ===")
        print(f"driver={decode(sdl.SDL_GetCurrentCameraDriver())}")
        print(f"frames={count} elapsed={elapsed:.3f}s mean_fps={count / elapsed:.2f}")
        print(f"first_frame_delay={first_delay * 1000:.1f} ms "
              f"delivery_fps={observed_fps:.2f} camera_timestamp_span={timestamp_span:.3f}s")
        print(f"capture_window_cpu_percent_one_core={100 * cpu / elapsed:.2f} "
              f"process_peak_RSS={peak_rss_mib():.2f} MiB")
        print("Frame acquisition completed; no pixel data saved or displayed.")
    finally:
        sdl.SDL_CloseCamera(camera)


def bounded_seconds(value):
    try:
        seconds = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Expected a duration in seconds") from error
    if not math.isfinite(seconds) or not 0 < seconds <= 60:
        raise argparse.ArgumentTypeError("Duration must be greater than 0 and at most 60 seconds")
    return seconds


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdl-library", help="Explicit SDL3 shared library path")
    parser.add_argument("--camera", type=int, help="Camera index from the current listing")
    parser.add_argument("--format", type=int, dest="format_index", help="Format index for the selected camera")
    parser.add_argument("--duration", type=bounded_seconds, default=10.0, help="Capture window in seconds (default: 10)")
    args = parser.parse_args(argv)
    if (args.camera is None) != (args.format_index is None):
        parser.error("Provide both --camera and --format for capture, or neither to list only")
    if args.camera is not None and min(args.camera, args.format_index) < 0:
        parser.error("Indices must be non-negative")

    try:
        sdl = load_library("SDL3", args.sdl_library)
        configure_camera_api(sdl)
        runtime_version = sdl.SDL_GetVersion()
        if runtime_version < 3002000:
            raise RuntimeError("SDL 3.2 or later required")
        print(f"Python={sys.version.split()[0]} SDL={version(runtime_version)} "
              f"requested_driver={os.environ.get('SDL_CAMERA_DRIVER', 'automatic')}", flush=True)
        check(sdl, sdl.SDL_Init(SDL_INIT_CAMERA), "SDL_Init(camera)")
        try:
            print(f"camera_driver={decode(sdl.SDL_GetCurrentCameraDriver())}", flush=True)
            cameras = list_cameras(sdl)
            print(f"camera_count={len(cameras)}", flush=True)
            for index, device in enumerate(cameras):
                print(f"[{index}] {device.name} (instance_id={device.instance_id})")
                for n, spec in enumerate(device.formats):
                    print(f"  [{n}] {describe(sdl, spec)}")
            if args.camera is None:
                print("Discovery only: no camera opened.", flush=True)
                return 0
            if args.camera >= len(cameras):
                raise RuntimeError("Camera index out of range. Run discovery again.")
            device = cameras[args.camera]
            if args.format_index >= len(device.formats):
                raise RuntimeError("Format index out of range. Run discovery again.")
            capture(sdl, device, device.formats[args.format_index], args.duration)
            return 0
        finally:
            sdl.SDL_Quit()
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except (OSError, AttributeError, RuntimeError, ValueError) as error:
        print(f"Camera probe failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
