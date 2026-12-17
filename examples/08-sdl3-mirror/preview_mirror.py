"""Bounded SDL3 live mirror experiment; no recording or production changes."""
import argparse
import ctypes as C
import os
from pathlib import Path
import sys
import time

# Reuse the native API bindings and camera discovery of the previous experiment.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "07-sdl3-environment"))
from verify_sdl3 import (  # noqa: E402
    FIXTURES, FRect, SDL_INIT_VIDEO, SDL_WINDOW_HIDDEN, SDL_EVENT_QUIT,
    bind, check, configure_sdl, decode, load_library, version,
)
from probe_camera import (  # noqa: E402
    CameraSpec, SDL_INIT_CAMERA, SDL_EVENT_CAMERA_DEVICE_REMOVED,
    bounded_seconds, configure_camera_api, describe, list_cameras,
    peak_rss_mib, wait_permission,
)
from art_mirror.geometry import contain_rect, cover_rect, destination_rect, logical_size

SDL_WINDOW_FULLSCREEN = 1
SDL_TEXTUREACCESS_STREAMING = 1
SDL_FLIP_HORIZONTAL = 1
SDL_EVENT_WINDOW_CLOSE_REQUESTED = 0x210
SDL_EVENT_KEY_DOWN = 0x300
SDL_SCANCODE_ESCAPE = 41
SDL_PIXELFORMAT_YUY2 = 0x32595559
SDL_PIXELFORMAT_MJPG = 0x47504A4D
SDL_PIXELFORMAT_RGBA32 = 0x16762004 if sys.byteorder == "little" else 0x16462004


class Surface(C.Structure):
    """Public SDL 3.2 surface prefix; access only while its owner holds it."""
    _fields_ = [("flags", C.c_uint32), ("format", C.c_uint32),
                ("w", C.c_int), ("h", C.c_int), ("pitch", C.c_int),
                ("pixels", C.c_void_p)]


class DisplayMode(C.Structure):
    """Public SDL 3.2 display-mode structure; internal data stays SDL-owned."""
    _fields_ = [("display_id", C.c_uint32), ("format", C.c_uint32),
                ("w", C.c_int), ("h", C.c_int), ("pixel_density", C.c_float),
                ("refresh_rate", C.c_float), ("refresh_rate_numerator", C.c_int),
                ("refresh_rate_denominator", C.c_int), ("internal", C.c_void_p)]


class KeyboardEvent(C.Structure):
    _fields_ = [("type", C.c_uint32), ("reserved", C.c_uint32),
                ("timestamp", C.c_uint64), ("window_id", C.c_uint32),
                ("which", C.c_uint32), ("scancode", C.c_int)]


class Event(C.Union):
    _fields_ = [("type", C.c_uint32), ("key", KeyboardEvent),
                ("padding", C.c_uint64 * 16)]


def configure_preview(sdl, image):
    configure_sdl(sdl)
    configure_camera_api(sdl)
    ptr = C.c_void_p
    for name, result, arguments in (
        ("SDL_CreateTexture", ptr, (ptr, C.c_uint32, C.c_int, C.c_int, C.c_int)),
        ("SDL_UpdateTexture", C.c_bool, (ptr, ptr, ptr, C.c_int)),
        ("SDL_RenderTextureRotated", C.c_bool,
         (ptr, ptr, C.POINTER(FRect), C.POINTER(FRect), C.c_double, ptr, C.c_int)),
        ("SDL_ConvertSurface", ptr, (ptr, C.c_uint32)),
        ("SDL_CreateSurfaceFrom", ptr, (C.c_int, C.c_int, C.c_uint32, ptr, C.c_int)),
        ("SDL_IOFromConstMem", ptr, (ptr, C.c_size_t)),
        ("SDL_PollEvent", C.c_bool, (C.POINTER(Event),)),
        ("SDL_GetRenderVSync", C.c_bool, (ptr, C.POINTER(C.c_int))),
        ("SDL_GetPrimaryDisplay", C.c_uint32, ()),
        ("SDL_GetCurrentDisplayMode", C.POINTER(DisplayMode), (C.c_uint32,)),
        ("SDL_GetClosestFullscreenDisplayMode", C.c_bool,
         (C.c_uint32, C.c_int, C.c_int, C.c_float, C.c_bool, C.POINTER(DisplayMode))),
        ("SDL_SetWindowFullscreenMode", C.c_bool, (ptr, C.POINTER(DisplayMode))),
        ("SDL_SetWindowFullscreen", C.c_bool, (ptr, C.c_bool)),
        ("SDL_SyncWindow", C.c_bool, (ptr,)),
    ):
        bind(sdl, name, result, *arguments)
    bind(image, "IMG_Version", C.c_int)
    bind(image, "IMG_LoadTyped_IO", ptr, ptr, C.c_bool, C.c_char_p)


