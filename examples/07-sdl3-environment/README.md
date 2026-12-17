# T06.0 — SDL3 Runtime and Image Rendering

This standalone smoke test uses Python's standard-library ctypes to load native SDL3 and SDL3_image, report their actual versions and compiled camera drivers, and render the existing synthetic JPEG/PNG fixtures. Camera drivers are only listed; neither camera initialization nor frame capture occurs. The experiment does not import PySDL3, alter the SDL2 gallery or select a production binding.

The functions used belong to the SDL 3.2 / SDL_image 3.2 API family. The smoke test has also passed on the actual target version (SDL 3.2.10 / SDL_image 3.2.4); this validates only the API subset exercised here.

## macOS ARM64

Use native Homebrew libraries (install explicitly if needed):

```bash
brew list --versions sdl3 sdl3_image
```

From the repository root, use the existing Python 3.13 installation:

```bash
PYTHONPATH=src python3.13 examples/07-sdl3-environment/verify_sdl3.py
```

By default the tool selects SDL's dummy driver and software renderer. It decodes the JPEG and PNG fixtures, uses the existing contain-geometry helper, renders and checks non-black RGB pixel samples before presentation. No window is shown.

For a native graphical smoke test, run from a terminal in an active macOS desktop session:

```bash
SDL_VIDEODRIVER=cocoa PYTHONPATH=src \
python3.13 examples/07-sdl3-environment/verify_sdl3.py --visible
```

A small portrait window should show each image for approximately two seconds and close. Verify the reported driver and renderer. The same pixel readback checks are executed. This may require access to the macOS graphical session; the automated environment may not provide that access.

Use `--sdl-library PATH` and `--image-library PATH` for installations outside the default Homebrew paths. No virtual environment changes are required.

## Raspberry Pi OS

After the SDL2 gallery benchmark has finished, check package availability (`apt-cache policy libsdl3-0 libsdl3-image0`) and install the approved runtime packages before running the test. The script resolves native library names using the platform library resolver. It uses no development package or compiler.

```bash
PYTHONPATH=src python3 examples/07-sdl3-environment/verify_sdl3.py
```

A successful dummy run proves only native loading and software image rendering. To assess Wayland from an SSH session under the desktop user:

```bash
XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 \
SDL_VIDEODRIVER=wayland PYTHONPATH=src \
python3 examples/07-sdl3-environment/verify_sdl3.py --visible
```

Do not run this test alongside the gallery benchmark. Direct KMSDRM testing is a later task and requires the existing desktop recovery procedure and appropriate physical orientation validation.

## SDL3 camera discovery and capture-only diagnostic

Connect the intended USB webcam and complete the [V4L2 discovery procedure](../05-camera/README.md). The separate camera probe uses ctypes to test SDL3 camera access without the production gallery, SDL2, OpenCV, a window, or any image recording.

On the Raspberry Pi, select SDL3's V4L2 backend for the standard USB camera. Discovery initializes the camera subsystem and lists cameras and advertised native format combinations, but does not open a camera:

```bash
SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
python3 examples/07-sdl3-environment/probe_camera.py
```

Choose the camera and format indices from the output. Indices are local to the discovery order, may change on reconnect or reboot, and are not permanent identifiers. Example only (replace both indices with the desired advertised combination; do not assume index 0 is HD):

```bash
SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
timeout --signal=INT --kill-after=5s 30s \
python3 examples/07-sdl3-environment/probe_camera.py \
  --camera 0 --format 0 --duration 10
```

The camera will be activated only in the second command. It requests the exact advertised native spec, reports negotiated settings, then acquires/releases frames without copying the pixel data into Python or saving/displaying them. The report includes received frame count, average delivery FPS, first-frame delay, capture-window CPU as a percentage of one logical core and process peak RSS. A failure to open, permission denial, no frames or detected camera removal is reported as a failure. Any camera removal conservatively fails the diagnostic. A successful capture-only run does not verify image content, decode/rendering throughput, optical latency or behavior of a different model.

Test 640×480 and 1280×720 at supported frame rates and both MJPG/YUYV where available. Do not assume those combinations are all supported. Compare the actual negotiation and observed results. On Mac, an explicit dummy-driver discovery is also usable without accessing the physical camera:

```bash
SDL_CAMERA_DRIVER=dummy PYTHONPATH=src \
python3.13 examples/07-sdl3-environment/probe_camera.py
```

Tests using simulated native API data and calls:

```bash
PYTHONPATH=src python3 -m unittest discover -s examples/07-sdl3-environment -v
```

SDL3 API references: [camera enumeration](https://wiki.libsdl.org/SDL3/SDL_GetCameras), [supported formats](https://wiki.libsdl.org/SDL3/SDL_GetCameraSupportedFormats), [open](https://wiki.libsdl.org/SDL3/SDL_OpenCamera), [acquire](https://wiki.libsdl.org/SDL3/SDL_AcquireCameraFrame), [release](https://wiki.libsdl.org/SDL3/SDL_ReleaseCameraFrame).

## Evidence and limitations

- Native macOS dummy/software test passed with SDL 3.4.22 and SDL_image 3.4.10 under Python 3.13.7 and 3.9.6 on arm64.
- Compiled camera drivers listed: coremedia and dummy. This does not prove that a webcam can be opened.
- The automated Cocoa window attempt aborted with exit code 134 before renderer diagnostics were printed (cause unconfirmed). A subsequent user-run Cocoa desktop smoke test showed the images in portrait orientation correctly. The user confirmed the visual result; renderer name and complete terminal output were not supplied.
- Pi SDL3 3.2.10 / SDL_image 3.2.4, Python 3.13.5: dummy/software and visible Wayland/OpenGL tests passed, with identical fixture RGB samples to the macOS dummy test. Compiled camera drivers: v4l2, pipewire and dummy; camera access was not attempted in the image smoke test. SDL3 KMSDRM, acceleration verification, performance, video throughput and the production adapters remain pending.

- The native macOS SDL3 dummy camera probe completed with zero devices, as expected for that environment. Five hardware-independent probe tests passed (copy/free, frame release, no frames, removal and permission denial). The Pi subsequently discovered one Logitech C920 via SDL3/V4L2 and enumerated 217 modes matching the V4L2 YUYV and MJPG listings; H264 was not exposed.
- Physical capture-only testing on the Pi/C920 succeeded in six separate 10-second runs. Five 10/15 FPS modes delivered approximately nominal rates; 720p MJPG 30 FPS delivered 27.26 FPS. Process CPU ranged from 1.44% to 1.78% of one core, peak RSS from 25.55 to 34.93 MiB. See the [complete results and limitations](../../docs/validation.md#t062--physical-sdl3-capture-only-benchmark-2026-12-15). No visual preview, decoding/rendering performance, cheap webcam or Zero 2 W support is established by these runs.