def create_preview_window(sdl, fullscreen, self_test=False):
    """Keep KMSDRM fullscreen at the detected display resolution, not 450x800."""
    title = b"Art Mirror SDL3 preview"
    if not fullscreen or decode(sdl.SDL_GetCurrentVideoDriver()).lower() != "kmsdrm":
        flags = SDL_WINDOW_HIDDEN if self_test else (SDL_WINDOW_FULLSCREEN if fullscreen else 0)
        return check(sdl, sdl.SDL_CreateWindow(title, 450, 800, flags), "SDL_CreateWindow"), None

    display_id = check(sdl, sdl.SDL_GetPrimaryDisplay(), "SDL_GetPrimaryDisplay")
    current = check(sdl, sdl.SDL_GetCurrentDisplayMode(display_id), "SDL_GetCurrentDisplayMode").contents
    width, height, refresh = current.w, current.h, current.refresh_rate
    if width <= 0 or height <= 0:
        raise RuntimeError("Invalid current KMSDRM display mode")
    print(f"KMSDRM original_mode={width}x{height} refresh={refresh:g} Hz", flush=True)
    # Older SDL3 KMSDRM can select a different resolution for fullscreen desktop
    # windows. Start at the current dimensions and request an advertised exact
    # size before entering fullscreen. Do not hard-code a monitor resolution.
    mode = DisplayMode()
    check(sdl, sdl.SDL_GetClosestFullscreenDisplayMode(display_id, width, height, refresh,
          False, C.byref(mode)), "SDL_GetClosestFullscreenDisplayMode")
    if (mode.w, mode.h) != (width, height):
        raise RuntimeError(f"Current resolution {width}x{height} is not available as an exact fullscreen mode; "
                           f"closest={mode.w}x{mode.h}")
    window = check(sdl, sdl.SDL_CreateWindow(title, width, height, 0), "SDL_CreateWindow")
    try:
        check(sdl, sdl.SDL_SetWindowFullscreenMode(window, C.byref(mode)), "SDL_SetWindowFullscreenMode")
        check(sdl, sdl.SDL_SetWindowFullscreen(window, True), "SDL_SetWindowFullscreen")
        check(sdl, sdl.SDL_SyncWindow(window), "SDL_SyncWindow")
        print(f"KMSDRM requested_mode={mode.w}x{mode.h} refresh={mode.refresh_rate:g} Hz", flush=True)
        return window, (display_id, width, height)
    except BaseException:
        sdl.SDL_DestroyWindow(window)
        raise


def verify_kms_output(sdl, renderer, expected):
    """Check final renderer output and SDL-reported display mode before teardown."""
    display_id, width, height = expected
    current = check(sdl, sdl.SDL_GetCurrentDisplayMode(display_id), "SDL_GetCurrentDisplayMode").contents
    w, h = C.c_int(), C.c_int()
    check(sdl, sdl.SDL_GetRenderOutputSize(renderer, C.byref(w), C.byref(h)), "SDL_GetRenderOutputSize")
    matches = (current.w, current.h) == (width, height) == (w.value, h.value)
    print(f"KMSDRM final_mode={current.w}x{current.h} refresh={current.refresh_rate:g} Hz "
          f"renderer_output={w.value}x{h.value} native_output_match={str(matches).lower()}", flush=True)
    if not matches:
        print(f"Expected KMSDRM output {width}x{height}; native-resolution validation failed.", file=sys.stderr)
    return matches


def surface_info(pointer):
    return C.cast(pointer, C.POINTER(Surface)).contents


def frame_geometry(width, height, output_w, output_h, rotation, fit):
    if fit == "contain":
        return None, FRect(*contain_rect(width, height, output_w, output_h, rotation))
    logical_w, logical_h = logical_size(output_w, output_h, rotation)
    return (FRect(*cover_rect(width, height, logical_w, logical_h)),
            FRect(*destination_rect(output_w, output_h, rotation)))


def poll_events(sdl):
    event = Event()
    quit_requested = False
    while sdl.SDL_PollEvent(C.byref(event)):
        if event.type == SDL_EVENT_CAMERA_DEVICE_REMOVED:
            raise RuntimeError("A camera was removed during preview.")
        if event.type in (SDL_EVENT_QUIT, SDL_EVENT_WINDOW_CLOSE_REQUESTED):
            quit_requested = True
        if event.type == SDL_EVENT_KEY_DOWN and event.key.scancode == SDL_SCANCODE_ESCAPE:
            quit_requested = True
    return quit_requested


class Preview:
    """Normalize native frames to RGBA32 and keep one streaming texture."""
    def __init__(self, sdl, image, renderer, width, height, rotation, fit):
        self.sdl, self.image, self.renderer = sdl, image, renderer
        self.width, self.height, self.rotation, self.fit = width, height, rotation, fit
        self.texture = check(sdl, sdl.SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGBA32,
                             SDL_TEXTUREACCESS_STREAMING, width, height), "SDL_CreateTexture")

    def close(self):
        if self.texture:
            self.sdl.SDL_DestroyTexture(self.texture)
            self.texture = None

    def upload(self, frame):
        """Return conversion and upload wall times; never retain camera pixels."""
        sdl = self.sdl
        info = surface_info(frame)
        if (info.w, info.h) != (self.width, self.height):
            raise RuntimeError(f"Unexpected frame dimensions: {info.w}x{info.h}")
        if not info.pixels or info.pitch <= 0:
            raise RuntimeError("Frame has no accessible pixel data")
        decoded = converted = None
        start = time.perf_counter()
        try:
            source = frame
            if info.format == SDL_PIXELFORMAT_MJPG:
                # For MJPG surfaces pitch is the compressed byte count, not a row stride.
                stream = check(sdl, sdl.SDL_IOFromConstMem(info.pixels, info.pitch),
                               "SDL_IOFromConstMem")
                # closeio=True transfers ownership of the stream even on decode failure.
                decoded = check(sdl, self.image.IMG_LoadTyped_IO(stream, True, b"JPG"),
                                "IMG_LoadTyped_IO(MJPG)")
                source = decoded
            if surface_info(source).format != SDL_PIXELFORMAT_RGBA32:
                converted = check(sdl, sdl.SDL_ConvertSurface(source, SDL_PIXELFORMAT_RGBA32),
                                  "SDL_ConvertSurface(RGBA32)")
                source = converted
            rgba = surface_info(source)
            if ((rgba.w, rgba.h) != (self.width, self.height) or not rgba.pixels
                    or rgba.pitch < self.width * 4):
                raise RuntimeError("Decoded frame does not match the streaming texture")
            ready = time.perf_counter()
            check(sdl, sdl.SDL_UpdateTexture(self.texture, None, rgba.pixels, rgba.pitch),
                  "SDL_UpdateTexture")
            uploaded = time.perf_counter()
            return ready - start, uploaded - ready
        finally:
            if converted:
                sdl.SDL_DestroySurface(converted)
            if decoded:
                sdl.SDL_DestroySurface(decoded)

    def draw(self):
        sdl, renderer = self.sdl, self.renderer
        w, h = C.c_int(), C.c_int()
        check(sdl, sdl.SDL_GetRenderOutputSize(renderer, C.byref(w), C.byref(h)),
              "SDL_GetRenderOutputSize")
        src, dst = frame_geometry(self.width, self.height, w.value, h.value,
                                  self.rotation, self.fit)
        check(sdl, sdl.SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255), "SDL_SetRenderDrawColor")
        check(sdl, sdl.SDL_RenderClear(renderer), "SDL_RenderClear")
        check(sdl, sdl.SDL_RenderTextureRotated(renderer, self.texture,
              C.byref(src) if src is not None else None, C.byref(dst),
              self.rotation, None, SDL_FLIP_HORIZONTAL), "SDL_RenderTextureRotated")

    def present(self):
        start = time.perf_counter()
        self.draw()
        submitted = time.perf_counter()
        check(self.sdl, self.sdl.SDL_RenderPresent(self.renderer), "SDL_RenderPresent")
        return submitted - start, time.perf_counter() - submitted



class CaptureTimeline:
    """Compare elapsed host/camera time without assuming a common clock epoch."""
    def __init__(self):
        self.first_host = self.first_camera = self.last_camera = None
        self.last_ms = self.max_ms = 0.0
        self.samples = 0
        self.invalid = False

    def observe(self, host_time, camera_ns):
        if self.invalid:
            return
        if not camera_ns or (self.last_camera is not None and camera_ns < self.last_camera):
            self.invalid = True
            return
        if self.first_camera is None:
            self.first_host, self.first_camera = host_time, camera_ns
        self.last_camera = camera_ns
        self.last_ms = (host_time - self.first_host) * 1000 - (camera_ns - self.first_camera) / 1e6
        self.max_ms = max(self.max_ms, self.last_ms)
        self.samples += 1

    def describe(self):
        if self.invalid or self.samples < 2:
            return "relative_capture_delay_ms=n/a relative_capture_delay_max_ms=n/a"
        return (f"relative_capture_delay_ms={self.last_ms:.1f} "
                f"relative_capture_delay_max_ms={self.max_ms:.1f}")


def run_live(sdl, image, renderer, device, spec, args):
    camera = check(sdl, sdl.SDL_OpenCamera(device.instance_id, C.byref(spec)), "SDL_OpenCamera")
    preview = None
    try:
        wait_permission(sdl, camera)
        actual = CameraSpec()
        check(sdl, sdl.SDL_GetCameraFormat(camera, C.byref(actual)), "SDL_GetCameraFormat")
        print(f"Negotiated: {describe(sdl, actual)}", flush=True)
        preview = Preview(sdl, image, renderer, actual.width, actual.height, args.rotation, args.fit)
        acquired = presented = 0
        first = last = None
        first_acquired = last_acquired = None
        conversion_total = upload_total = draw_total = present_total = 0.0
        timeline = CaptureTimeline()
        start, cpu_start = time.monotonic(), time.process_time()
        next_progress = start + 5
        reason = "duration_reached"

        def report_progress(now):
            elapsed = now - start
            if presented:
                print(f"Progress: elapsed={elapsed:.1f}s acquired={acquired} presented={presented} "
                      f"mean_presented_fps={presented / elapsed:.2f} "
                      f"mean_conversion_ms={1000 * conversion_total / presented:.2f} "
                      f"mean_upload_ms={1000 * upload_total / presented:.2f} "
                      f"mean_render_present_ms={1000 * (draw_total + present_total) / presented:.2f} "
                      f"mean_draw_ms={1000 * draw_total / presented:.2f} "
                      f"mean_present_call_ms={1000 * present_total / presented:.2f} "
                      f"{timeline.describe()}", flush=True)

        try:
            while time.monotonic() - start < args.duration:
                if poll_events(sdl):
                    reason = "window_or_escape"
                    break
                timestamp = C.c_uint64()
                frame = sdl.SDL_AcquireCameraFrame(camera, C.byref(timestamp))
                if not frame:
                    if time.monotonic() - (last_acquired if last_acquired is not None else start) > 5:
                        raise RuntimeError("No camera frames received for five seconds")
                    time.sleep(0.005)
                    continue
                try:
                    now = time.monotonic()
                    if first_acquired is None:
                        first_acquired = now
                        print(f"First frame: {describe(sdl, actual)}; "
                              f"surface={decode(sdl.SDL_GetPixelFormatName(surface_info(frame).format))}",
                              flush=True)
                    last_acquired = now
                    acquired += 1
                    timeline.observe(now, timestamp.value)
                    conversion, upload = preview.upload(frame)
                finally:
                    sdl.SDL_ReleaseCameraFrame(camera, frame)
                draw, present = preview.present()
                conversion_total += conversion
                upload_total += upload
                draw_total += draw
                present_total += present
                presented += 1
                last = time.monotonic()
                if first is None:
                    first = last
                if last >= next_progress:
                    report_progress(last)
                    next_progress = last + 5
            if poll_events(sdl):
                reason = "window_or_escape"
        except KeyboardInterrupt:
            # Report completed frames even if the preview is stopped via SSH.
            reason = "sigint"

        elapsed, cpu = time.monotonic() - start, time.process_time() - cpu_start
        if not presented and reason != "sigint":
            raise RuntimeError("No frames were presented")
        capture_fps = ((acquired - 1) / (last_acquired - first_acquired)
                       if acquired > 1 and last_acquired > first_acquired else 0)
        delivery_fps = ((presented - 1) / (last - first)
                        if presented > 1 and last > first else 0)
        print("\n=== Mirror preview summary ===")
        print(f"reason={reason} camera_driver={decode(sdl.SDL_GetCurrentCameraDriver())}")
        w, h = C.c_int(), C.c_int()
        output = (f"{w.value}x{h.value}" if sdl.SDL_GetRenderOutputSize(renderer, C.byref(w), C.byref(h))
                  else "unknown")
        print(f"negotiated={describe(sdl, actual)} fit={args.fit} rotation={args.rotation} "
              f"final_output={output}")
        print(f"acquired={acquired} presented={presented} elapsed={elapsed:.3f}s")
        print(f"acquisition_fps={capture_fps:.2f} presentation_fps={delivery_fps:.2f} "
              f"mean_presented_fps={presented / elapsed if elapsed > 0 else 0:.2f}")
        if presented:
            print(f"first_presented_delay={(first - start) * 1000:.1f} ms")
            print(f"mean_conversion_ms={1000 * conversion_total / presented:.2f} "
                  f"mean_upload_ms={1000 * upload_total / presented:.2f} "
                  f"mean_render_present_ms={1000 * (draw_total + present_total) / presented:.2f} "
                  f"mean_draw_ms={1000 * draw_total / presented:.2f} "
                  f"mean_present_call_ms={1000 * present_total / presented:.2f}")
        else:
            print("first_presented_delay=n/a mean_conversion_ms=n/a mean_upload_ms=n/a mean_render_present_ms=n/a "
                  "mean_draw_ms=n/a mean_present_call_ms=n/a")
        print(timeline.describe())
        print(f"preview_window_cpu_percent_one_core={100 * cpu / elapsed if elapsed > 0 else 0:.2f} "
              f"process_peak_RSS={peak_rss_mib():.2f} MiB")
        print("Preview interrupted; partial measurements only." if reason == "sigint"
              else "Preview completed; no camera pixels saved or transmitted.", flush=True)
        return 130 if reason == "sigint" else 0
    finally:
        try:
            if preview:
                preview.close()
        finally:
            sdl.SDL_CloseCamera(camera)


def read_pixel(sdl, surface, x, y):
    rgba = (C.c_uint8(), C.c_uint8(), C.c_uint8(), C.c_uint8())
    check(sdl, sdl.SDL_ReadSurfacePixel(surface, x, y, *(C.byref(c) for c in rgba)),
          "SDL_ReadSurfacePixel")
    return tuple(c.value for c in rgba[:3])


def self_test(sdl, image, renderer):
    """Exercise YUY2 and an in-memory JPEG with real SDL calls, no camera."""
    width, height = 160, 120
    # Four luminance quadrants, constant neutral chroma, left darker than right.
    raw = bytes(v for y in range(height) for x in range(0, width, 2)
                for v in ((40 if x < width // 2 else 100) if y < height // 2
                          else (150 if x < width // 2 else 220), 128,
                          (40 if x < width // 2 else 100) if y < height // 2
                          else (150 if x < width // 2 else 220), 128))
    buf = C.create_string_buffer(raw)
    yuy2 = check(sdl, sdl.SDL_CreateSurfaceFrom(width, height, SDL_PIXELFORMAT_YUY2,
                 buf, width * 2), "SDL_CreateSurfaceFrom(YUY2)")
    try:
        for rotation in (0, 90, 270):
            preview = Preview(sdl, image, renderer, width, height, rotation, "contain")
            try:
                for _ in range(3):
                    preview.upload(yuy2)
                    preview.draw()
                    pixels = check(sdl, sdl.SDL_RenderReadPixels(renderer, None), "SDL_RenderReadPixels")
                    try:
                        out = surface_info(pixels)
                        dst = contain_rect(width, height, out.w, out.h, rotation)
                        # Transform logical quadrant centers to physical pixels.
                        def sample(dx, dy):
                            if rotation == 90:
                                dx, dy = -dy, dx
                            elif rotation == 270:
                                dx, dy = dy, -dx
                            return read_pixel(sdl, pixels, int(out.w / 2 + dx), int(out.h / 2 + dy))
                        values = [sample(dx * dst.width / 4, dy * dst.height / 4)[0]
                                  for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1))]
                        if not values[1] < values[0] < values[3] < values[2]:
                            raise RuntimeError(f"Unexpected mirror/rotation samples: {values}")
                        if read_pixel(sdl, pixels, 0, 0) != (0, 0, 0):
                            raise RuntimeError("Expected black contain margin")
                    finally:
                        sdl.SDL_DestroySurface(pixels)
                    check(sdl, sdl.SDL_RenderPresent(renderer), "SDL_RenderPresent")
                print(f"YUY2 rotation={rotation}: three mirrored uploads passed; samples={values}")
            finally:
                preview.close()
    finally:
        sdl.SDL_DestroySurface(yuy2)
    # Use the existing synthetic landscape JPEG as compressed frame data. The
    # native MJPG surface prefix is sufficient for the in-memory JPEG decoder.
    jpeg = (FIXTURES / "landscape.jpg").read_bytes()
    data = C.create_string_buffer(jpeg)
    mjpg = Surface(0, SDL_PIXELFORMAT_MJPG, 1600, 900, len(jpeg), C.addressof(data))
    preview = Preview(sdl, image, renderer, 1600, 900, 0, "contain")
    try:
        for _ in range(3):
            preview.upload(C.byref(mjpg))
            preview.draw()
            pixels = check(sdl, sdl.SDL_RenderReadPixels(renderer, None), "SDL_RenderReadPixels")
            try:
                out = surface_info(pixels)
                center = read_pixel(sdl, pixels, out.w // 2, out.h // 2)
                if not any(center) or read_pixel(sdl, pixels, 0, 0) != (0, 0, 0):
                    raise RuntimeError("Unexpected decoded JPEG pixels")
            finally:
                sdl.SDL_DestroySurface(pixels)
            check(sdl, sdl.SDL_RenderPresent(renderer), "SDL_RenderPresent")
        print(f"MJPG: three decoded uploads passed; center={center}")
    finally:
        preview.close()
    print("SDL3 synthetic mirror test passed; no camera opened.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Hidden synthetic test; no camera")
    parser.add_argument("--camera", type=int, help="Camera index from current probe listing")
    parser.add_argument("--format", type=int, dest="format_index", help="Advertised format index")
    parser.add_argument("--duration", type=bounded_seconds, default=10.0)
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--rotation", type=int, choices=(0, 90, 270), default=0)
    parser.add_argument("--fit", choices=("contain", "cover"), default="contain")
    parser.add_argument("--sdl-library")
    parser.add_argument("--image-library")
    args = parser.parse_args(argv)
    if args.self_test:
        if args.camera is not None or args.format_index is not None or args.fullscreen:
            parser.error("--self-test cannot be combined with camera, format or fullscreen options")
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    elif args.camera is None or args.format_index is None or min(args.camera, args.format_index) < 0:
        parser.error("Provide non-negative --camera and --format indices, or --self-test")
    try:
        sdl, image = load_library("SDL3", args.sdl_library), load_library("SDL3_image", args.image_library)
        configure_preview(sdl, image)
        if min(sdl.SDL_GetVersion(), image.IMG_Version()) < 3002000:
            raise RuntimeError("SDL3 and SDL3_image 3.2 or later required")
        print(f"Python={sys.version.split()[0]} SDL={version(sdl.SDL_GetVersion())} "
              f"SDL_image={version(image.IMG_Version())}", flush=True)
        flags = SDL_INIT_VIDEO if args.self_test else SDL_INIT_VIDEO | SDL_INIT_CAMERA
        try:
            check(sdl, sdl.SDL_Init(flags), "SDL_Init")
            window = renderer = None
            try:
                window, expected_mode = create_preview_window(sdl, args.fullscreen, args.self_test)
                renderer = check(sdl, sdl.SDL_CreateRenderer(window, b"software" if args.self_test else None),
                                 "SDL_CreateRenderer")
                w, h = C.c_int(), C.c_int()
                check(sdl, sdl.SDL_GetRenderOutputSize(renderer, C.byref(w), C.byref(h)), "SDL_GetRenderOutputSize")
                vsync = C.c_int()
                vsync_label = (str(vsync.value) if sdl.SDL_GetRenderVSync(renderer, C.byref(vsync))
                               else "unknown")
                print(f"video={decode(sdl.SDL_GetCurrentVideoDriver())} "
                      f"renderer={decode(sdl.SDL_GetRendererName(renderer))} "
                      f"initial_output={w.value}x{h.value} vsync={vsync_label}", flush=True)
                if args.self_test:
                    self_test(sdl, image, renderer)
                else:
                    cameras = list_cameras(sdl)
                    if args.camera >= len(cameras) or args.format_index >= len(cameras[args.camera].formats):
                        raise RuntimeError("Camera or format index out of range; run the camera probe again")
                    device = cameras[args.camera]
                    spec = device.formats[args.format_index]
                    print(f"Opening: {device.name}; requested: {describe(sdl, spec)}", flush=True)
                    result = run_live(sdl, image, renderer, device, spec, args)
                    if expected_mode is not None and not verify_kms_output(sdl, renderer, expected_mode):
                        return result or 1
                    return result
            finally:
                if renderer:
                    sdl.SDL_DestroyRenderer(renderer)
                if window:
                    sdl.SDL_DestroyWindow(window)
        finally:
            sdl.SDL_Quit()
        return 0
    except KeyboardInterrupt:
        print("Interrupted; native resources released.")
        return 130
    except (OSError, AttributeError, RuntimeError, ValueError) as error:
        print(f"Mirror preview failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
