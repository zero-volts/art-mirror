# Validation and Benchmarks

## Scope and Status

Art Mirror V0.1 implements the gallery, CLI, configurable playback order and renderer rotation. The opt-in SDL3 gallery and manual mirror also passed benchmarks on Raspberry Pi 3B+. Full product acceptance, automatic mode switching, integrated camera removal and dedicated deployment remain pending.

Preliminary performance results and tests were recorded on 2026-12-15. T02 figures refer to the isolated prototype, not the full V0.1 application.

## Recorded Environments

| Parameter | Development Mac | Raspberry Pi 3B+ |
|---|---|---|
| Architecture | ARM64 | aarch64 / arm64 |
| Operating system | macOS | 64-bit Raspberry Pi OS · Debian 13.8 (trixie) |
| Pi kernel | — | 6.18.65+rpt-rpi-v8 |
| Python | 3.9.6 | 3.13.5 |
| PySDL2 | 0.9.17 | 0.9.17 |
| SDL2 | 2.32.10 | 2.32.4 |
| SDL2_image | 2.8.12 | 2.8.8 |
| Visible RAM | — | 904 MiB |

Zero 2 W (512 MB): design reference with no physical test results. Backend availability depends on the device, OS and SDL build.

## T02 — SDL2 Prototype

Synthetic JPEG (1600×900) and PNG (900×1600) patterns. One image is decoded at a time, cover cropping is applied, and event waiting is used while idle. Procedure: [examples/01-pysdl2](../examples/01-pysdl2/README.md).

| Metric | macOS | Pi Wayland | Pi KMSDRM |
|---|---:|---:|---:|
| Backend / renderer | Cocoa / Metal | Wayland / OpenGL | KMSDRM / OpenGL |
| Acceleration reported by SDL | Yes | Yes | Yes |
| Output | 450×800 | 900×1600 | 1600×900 |
| Recorded duration | 13.80 s | 120.58 s | 20.53 s |
| Presentations (Pi Wayland/KMSDRM) | — | 58 | 4 |
| Mean load and presentation time | — | 89.61 ms | 125.50 ms |
| Stable resident RSS | — | 98.4 MiB | 98.1 MiB |
| Peak RSS | 138.0 MiB | 109.2 MiB | 108.7 MiB |
| Weighted idle CPU (1 core) | — | ~0.083% | ~1.65% |

Wayland and KMSDRM both displayed images over HDMI. The KMSDRM test confirmed desktop restoration after temporarily stopping it. Wayland provided portrait output; KMSDRM provided landscape output.

**Limitations:** RSS does not necessarily include all GPU or system memory. Comparable available RAM/swap measurements during execution with and without the desktop are unavailable; the 624 MiB available before/after cannot establish RAM savings attributable to KMSDRM. Timing figures cover loading and presentation accepted by SDL, not measured physical panel latency. These are not benchmarks of video, Zero 2 W or the integrated product.

## Unit Tests

```bash
PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -q
```

**Pre-T04 V0.1 baseline: 144/144.** No native SDL, display, camera or real timers required.

| Module | Tests | Functional Coverage |
|---|---:|---|
| Config | 17 | JSON, paths, valid interval/order and errors. |
| Catalog | 13 | Discovery, filtering, ordering, access and empty collections. |
| Gallery | 26 | Cycles, RNG, sequential order, invalid image exclusion and confirmation. |
| Geometry | 18 | Cover fit, proportions, rotation and dimensions. |
| Application | 20 | Clock, timing, events, fallback, logs and cleanup. |
| SDLRenderer | 35 | Mocked calls, textures, resources, exposure, errors and rotation. |
| CLI | 15 | Composition, configuration, arguments, logging and exit codes. |

## Native Integration Tests

| Test | Environment | Result |
|---|---|---|
| SDLRenderer adapter (T03.6) | SDL dummy, macOS | JPEG/PNG, invalid JPEG rejection, previous image, black screen and exit. Simulated Esc verified; idempotent cleanup. |
| SDLRenderer adapter (T03.6) | macOS Cocoa/Metal | Recorded log: all four diagnostic stages completed with acceleration. |
| SDLRenderer adapter (T03.6) | Pi 3B+, Wayland | Basic operation confirmed; no detailed log of this run. |
| Integrated CLI (T03.7) | SDL dummy | Configuration, real image changes, invalid image exclusion and injected Esc. SIGINT in windowed and fullscreen mode returned 130. Landscape without explicit rotation was rejected with diagnostics. |
| Rotation (T03.7) | SDL dummy, 1024×768 | 36 pixel samples per 90°/270° angle, reversed positions and non-black samples. Does not verify physical HDMI pixels. |
| Configurable order (T03.8) | SDL dummy, 6 files | Two cycles of six distinct images for each mode; stable sequential order and no consecutive repeats in random mode. Unit tests covered 200 seeds × 5 cycles × 6 images. |
| Updated gallery (T03.8) | Pi 3B+ | Correct operation confirmed on the device; no detailed presentation logs or metrics. |

The cause of an apparent repeat observed during initial use was not reproduced in local tests. The gallery logs each confirmed presentation to support investigation of future incidents.

Reproduce native tests without a display:

```bash
SDL_VIDEODRIVER=dummy PYTHONPATH=src .venv/bin/python examples/02-sdl-renderer/verify_renderer.py
SDL_VIDEODRIVER=dummy PYTHONPATH=src .venv/bin/python examples/03-gallery/verify_dummy.py
```

## T04.1/T04.2 — Texture Limits and Configurable Fitting (2026-12-15)

An integrated gallery run on Raspberry Pi 3B+ using Wayland/OpenGL reported a 2048×2048 texture limit. A valid portrait JPEG (1920×2644) previously failed at texture creation and terminated the gallery. After adding bounds-aware in-memory downscaling, the same device reported:

```text
video=wayland renderer=opengl accelerated=True output=900x1600 rotation=0 fit=cover max_texture=2048x2048
Image resized for texture limit: <local image> | 1920x2644 -> 1487x2048
Image presented: <local image>
```

The supplied excerpt shows nine successful presentations out of ten discovered candidates, including six presentations after the resized image; sequential playback continued with a 30-second configured interval. This confirms the previously failing oversized JPEG was presented and playback continued. The excerpt does not establish a full cycle, long-term stability or memory usage. Original file paths and filenames are omitted for privacy. The logged run was in cover mode. A subsequent physical Raspberry Pi Wayland run with contain was reported to display the previously cropped images correctly. Some images appeared smaller than desired in contain mode; this is expected when their aspect ratio differs from the output. Per-image automatic fitting is a potential enhancement, not implemented or validated at this point.

On the development Mac, the updated unit suite passed **163/163** tests (19 additional tests over the pre-T04 baseline). The native dummy integration test with an emulated maximum texture size of 2048×2048 passed for synthetic JPEG, RGBA PNG and indexed PNG with palette transparency (each 1920×2644, downscaled to 1487×2048). Pixel readback verified contain margins, visible image pixels and transparency where applicable. Source bytes remained unchanged. The earlier CLI, invalid-image and 90/270-degree rotation checks also passed; the contain rotation geometry is covered by unit tests. This is real SDL software-backend testing, not independent certification of the Pi's hardware renderer.

```bash
SDL_VIDEODRIVER=dummy PYTHONPATH=src .venv/bin/python examples/03-gallery/verify_dummy.py
PYTHONPATH=src python3 -m unittest discover -s tests -q
```

Pending: visually verify contain on rotated KMSDRM, exercise both oversized JPEG and PNG on the target, measure memory during full-size decode/scaling, and complete the T04 stability criteria.

## T04.3 — Adaptive Image Fitting (2026-12-15)

Auto mode selects cover when the estimated crop is at or below the configured limit (default 40%) and contain otherwise. The calculation uses the effective texture and logical output aspect ratios; integer pixel rounding may introduce a small difference from the estimate. The explicit cover and contain modes are unchanged.

- Unit tests: **179/179 passed** (16 additional tests covering configuration, geometric crop estimates, 0/100 and inclusive boundary behavior, renderer composition, output resize and rotation).
- Native SDL dummy test: real 450×800 output; generated 600×800 (25% crop), 640×640 (43.75% crop) and 750×800 (40% crop) PNGs selected cover, contain and cover, respectively. Pixel readback verified full presentation or black margins as expected. Previous native CLI, rotation and texture-limit checks also passed.
- The current project configuration starts in auto mode at 40%; missing fit remains cover for backward compatibility.
- Physical Raspberry Pi Wayland: automatic adaptation of images was reported to work correctly with the updated auto configuration. No per-image logs or quantitative measurements were supplied for this run. Rotated KMSDRM verification remains pending. The heuristic is based only on aspect ratio, not content, and cannot guarantee that important details will never be cropped.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -q
SDL_VIDEODRIVER=dummy PYTHONPATH=src .venv/bin/python examples/03-gallery/verify_dummy.py
```

## T04.4 — Integrated Gallery Benchmark (2026-12-15)

The [benchmark tool](../examples/04-gallery-benchmark/README.md) measures the real Linux gallery process without changing production code or its original configuration. It records actual image changes, consecutive repeats, invalid-image warnings, renderer diagnostics, CPU, sample-based RSS/high-water mark, system available memory and swap.

- Production unit tests: **179/179 passed**.
- Benchmark-specific unit/process tests: **10/10 passed** on macOS, with synthetic Linux proc data and actual child subprocesses.
- Native macOS SDL dummy smoke: 2.5 seconds, 0.2-second interval, 12 confirmed presentations and 11 actual changes; the benchmark stopped the production gallery through SIGINT (exit code 130). Resource samples were simulated to test orchestration only, not measured.
- Physical Raspberry Pi 3B+ benchmarks: **accelerated Wayland, 30-minute normal-interval Wayland and accelerated KMSDRM run criteria passed** (reported results below). The user confirmed physical portrait orientation and desktop restoration after KMSDRM. Normal-interval KMSDRM measurements and broader fit/recovery checks remain pending.

### Raspberry Pi 3B+ — Accelerated Wayland Run (2026-12-15)

User-provided benchmark summary. Raspberry Pi OS 64-bit, kernel 6.18.65+rpt-rpi-v8, Python 3.13.5, SDL Wayland/OpenGL accelerated renderer, 900×1600 output, rotation 0, maximum texture 2048×2048. Sequential playback, cover fitting, two-second temporary interval and one-second sample period. The auto-fit crop limit was recorded as 40%, but was inactive in cover mode.

| Measurement | Result |
|---|---:|
| Elapsed time | 150.002 s |
| Samples | 151 |
| Confirmed presentations / changes | 69 / 68 |
| Required changes | 50 |
| Consecutive repeats / invalid images / error logs | 0 / 0 / 0 |
| CPU, mean (one logical core) | 6.827% |
| CPU, windows with presentations | 11.915% (69 windows) |
| CPU, windows without presentations | 2.513% (81 windows) |
| RSS, first presentation sample / last sample | 96.10 / 113.20 MiB |
| Sampled RSS range after first presentation | 96.03–125.06 MiB |
| Sampled peak RSS | 130.63 MiB |
| System available RAM, before / minimum / after | 594.45 / 464.77 / 512.10 MiB |
| System swap, before / maximum / after | 0 / 0 / 0 MiB |
| Shutdown | SIGINT; application exit code 130 |
| Run criteria met | true |

```bash
XDG_RUNTIME_DIR=/run/user/$(id -u) \
WAYLAND_DISPLAY=wayland-0 SDL_VIDEODRIVER=wayland \
python3 examples/04-gallery-benchmark/benchmark_gallery.py \
  --duration 150 --interval 2 --min-changes 50 \
  --report /tmp/art-mirror-wayland-fast.json
```

The run exceeded the required change count by 18, retained available system memory and did not use swap. It completed without reported errors. Resident memory increased by 17.10 MiB between the first presentation sample and the last sample; system available memory after exit was 82.35 MiB below the initial reading. These snapshot differences do not establish a memory leak or its absence: they may reflect different image dimensions, allocator or graphics resources, filesystem caching, and unrelated system activity. CPU windows without presentations are only an approximation of idle behavior. The report does not establish full-cycle ordering, visual correctness of each presentation, memory stability over extended operation or Zero 2 W compatibility.

### Raspberry Pi 3B+ — 30-Minute Wayland Run (2026-12-15)

User-provided report; same ARM64 kernel/Python and Wayland/OpenGL accelerated renderer, 900×1600 output, rotation 0, cover fit, texture limit 2048×2048, sequential order. Normal configured interval: 30 seconds; sample period: one second. The benchmark completed with no minimum change count override.

| Measurement | Accelerated (2 s interval) | Normal (30 s interval) |
|---|---:|---:|
| Elapsed time | 150.002 s | 1800.003 s |
| Samples | 151 | 1796 |
| Confirmed presentations / changes | 69 / 68 | 60 / 59 |
| Consecutive repeats / invalid images / error logs | 0 / 0 / 0 | 0 / 0 / 0 |
| Mean CPU (% of one core) | 6.827% | 0.642% |
| CPU, windows with presentations | 11.915% | 14.397% (60 windows) |
| CPU, windows without presentations | 2.513% | 0.167% (1735 windows) |
| RSS first presentation sample / last sample | 96.10 / 113.20 MiB | 96.28 / 113.60 MiB |
| Sampled RSS range after first presentation | 96.03–125.06 MiB | 96.28–125.42 MiB |
| Sampled peak RSS | 130.63 MiB | 130.78 MiB |
| System available RAM before / minimum / after | 594.45 / 464.77 / 512.10 MiB | 627.10 / 488.94 / 568.63 MiB |
| System swap before / maximum / after | 0 / 0 / 0 MiB | 0 / 0 / 0 MiB |
| Shutdown | SIGINT; exit 130 | SIGINT; exit 130 |
| Run criteria met | true | true |

```bash
XDG_RUNTIME_DIR=/run/user/$(id -u) \
WAYLAND_DISPLAY=wayland-0 SDL_VIDEODRIVER=wayland \
python3 examples/04-gallery-benchmark/benchmark_gallery.py \
  --duration 1800 --report /tmp/art-mirror-wayland-normal.json
```

The normal session met the duration requirement and rendered 60 presentations without errors or consecutive repeats. Its peak resident memory was only 0.15 MiB above the accelerated run, the last RSS sample was 0.40 MiB higher, and the normal session had a 17.32 MiB difference between its own first presentation and last RSS samples. These observations are consistent with similar process memory bounds across the two tests, but sampled summary statistics do not establish a leak-free long-term trend. System available RAM decreased by 58.47 MiB between before and after the session; this is a system-wide metric, not evidence of a process leak. Swap remained unused. CPU averages with or without presentation logs represent sampling windows, not exact decode or idle timings.

The 30-minute session provides the normal-interval SDL2 Wayland baseline on the tested Pi 3B+ and local gallery configuration. It does not demonstrate stability at the default 600-second interval, complete cycle ordering, other hardware or future camera workloads. Next: validate direct KMSDRM orientation and desktop restoration; compare accelerated and normal workloads under equivalent conditions when practical. Use this SDL2 baseline when evaluating SDL3, retaining the same gallery configuration and environment.

```bash
python3 -m unittest discover -s examples/04-gallery-benchmark -q
PYTHONPATH=src python3 -m unittest discover -s tests -q
```

### Raspberry Pi 3B+ — Accelerated KMSDRM Run (2026-12-15)

User-provided report. ARM64 kernel 6.18.65+rpt-rpi-v8, Python 3.13.5, native landscape output 1600×900, requested rotation 90° (logical portrait area 900×1600), KMSDRM/OpenGL accelerated renderer, 2048×2048 texture limit. Sequential order, cover fit, two-second temporary interval, one-second sample period and 50 required changes; the desktop was stopped for the test. The report confirms successful renderer initialization and presentations. The user subsequently confirmed that the images appeared correctly in portrait orientation with rotation 90° and that the desktop was restored correctly after the test.

| Measurement | Wayland (desktop) | KMSDRM (no desktop) |
|---|---:|---:|
| Elapsed time | 150.002 s | 150.002 s |
| Samples | 151 | 151 |
| Confirmed presentations / changes | 69 / 68 | 70 / 69 |
| Consecutive repeats / invalid images / error logs | 0 / 0 / 0 | 0 / 0 / 0 |
| Mean CPU (% of one core) | 6.827% | 8.847% |
| CPU, windows with presentations | 11.915% | 13.553% (70 windows) |
| CPU, windows without presentations | 2.513% | 4.710% (80 windows) |
| RSS first presentation sample / last sample | 96.10 / 113.20 MiB | 95.84 / 113.17 MiB |
| Sampled RSS range | 96.03–125.06 MiB | 95.84–124.99 MiB |
| Sampled peak RSS | 130.63 MiB | 130.39 MiB |
| System available RAM before / minimum / after | 594.45 / 464.77 / 512.10 MiB | 693.97 / 558.00 / 624.75 MiB |
| System swap before / maximum / after | 0 / 0 / 0 MiB | 0 / 0 / 0 MiB |
| Shutdown | SIGINT; exit 130 | SIGINT; exit 130 |
| Run criteria met | true | true |

The direct KMSDRM run exceeded the minimum by 19 changes and completed without reported errors. Available system RAM was higher by 99.52 MiB before launch, 93.23 MiB at the minimum reading, and 112.65 MiB after exit compared with the accelerated Wayland run. These are observed system-wide differences, not isolated measurements of desktop memory overhead. Process peak RSS differed by only 0.24 MiB. Mean process CPU was 2.020 percentage points of one core higher under KMSDRM. The benchmark does not measure total system CPU or establish why process CPU differs; output rotation and backend behavior may affect the comparison, and load can overlap sampled windows. Both runs used zero swap. The measurements support keeping a lightweight dedicated profile as a design candidate, pending normal-interval KMSDRM measurement, verification of additional fit/exit scenarios, and physical Zero 2 W testing.

Reproduction (after the desktop is stopped using the [recovery procedure](../examples/03-gallery/README.md#kmsdrm-without-a-desktop) with sufficient timer duration; restore it immediately after testing):

```bash
env -u DISPLAY -u WAYLAND_DISPLAY SDL_VIDEODRIVER=kmsdrm \
SDL_KMSDRM_DEVICE_INDEX=0 \
python3 examples/04-gallery-benchmark/benchmark_gallery.py \
  --rotation 90 --duration 150 --interval 2 --min-changes 50 \
  --report /tmp/art-mirror-kmsdrm-fast.json
```

## T05 / T06 Preliminary Camera and Video Experiments (2026-12-15)

While integrated gallery stability testing continues, the [USB camera discovery procedure](../examples/05-camera/README.md) was prepared and the [synthetic video rendering experiment](../examples/06-video-rendering/README.md) was run on the development Mac. The user has a USB webcam available; its model, V4L2 formats and capture behavior have not yet been measured.

Native SDL dummy/software backend: both SDL_UpdateTexture and SDL_LockTexture/SDL_UnlockTexture passed at all three output rotations (0, 90, 270). Each combination reused one streaming texture for three generated 160×120 RGBA frames: 18 frame uploads in total, with four mirrored color samples and one black contain-margin sample checked per frame. Texture allocation and cleanup are isolated from the production application. The production unit suite still passed **179/179** tests.

```bash
SDL_VIDEODRIVER=dummy PYTHONPATH=src .venv/bin/python examples/06-video-rendering/verify_streaming.py
PYTHONPATH=src python3 -m unittest discover -s tests -q
```

This verifies SDL's functional upload, logical mirror orientation and rotation behavior in a software renderer. It does not measure real video, hardware acceleration, capture throughput, frame rate, latency or the performance of either upload method. No camera was activated, no dependencies were installed, and no production configuration or code was changed. Camera capture tests will start after the ongoing gallery benchmark has finished.

### SDL3 availability (2026-12-15)

The Raspberry Pi user reported APT candidates `libsdl3-0` and `libsdl3-dev`, both version `3.2.10+ds-1` for Debian trixie arm64. Neither package was installed at the time of the check. This establishes repository availability only, not working camera or rendering backends. [ADR-0003](adr/0003-mirror-sdl-version.md) records the single-major-version constraint and conditional SDL3 migration plan. No SDL3 runtime tests had been performed at the time of that initial check; subsequent results are recorded below.

#### macOS development environment

Local inspection: macOS 27.2.1, Apple Silicon arm64; the existing project virtual environment uses Python 3.9.6 (arm64) and has PySDL2. Neither SDL3 nor SDL3_image was found through the library resolver, the usual framework and library paths, the Homebrew Cellar or the project virtual environment. No SDL3 Python module was found. Homebrew's installed-package query could not complete because an API cache lock could not be written under its prefix; the direct filesystem checks above were read-only. Homebrew Python 3.13.7 (arm64) is available separately, close to the Pi's Python 3.13.5.

Homebrew publishes Apple Silicon packages for [SDL3](https://formulae.brew.sh/formula/sdl3) and [SDL3_image](https://formulae.brew.sh/formula/sdl3_image). The versions offered at the time of research were 3.4.22 and 3.4.10, respectively, newer than the Pi's reported SDL3 candidate 3.2.10. The experimental implementation must use API symbols supported by the target version, and verify actual runtime versions on both platforms. A separate SDL3 Python environment may use the existing Python 3.13 installation without replacing the SDL2 environment. PySDL3 is a candidate but its published release is a beta with an automatic native-binary download mechanism and does not list Python 3.9 among its supported classifiers. Native library loading and binding suitability are still unverified; no installation was performed.

#### macOS SDL3 runtime smoke test (2026-12-15)

After the user installed SDL3 and SDL3_image via Homebrew, the [isolated runtime smoke test](../examples/07-sdl3-environment/README.md) successfully loaded both native libraries with Python ctypes. Runtime versions: SDL **3.4.22**, SDL_image **3.4.10**. Both Python **3.13.7** and the existing project virtual environment's Python **3.9.6** passed the dummy/software renderer test. The test decoded synthetic 1600×900 JPEG and 900×1600 PNG fixtures, rendered to a 450×800 output with contain geometry, read three RGB samples per image and checked that non-black pixels were rendered. The compiled camera driver list was `coremedia, dummy`; the camera subsystem was not initialized and no camera frames were captured.

```bash
PYTHONPATH=src python3.13 examples/07-sdl3-environment/verify_sdl3.py
PYTHONPATH=src .venv/bin/python examples/07-sdl3-environment/verify_sdl3.py
PYTHONPATH=src python3.13 -m unittest discover -s tests -q
```

The existing production suite also passed **179/179** under Python 3.13.7. This verified the native Python access path on Mac without PySDL3; it did not certify a production binding, target SDL 3.2.10 compatibility, acceleration or live video at that point. An attempted Cocoa window run in the automated environment aborted (exit code 134) after printing library versions and compiled camera drivers but before printing renderer diagnostics. Cause unconfirmed. The user subsequently ran the visible Cocoa test from the macOS desktop terminal and confirmed correct portrait image display. Complete renderer diagnostics, including the actual renderer name, were not supplied, so hardware acceleration is not established by that report. No code was changed in the production gallery and the existing SDL2 environment was preserved.

#### Raspberry Pi SDL3 runtime smoke test (2026-12-15)

User-provided output from the physical Raspberry Pi 3B+, Python 3.13.5, native SDL **3.2.10** and SDL_image **3.2.4**. The same ctypes-based experiment used on Mac passed both the off-screen dummy/software renderer and a visible Wayland/OpenGL renderer at 450×800. The JPEG (1600×900) and PNG (900×1600) decoded successfully and returned the same sampled RGB values as the macOS dummy test:

| Fixture | Sampled RGB pixels (both Pi backends and Mac dummy) |
|---|---|
| landscape.jpg | (58, 77, 119), (133, 209, 196), (58, 77, 119) |
| portrait.png | (39, 110, 110), (245, 229, 183), (39, 110, 110) |

```bash
PYTHONPATH=src python3 examples/07-sdl3-environment/verify_sdl3.py
XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 \
SDL_VIDEODRIVER=wayland PYTHONPATH=src \
python3 examples/07-sdl3-environment/verify_sdl3.py --visible
```

Compiled camera drivers reported: `v4l2, pipewire, dummy`. This does not demonstrate camera enumeration, permissions or frame acquisition. The Wayland renderer identified itself as OpenGL; the smoke tool does not independently report acceleration capabilities. SDL 3.2.10 API compatibility is established for the specific functions exercised by the experiment, not the complete camera and rendering APIs. No production adapter, KMSDRM, texture-limit behavior, performance or camera compatibility is claimed yet.

#### T05 camera discovery and T06.2 SDL3 probe preparation (2026-12-15)

User-provided Raspberry Pi USB/device listing identified a Logitech HD Pro Webcam C920 (USB vendor/product ID `046d:082d`) with V4L2 nodes `/dev/video0` and `/dev/video1`, plus `/dev/media3`. The internal bcm2835 codec/ISP nodes are distinct. The user subsequently queried both device nodes using `v4l2-ctl --info`: the `uvcvideo` driver (6.18.65) reports `/dev/video0` Device Caps = 0x04200001 (Video Capture, Streaming, Extended Pix Format), while `/dev/video1` Device Caps = 0x04a00000 (Metadata Capture, Streaming, Extended Pix Format). Select `/dev/video0` for video; the aggregate capabilities include both video and metadata but the node-specific flags distinguish them. Native formats, frame rates and actual frame acquisition remain pending. Camera serial number is intentionally omitted. This development webcam is not a minimum hardware requirement; a representative inexpensive UVC/HD device remains to be verified.

The [isolated SDL3 camera probe](../examples/07-sdl3-environment/README.md#sdl3-camera-discovery-and-capture-only-diagnostic) was implemented. Native macOS dummy camera discovery succeeded with zero connected dummy cameras and no physical camera activation. Five hardware-independent tests passed for copying/freeing native camera lists, frame release and shutdown, zero-frame failure, removal failure and permission denial. Existing gallery tests passed **179/179** under Python 3.13.7.

```bash
SDL_CAMERA_DRIVER=dummy PYTHONPATH=src python3.13 examples/07-sdl3-environment/probe_camera.py
PYTHONPATH=src python3.13 -m unittest discover -s examples/07-sdl3-environment -v
PYTHONPATH=src python3.13 -m unittest discover -s tests -q
```

These tests do not establish real capture performance or the suitability of a production capture adapter. Physical SDL3 V4L2 discovery and exact advertised native capture profile tests remain pending; no footage is stored or displayed by the probe.

#### T05 — Physical camera format discovery comparison (2026-12-15)

User-provided full V4L2 format listing for `/dev/video0` and SDL3 camera discovery output, both from the Pi 3B+ with the Logitech C920, driver uvcvideo. Native SDL 3.2.10/Python 3.13.5 selected the V4L2 camera backend. SDL enumerated exactly one camera, the HD Pro Webcam C920.

Comparing unique format/resolution/frame-rate combinations (normalizing V4L2 YUYV to SDL YUY2):

| Format | V4L2 combinations | SDL3 combinations |
|---|---:|---:|
| YUYV / SDL YUY2 | 98 | 98 |
| MJPG / SDL MJPG | 119 | 119 |
| H264 | 119 | 0 |
| Total | 336 | 217 |

All advertised YUYV and MJPG triples match between the two listings with no extras or omissions. H264 modes are not exposed by the tested SDL3 V4L2 backend; no assumption is made about other SDL versions, drivers or decoding combinations. Discovery does not open the camera and does not prove successful capture.

Representative profiles for the first capture-only tests (SDL camera index 0, format indices from this specific run):

| Format index | Capture mode | Advertised FPS |
|---:|---|---:|
| 98 | 640×480 YUY2 | 15 |
| 97 | 640×480 MJPG | 15 |
| 24 | 1280×720 YUY2 | 10 |
| 23 | 1280×720 MJPG | 10 |
| 22 | 1280×720 MJPG | 15 |
| 19 | 1280×720 MJPG | 30 |

At 720p the C920 advertises YUYV at up to 10 FPS and MJPG at up to 30 FPS. This is a device-specific mode constraint; both formats advertise 30 FPS at 640×480. Test identical resolution/rate pairs for a format comparison, and test 15/30 FPS MJPG HD separately. Format indices are not persistent settings and must be resolved from each camera's discovered capabilities; always verify the actual negotiated mode. The next step is physical bounded capture tests using the existing probe, reporting frame delivery, CPU and RSS.


#### T06.2 — Physical SDL3 capture-only benchmark (2026-12-15)

User-provided results from the Pi 3B+ with the Logitech C920, native SDL 3.2.10 and V4L2 backend. Six separate 10-second capture windows ran with the existing probe (camera index 0, format indices from the discovery above). All six exited with status 0, negotiated the exact requested mode, and returned frames. No frame pixels were copied into Python, externally decoded, rendered or saved.

| Index | Negotiated mode | Frames | Elapsed (s) | Mean FPS (full window) | Delivery FPS | First frame (ms) | Camera timestamp span (s) | CPU (% of one core) | Peak RSS (MiB) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 98 | 640×480 YUY2 15 FPS | 147 | 10.004 | 14.69 | 15.00 | 235.2 | 9.732 | 1.67 | 25.55 |
| 97 | 640×480 MJPG 15 FPS | 147 | 10.004 | 14.69 | 14.99 | 214.0 | 9.732 | 1.48 | 25.55 |
| 24 | 1280×720 YUY2 10 FPS | 98 | 10.005 | 9.79 | 10.00 | 285.7 | 9.700 | 1.78 | 34.92 |
| 23 | 1280×720 MJPG 10 FPS | 99 | 10.000 | 9.90 | 10.00 | 163.2 | 9.800 | 1.44 | 34.93 |
| 22 | 1280×720 MJPG 15 FPS | 148 | 10.000 | 14.80 | 15.01 | 188.7 | 9.800 | 1.52 | 34.93 |
| 19 | 1280×720 MJPG 30 FPS | 269 | 10.005 | 26.89 | 27.26 | 142.9 | 9.836 | 1.77 | 34.93 |

Reproduction on the tested Pi (rediscover the camera and mode indices if the device or enumeration changes):

```bash
report_dir=$(mktemp -d /tmp/art-mirror-camera.XXXXXX)
for format in 98 97 24 23 22 19; do
  echo "=== Testing format $format ==="
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
    timeout --signal=INT --kill-after=5s 30s \
    python3 examples/07-sdl3-environment/probe_camera.py \
      --camera 0 --format "$format" --duration 10 > "$report_dir/$format.log" 2>&1
  status=$?
  tail -n 10 "$report_dir/$format.log"
  echo "Exit status: $status"
done
echo "Reports: $report_dir"
```

Both format-matched comparisons delivered approximately the requested FPS (640×480 at 15 FPS and 1280×720 at 10 FPS). In capture-only measurements, MJPG consumed 0.19 and 0.34 percentage points of one core less, respectively; the peak RSS differences were at most 0.01 MiB. These single short runs do not establish a meaningful performance advantage or compare the cost of decoding MJPG versus converting YUY2 for display. All five 10/15 FPS runs delivered approximately their requested rates. The 30 FPS HD MJPG run delivered 27.26 FPS after the first frame (90.9% of nominal); the exact requested mode was negotiated, but sustained nominal delivery was not achieved in this run. No cause or dropped-frame location can be inferred from these measurements alone.

The average FPS over the full capture window includes startup delay. Delivery FPS is calculated between the first and last acquisition times. First-frame delay is measured from the start of the capture loop after permission/format negotiation, not from camera open or scene change; it is not optical or end-to-end latency. CPU includes the process's acquisition/release work over the capture window, while peak RSS covers the process lifetime. These values do not include the full video pipeline or the gallery process and must not be added to their separate peaks to predict integrated memory usage.

T06.2 capture-only feasibility is established for the six tested modes on this Pi/C920 combination. No production capture adapter, preview quality, sustained 30 FPS, Mac physical camera capture, disconnection behavior, inexpensive webcam or Zero 2 W compatibility is established. Proposed next experiment: a bounded standalone SDL3 mirrored preview on Mac and Pi, comparing native YUY2 and MJPG at matched resolutions/rates, reporting acquired/presented FPS, conversion/decode and rendering costs, process CPU/RSS and clean shutdown. Keep the existing SDL2 gallery baseline unchanged. Final frame contract and runtime selection remain pending.


#### T06.2a — SDL3 mirror preview experiment (2026-12-15)

The isolated [mirror preview](../examples/08-sdl3-mirror/README.md) was implemented following the approved capture-only feasibility evaluation. It reuses the existing SDL3 ctypes bindings, decodes native MJPG via an in-memory SDL3_image stream, uses SDL surface conversion to a common RGBA32 streaming texture, and uses SDL3 horizontal reflection and the existing pure geometry functions for contain/cover. One texture is reused across frames. Frame buffers and temporaries are released; camera recording and network transfer are absent. RGBA32 is an experimental normalization format, not the production Capture contract. `SDL_UpdateTexture` is a simple baseline; SDL documentation recommends considering locking for frequent texture updates. No production code or dependencies were changed.

Local macOS tests: ARM64, Python 3.13.7 and 3.9.6, SDL 3.4.22, SDL_image 3.4.10. Hidden dummy/software renderer, 450×800, VSync reported 0. Each Python environment successfully uploaded three synthetic YUY2 frames at each rotation (0/90/270), with logical mirrored quadrant red-channel samples `[98, 28, 239, 157]` and black margins. Three compressed synthetic JPEG uploads decoded via SDL3_image and verified center RGB `(133, 209, 196)` and black margins. The JPEG test uses a simulated MJPG surface prefix containing the existing fixture's compressed bytes. These are functional checks, not throughput measurements; no camera was opened. Eleven new hardware-independent tests passed in both Python environments, plus the existing 179 production tests and five camera-probe tests under Python 3.13.7.

```bash
PYTHONPATH=src python3.13 examples/08-sdl3-mirror/preview_mirror.py --self-test
PYTHONPATH=src .venv/bin/python examples/08-sdl3-mirror/preview_mirror.py --self-test
PYTHONPATH=src python3.13 -m unittest discover -s examples/08-sdl3-mirror -q
PYTHONPATH=src .venv/bin/python -m unittest discover -s examples/08-sdl3-mirror -q
PYTHONPATH=src python3.13 -m unittest discover -s examples/07-sdl3-environment -q
PYTHONPATH=src python3.13 -m unittest discover -s tests -q
```

Next: run the target-native synthetic test on Pi SDL 3.2.10/SDL_image 3.2.4, real window and camera on Mac when available, and physical fullscreen Wayland preview on the Pi. Compare six matched C920 profiles using the same ten-second windows as capture-only testing, collecting actual negotiation, acquisition/presentation counts and FPS, conversion/upload/render wall times, CPU and peak RSS. Log color, mirror orientation, visual smoothness and cleanup; assess contain versus cover separately. No optical latency, acceleration, sustained frame rate, physical disconnection, production adapter, target version coverage of new functions or Zero 2 W validation is claimed by the local tests. The official SDL API references and relevant Raspberry Pi forum discussions are linked in the experiment README.


##### First physical mirror preview and latency investigation (2026-12-15)

User-provided physical Pi 3B+ result: Python 3.13.5, SDL 3.2.10, SDL_image 3.2.4, Wayland/OpenGL, VSync 0, C920 device index 0/mode 22, requested and negotiated 1280×720 MJPG at 15 FPS, first returned surface MJPG. Used `--fullscreen --duration 20 --fit cover`. Initial output reported 450×800 before fullscreen presentation; the user visually confirmed that cover filled the physical screen. Final output dimensions were not reported. The user observed approximately two seconds of visual delay and insufficient fluidity, and confirmed return to the desktop after interrupting the test with Ctrl+C. This is a qualitative observation, not a calibrated latency measurement. The original tool printed `Interrupted; native resources released.` but did not print a benchmark summary for interrupted runs. Consequently no numeric presentation FPS, stage timing, CPU or RSS is available; no cause of the lag is established. Basic physical preview and desktop restoration are verified for this profile; temporal performance is not acceptable yet.

The experiment was updated to report cumulative FPS and stage timings approximately every five seconds and preserve a partial summary on first Ctrl+C during the capture loop (exit 130, not a full-duration success). A new relative capture delay metric compares elapsed host acquisition time with elapsed nonzero monotonic camera timestamps, without assuming a common clock epoch. It indicates change relative to the first valid acquisition, not absolute frame age, queue length or optical latency. Invalid/regressing timestamps make the metric unavailable. This instrumentation does not change capture mode, queue policy, pixel conversion or renderer. Fourteen simulated tests passed on Mac Python 3.13.7 and 3.9.6 (three additional checks for interruption and timestamp metrics); the existing 179 production tests and native synthetic mirror test also passed under Python 3.13.7. The revised diagnostic still needs physical Pi testing.

Next: compare mode 22 again with 640×480 YUY2 (98) and MJPG (97), all at 15 FPS using fullscreen cover, ten-second windows, same lighting and the same graphics backend. Compare acquisition/presentation rates, conversion, texture upload and render timings, and relative capture delay. Observe visual lag separately. An SDL camera FIFO can accumulate older frames or drop upcoming frames when frames are not returned promptly; see [SDL frame release documentation](https://wiki.libsdl.org/SDL3/SDL_ReleaseCameraFrame). Related Raspberry Pi [USB webcam MJPEG discussion](https://forums.raspberrypi.com/viewtopic.php?p=2165457) provides device-format context, not a diagnosis of the observed delay. Evaluate a latest-frame policy or more efficient native YUV path only after baseline measurements; no production changes or additional dependencies are required for diagnosis.


##### Fullscreen Wayland mirror benchmark — three 15 FPS profiles (2026-12-15)

User-provided results from the Pi 3B+/C920 with Python 3.13.5, SDL 3.2.10, SDL_image 3.2.4, V4L2 camera, Wayland video, OpenGL renderer and VSync reported 0. Each run used `--fullscreen --fit cover --duration 10` (rotation 0), displayed at a final reported output of 900×1600, negotiated its exact advertised mode, and completed with `reason=duration_reached`. Initial output was 450×800 before fullscreen configuration. The application acquired and presented the same number of frames in each run; this does not include frames discarded internally by the camera/SDL or prove physical monitor delivery of every presentation.

| Measurement | Index 98: 640×480 YUY2 | Index 97: 640×480 MJPG | Index 22: 1280×720 MJPG |
|---|---:|---:|---:|
| Requested / negotiated FPS | 15 / 15 | 15 / 15 | 15 / 15 |
| Acquired / presented | 109 / 109 | 95 / 95 | 85 / 85 |
| Elapsed (s) | 10.094 | 10.126 | 10.037 |
| Acquisition FPS (first-last) | 11.14 | 9.67 | 8.61 |
| Presentation FPS (first-last) | 10.94 | 9.50 | 8.62 |
| Mean presented FPS (whole window) | 10.80 | 9.38 | 8.47 |
| First presentation delay (ms) | 218.2 | 232.5 | 297.1 |
| Mean conversion (ms) | 6.18 | 10.24 | 29.20 |
| Mean texture upload (ms) | 2.62 | 2.59 | 8.08 |
| Mean draw + present (ms) | 81.08 | 90.60 | 77.29 |
| Sum of the three mean stage durations (ms) | 89.88 | 103.43 | 114.57 |
| Relative capture delay, end / max (ms) | 494.5 / 844.6 | 585.4 / 928.4 | 755.4 / 967.4 |
| Process CPU (% of one core) | 11.46 | 13.75 | 33.27 |
| Process peak RSS (MiB) | 98.83 | 100.17 | 113.74 |

All corresponding capture-only runs previously delivered about 15 FPS after startup. In the live preview none reached nominal delivery. The draw/present stage alone exceeded the 66.67 ms nominal per-frame budget for every mode and accounted for roughly 90%, 88%, and 67% of the measured stage sums, respectively. HD MJPG decoding/conversion and upload also cost more than the 480p profiles. The greatest measured wall-time cost is in the graphics stage, not the acquisition-only path. This does not identify a specific GPU, driver or compositor failure, nor show the true GPU execution time: SDL may batch drawing until presentation. Low measured process CPU does not establish low total system CPU/GPU use. The reported renderer name does not independently prove hardware acceleration. Positive relative capture delay changes are consistent with increased frame age, not a direct measurement of absolute backlog or optical latency. The user did not provide new subjective latency or smoothness observations for these three runs.

The preview now separately reports `mean_draw_ms` (output size query, geometry, clear and draw submission) and `mean_present_call_ms` (wall time inside SDL_RenderPresent), retaining `mean_render_present_ms` as their sum. The instrumentation does not force a flush, change graphics backends or alter the pixel pipeline. Fifteen simulated preview tests passed under macOS Python 3.13.7 and 3.9.6, and the 179 production tests plus native synthetic mirror test passed under Python 3.13.7. Physical verification of the new instrumentation is pending. See [SDL rendering presentation](https://wiki.libsdl.org/SDL3/SDL_RenderPresent), [batching](https://wiki.libsdl.org/SDL3/SDL_FlushRenderer), and [renderer selection](https://wiki.libsdl.org/SDL3/SDL_HINT_RENDER_DRIVER). Related Raspberry Pi forum [Wayland/KMS rendering comparison on Pi 5](https://forums.raspberrypi.com/viewtopic.php?t=359190) and [OpenGL fullscreen performance on Pi 3](https://forums.raspberrypi.com/viewtopic.php?t=257692) are contextual reports, not evidence of the cause on our tested device.

Next controlled comparison: keep C920 mode 98, cover, 15 FPS and ten-second windows, test Wayland/OpenGL at 450×800 windowed versus 900×1600 fullscreen; then Wayland/OpenGL ES 2 fullscreen via `SDL_RENDER_DRIVER=opengles2` if available. Verify actual renderer and final output each time. If presentation remains slow, compare SDL3 KMSDRM in a separate recovered desktop-stop session, keeping logical output size/fit/camera mode fixed. No runtime migration, new dependency, frame-dropping policy or production code change is implied by these results.


##### Graphics-stage comparison: Wayland windowed versus fullscreen (2026-12-15)

User-provided results from the physical Pi 3B+/C920, Python 3.13.5, SDL 3.2.10, SDL_image 3.2.4, V4L2 camera, Wayland video. All three runs used camera 0 / format 98 (640×480 YUY2 at 15 FPS), cover fit, rotation 0, and requested ten-second windows. VSync was reported as 0 in each run. The user specifically confirmed that the first, windowed run looked the most fluid and behaved like a mirror, despite the smaller image. No calibrated scene-to-display latency measurement was performed.

| Measurement | OpenGL windowed | OpenGL fullscreen | OpenGL ES 2 fullscreen |
|---|---:|---:|---:|
| Initial / final output | 450×800 / 450×800 | 450×800 / 900×1600 | 450×800 / 900×1600 |
| Acquired / presented | 148 / 148 | 109 / 109 | 105 / 105 |
| Elapsed (s) | 10.009 | 10.085 | 10.063 |
| Acquisition FPS (first-last) | 15.00 | 11.12 | 10.73 |
| Presentation FPS (first-last) | 15.01 | 10.91 | 10.54 |
| Mean presented FPS (whole window) | 14.79 | 10.81 | 10.43 |
| First presentation delay (ms) | 216.3 | 186.3 | 194.3 |
| Mean conversion (ms) | 5.77 | 6.18 | 6.19 |
| Mean texture upload (ms) | 2.98 | 2.61 | 3.11 |
| Mean draw + present (ms) | 1.67 | 81.31 | 84.14 |
| Mean draw submission (ms) | 0.23 | 0.22 | 0.23 |
| Mean SDL_RenderPresent call (ms) | 1.44 | 81.08 | 83.91 |
| Relative capture delay, end / max (ms) | 2.0 / 6.7 | 449.1 / 860.3 | 493.1 / 903.9 |
| Process CPU (% of one core) | 16.92 | 11.44 | 11.62 |
| Process peak RSS (MiB) | 98.84 | 98.86 | 96.95 |

All runs reached the requested duration and negotiated the exact requested mode. At 450×800 windowed, the tested Python/SDL3 pipeline reached nominal 15 FPS delivery, with very small relative capture-delay changes and positive subjective mirror behavior. At fullscreen 900×1600 (four times the output pixels), the OpenGL `SDL_RenderPresent` call took about 56.3 times longer while mean draw submission, conversion and upload changed only slightly. OpenGL ES 2 fullscreen did not improve measured throughput or presentation time. These observations localize the observed wall-time bottleneck to graphics presentation under tested fullscreen Wayland conditions; resolution, fullscreen/compositor behavior, driver and GPU effects have not been isolated individually. Draw calls may be batched until presentation, so API timings are not separate GPU execution timings. The measured relative capture-delay values are changes from the first acquisition, not total optical latency or a queue size. Process CPU does not represent system or GPU utilization. The results do not prove optimal camera settings, hardware acceleration, or compatibility with Zero 2 W.

Next: keep camera 0/format 98, cover, 15 FPS and ten-second duration; compare direct SDL3 KMSDRM with Wayland fullscreen while maintaining the same logical output size via rotation 90° on the previously observed 1600×900 physical KMSDRM output. Verify the actual output/renderer, perceived mirror behavior, split stage timings, available system memory, and desktop restoration. Schedule a recovery timer before stopping the display manager using the previously verified SDL2 recovery procedure. SDL3 driver availability and behavior are not presumed from SDL2. The [KMSDRM preview procedure](../examples/08-sdl3-mirror/README.md#kmsdrm-comparison-with-desktop-recovery) records the planned test. No code, boot configuration, renderer policy or camera contract changes were made for this evidence update.


##### First SDL3 KMSDRM mirror preview — mode change observed (2026-12-15)

User-provided result: physical Pi 3B+, C920 camera 0 / format 98 (640×480 YUY2, 15 FPS), Python 3.13.5, SDL 3.2.10, SDL_image 3.2.4, native V4L2, KMSDRM/OpenGL, VSync 0, fullscreen cover, rotation 90°, requested ten-second window. Exact camera mode negotiated. The user reported excellent visual fluidity and generally correct mirror presentation, with slight vertical distortion. Desktop restoration and system-memory results were not supplied for this specific test.

| Measurement | Wayland/OpenGL fullscreen | KMSDRM/OpenGL fullscreen |
|---|---:|---:|
| Initial output | 450×800 | 1600×900 |
| Final renderer output | 900×1600 | 1280×960 |
| Logical final output after rotation | 900×1600 | 960×1280 |
| Acquired / presented | 109 / 109 | 148 / 148 |
| Elapsed (s) | 10.085 | 10.005 |
| Acquisition FPS (first-last) | 11.12 | 15.00 |
| Presentation FPS (first-last) | 10.91 | 15.10 |
| Mean presented FPS (whole window) | 10.81 | 14.79 |
| First presentation delay (ms) | 186.3 | 247.9 |
| Mean conversion (ms) | 6.18 | 8.43 |
| Mean texture upload (ms) | 2.61 | 3.15 |
| Mean draw + present (ms) | 81.31 | 2.46 |
| Mean draw submission (ms) | 0.22 | 0.31 |
| Mean SDL_RenderPresent call (ms) | 81.08 | 2.15 |
| Relative capture delay, end / max (ms) | 449.1 / 860.3 | 0.7 / 14.8 |
| Process CPU (% of one core) | 11.44 | 21.36 |
| Process peak RSS (MiB) | 98.86 | 98.32 |

The initial direct SDL3 mirror run completed at nominal 15 FPS and reduced presentation-call wall time by 97.3% compared with the measured Wayland fullscreen run. However, the renderer output changed from 1600×900 to 1280×960 during the KMSDRM run; the resulting logical portrait aspect ratio is 3:4 instead of 9:16. This makes the comparison non-equivalent (about 14.7% fewer output pixels, different aspect ratio and rotation). The result establishes direct preview feasibility and supports the dedicated-profile direction; it does not isolate the compositor-only cause, certify the native display output, quantify optical latency or validate HD/30 FPS. Monitor scaling of a mismatched aspect ratio could explain the reported vertical distortion, but the actual active HDMI timing and monitor scaling were not independently measured in this run.

SDL [3.4.22 release notes](https://github.com/libsdl-org/SDL/releases/tag/release-3.4.22) identify a fix for using the current mode in fullscreen desktop windows on KMSDRM ([upstream change](https://discourse.libsdl.org/t/sdl-use-the-current-video-mode-for-fullscreen-desktop-windows-on-kmsdrm/70128)). This is consistent with the observed older SDL 3.2.10 behavior, not proof of the exact cause. Related Raspberry Pi [aspect-ratio discussion](https://forums.raspberrypi.com/viewtopic.php?t=382150) describes display distortion due to mismatched output aspect ratio. No SDL upgrade, firmware settings or forced system HDMI mode is currently required.

The standalone preview was updated only for fullscreen KMSDRM to query SDL's current primary display mode before creating the window, select an advertised fullscreen mode with exactly the same width and height, create the initial window at those dimensions and set the explicit mode before entering fullscreen. A different-size closest match fails instead of silently selecting it. Final logs compare the SDL-reported current display mode and renderer output against the original dimensions (`native_output_match`); a mismatch returns failure for a completed run. This check does not establish the monitor's factory native timing, physical scaling or refresh equivalence. Wayland/windowed behavior and production gallery remain unchanged. Reference: [current display mode](https://wiki.libsdl.org/SDL3/SDL_GetCurrentDisplayMode), [closest fullscreen mode](https://wiki.libsdl.org/SDL3/SDL_GetClosestFullscreenDisplayMode), [fullscreen mode](https://wiki.libsdl.org/SDL3/SDL_SetWindowFullscreenMode) and [window sync](https://wiki.libsdl.org/SDL3/SDL_SyncWindow), all SDL 3.2 APIs.

Verification: 21 simulated preview tests passed on macOS Python 3.13.7 and 3.9.6 (six additional mode selection/cleanup/verification tests); the 179 production tests and native synthetic mirror test passed. Real SDL3 KMSDRM mode preservation cannot be verified on Mac. Next repeat exactly mode 98 using the updated preview with the verified desktop recovery timer; expect original/requested/final mode and output to match 1600×900 if that is the original current mode. Confirm physical orientation, no visible distortion, perceived fluidity and return to desktop. If this passes, test 720p MJPG 15/30 FPS (modes 22/19) without changing the graphics configuration; compare performance before choosing a production mirror profile.

##### SDL3 KMSDRM mirror preview — original mode preserved (2026-12-15)

User-provided physical Pi 3B+/C920 retest with the explicit fullscreen mode workaround: Python 3.13.5, SDL 3.2.10, SDL_image 3.2.4, V4L2, KMSDRM/OpenGL, VSync 0, camera 0 / format 98 (640×480 YUY2, 15 FPS), fullscreen cover, rotation 90°, ten-second duration. Original and requested display mode were both 1600×900 at 59.97 Hz; the final SDL display mode and renderer output remained 1600×900, with `native_output_match=true`. Logical portrait output is 900×1600, matching the previous fullscreen Wayland test in pixel count and logical aspect ratio. The exact requested camera mode was negotiated.

| Measurement | Wayland/OpenGL fullscreen | KMSDRM before fix | KMSDRM after fix |
|---|---:|---:|---:|
| Final renderer output | 900×1600 | 1280×960 | 1600×900 |
| Logical final output | 900×1600 | 960×1280 | 900×1600 |
| Acquired / presented | 109 / 109 | 148 / 148 | 148 / 148 |
| Elapsed (s) | 10.085 | 10.005 | 10.014 |
| Acquisition FPS (first-last) | 11.12 | 15.00 | 15.01 |
| Presentation FPS (first-last) | 10.91 | 15.10 | 15.04 |
| Mean presented FPS (whole window) | 10.81 | 14.79 | 14.78 |
| First presentation delay (ms) | 186.3 | 247.9 | 242.6 |
| Mean conversion (ms) | 6.18 | 8.43 | 8.47 |
| Mean texture upload (ms) | 2.61 | 3.15 | 3.25 |
| Mean draw + present (ms) | 81.31 | 2.46 | 2.23 |
| Mean draw submission (ms) | 0.22 | 0.31 | 0.31 |
| Mean SDL_RenderPresent call (ms) | 81.08 | 2.15 | 1.92 |
| Relative capture delay, end / max (ms) | 449.1 / 860.3 | 0.7 / 14.8 | -0.4 / 5.0 |
| Process CPU (% of one core) | 11.44 | 21.36 | 21.43 |
| Process peak RSS (MiB) | 98.86 | 98.32 | 98.61 |

The corrected run completed at nominal 15 FPS with consistent application acquisition/presentation counts and the expected SDL output dimensions. The mean presentation-call wall time was 42.2 times lower than the fullscreen Wayland result (97.6% reduction), while the logical output pixel count and camera profile matched. Rotation and graphics backend are still different, so the comparison does not isolate the compositor alone. The 5.0 ms maximum relative delay change is not optical latency; acquisition/presentation counts do not certify physical monitor delivery or camera-internal losses. Peak RSS increased by 0.29 MiB versus the initial direct run. The logs verify original-mode preservation in SDL, not the monitor's factory timing or visual proportions. The user has not yet reported visual distortion, subjective fluidity or desktop restoration for this corrected run; system memory and swap were not supplied. No production changes were made.

Next, confirm the corrected run's physical proportions, smoothness and desktop restoration. Compare C920 mode 22 (1280×720 MJPG 15 FPS) and mode 19 (1280×720 MJPG 30 FPS) using the same direct OpenGL backend, original-mode verification, rotation 90°, cover fit and ten-second windows, with the previously verified desktop recovery procedure. Recheck discovery indices if the camera reconnects. Record the actual negotiated mode, presentation FPS, conversion/upload/presentation wall time, relative delay, CPU/RSS and visual quality. The 30 FPS capture-only result was 27.26 FPS, so compare against measured delivery as well as its nominal rate. These are short feasibility tests, not selection of a production default or confirmation of inexpensive webcam / Zero 2 W support.

##### SDL3 KMSDRM mirror preview — HD profile comparison (2026-12-15)

User-provided physical Pi 3B+/C920 results: Python 3.13.5, SDL 3.2.10, SDL_image 3.2.4, V4L2, KMSDRM/OpenGL, VSync 0, fullscreen cover and rotation 90°, ten-second windows. Camera 0, format 22 (1280×720 MJPG 15 FPS) and format 19 (1280×720 MJPG 30 FPS) both negotiated the exact advertised mode and returned MJPG surfaces. Original/requested/final SDL display modes were 1600×900 at 59.97 Hz; final renderer output was 1600×900 and `native_output_match=true` for both runs. Logical output was 900×1600, matching the corrected mode-98 reference. Both completed their requested duration.

| Measurement | Mode 98: 640×480 YUY2 15 FPS (reference) | Mode 22: 1280×720 MJPG 15 FPS | Mode 19: 1280×720 MJPG 30 FPS |
|---|---:|---:|---:|
| Acquired / presented | 148 / 148 | 147 / 147 | 218 / 218 |
| Elapsed (s) | 10.014 | 10.000 | 10.025 |
| Acquisition FPS (first-last) | 15.01 | 15.00 | 22.04 |
| Presentation FPS (first-last) | 15.04 | 15.08 | 22.13 |
| Mean presented FPS (whole window) | 14.78 | 14.70 | 21.75 |
| First presentation delay (ms) | 242.6 | 308.7 | 220.2 |
| Mean conversion (ms) | 8.47 | 28.98 | 29.32 |
| Mean texture upload (ms) | 3.25 | 12.21 | 12.19 |
| Mean draw + present (ms) | 2.23 | 1.85 | 1.02 |
| Mean draw submission (ms) | 0.31 | 0.23 | 0.23 |
| Mean SDL_RenderPresent call (ms) | 1.92 | 1.61 | 0.78 |
| Sum of three mean pipeline stage durations (ms) | 13.95 | 43.04 | 42.53 |
| Relative capture delay, end / max (ms) | -0.4 / 5.0 | -1.1 / 25.4 | 274.7 / 287.8 |
| Process CPU (% of one core) | 21.43 | 63.21 | 93.14 |
| Process peak RSS (MiB) | 98.61 | 113.41 | 113.48 |

The two HD runs use identical capture dimensions and encoding; the requested rate differs. At 15 FPS HD, the pipeline delivered approximately the negotiated rate without material growth of relative capture-delay at the end of the run. It used 2.95 times the process CPU and 14.80 MiB more peak RSS than the corrected VGA/YUY2 reference; resolution and encoding differ in that comparison. At 30 FPS HD, the measured application presentation rate (22.13 FPS first-to-last) was below both nominal 30 FPS and the previous separate capture-only delivery rate (27.26 FPS). Conversion (including MJPG decode and RGBA normalization) and texture upload together averaged 41.51 ms at 30 FPS, exceeding the nominal 33.33 ms frame interval even before drawing/presentation. Unlike the fullscreen Wayland results, SDL_RenderPresent wall time is small in all three direct-mode runs. Relative capture-delay increased by 274.7 ms over the HD/30 FPS run, suggesting an accumulating delay relative to its first acquisition, not a measured physical end-to-end latency or absolute queue age. Consistent application frame counts cannot establish absence of upstream frame drops. Process CPU is expressed relative to one core, not total system CPU/GPU load. Short runs do not establish thermal, memory or long-term stability, and no system available-memory/swap measurements were supplied.

Recommendation for review, not an approved default or production requirement: a low-resource candidate of 640×480 YUY2 at 15 FPS and an HD candidate of 1280×720 MJPG at 15 FPS where the device advertises these settings. A 30 FPS HD candidate is not recommended with this baseline pipeline on the tested Pi. Select by actual camera capabilities, not C920-specific indices or board identity. Retain proportion-preserving presentation; cover intentionally crops landscape source content on portrait output. No claim of a visual-quality improvement or absence of distortion is made from log data alone. User confirmation of physical proportions, subjective smoothness/quality and desktop restoration for the corrected and HD runs remains pending, along with physical Mac camera, inexpensive webcam, Zero 2 W and long-term/integrated operation testing.

Follow-up user observation: the vertical distortion is no longer visible and the image looks correct after the explicit display-mode fix. No substantial visual quality difference between the tested VGA and HD profiles was apparent during these short previews; the user noted that a longer, more detailed comparison may reveal differences. This confirms the corrected visual proportions qualitatively, not optical latency, identical image quality, or sustained performance. The low-resource VGA/15 FPS profile is recommended for initial use, with HD/15 FPS retained as a configurable candidate. Desktop restoration for the corrected/HD runs has not been explicitly confirmed.

Next proposed task: T06.3, SDL3 gallery renderer parity and comparison against the established SDL2 baseline. Keep production SDL2 as the baseline until the new renderer passes existing gallery acceptance criteria and target tests. Do not finalize the Capture frame contract, change camera defaults, adopt a latest-frame policy, or optimize the MJPG/YUV path before reviewing requirements and measured results. No production implementation changes were made.

#### T06.3 — SDL3 gallery adapter implementation and local validation (2026-12-15)

Implemented the opt-in SDL3 gallery renderer using the existing Renderer contract and pure geometry, a lazy ctypes binding module targeting SDL/SDL_image 3.2, the shared SDL_image diagnostic classifier, and `--renderer sdl3` in the composition root and benchmark tool. SDL2 remains the default; its image-error classifier was extracted without changing its classification rules. No camera, capture contract, proximity detector, third-party Python package, or system configuration change. The SDL3 adapter uses renderer properties for texture limits, proportional surface scaling with alpha preservation, exact current-size fullscreen mode selection on KMSDRM, SDL3 boolean error checks, and event-driven redraw and cleanup. The original SDL2 benchmark remains the comparison reference.

Local Mac ARM64 results (SDL 3.4.22 / SDL_image 3.4.10):

- 201 unit tests passed on Python 3.13.7 and 3.9.6 (22 additional renderer/composition tests); 11 benchmark tests, 5 SDL3 camera-probe simulation tests and 21 mirror-preview simulation tests also passed on Python 3.13.7.
- The new [native gallery smoke test](../examples/09-sdl3-gallery/README.md) passed under both Python environments with SDL dummy/software. Actual pixels were sampled before presentation: cover/contain/auto, JPEG/PNG, invalid/missing-image preservation, black, transparent PNG scaled from 128×128 to forced 32×32, Escape and rotated 90°/270° quadrants. Software renderer reported zero texture limit; the reduced limit was injected only by the test. No physical screen or camera was used.
- Integrated `python -m art_mirror --renderer sdl3 --windowed` under dummy/software with a temporary 0.5-second sequential/auto config presented six alternating fixture images in three seconds, no error logs, and returned 130 on SIGINT. Native Cocoa attempt in the managed Mac execution environment terminated with SIGABRT (-6) during `SDL_InitSubSystem`: the crash stack shows Cocoa_RegisterApp / NSApplication initialization / RegisterApplication before window creation. An isolated SDL3 video-init probe reproduced the abort. No visible Cocoa success is claimed; run the gallery from the user's normal desktop Terminal where previous SDL examples worked.

Commands:

```bash
PYTHONPATH=src python3.13 -m unittest discover -s tests -q
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -q
PYTHONPATH=src python3.13 examples/09-sdl3-gallery/verify_renderer.py
PYTHONPATH=src .venv/bin/python examples/09-sdl3-gallery/verify_renderer.py
PYTHONPATH=src python3.13 -m unittest discover -s examples/04-gallery-benchmark -q
PYTHONPATH=src python3.13 -m unittest discover -s examples/07-sdl3-environment -q
PYTHONPATH=src python3.13 -m unittest discover -s examples/08-sdl3-mirror -q
```

Next: run the native smoke test on the actual Pi SDL 3.2.10 / SDL_image 3.2.4 runtime, visually inspect the integrated gallery under Wayland and KMSDRM, and compare equivalent 150-second/2-second-interval benchmark runs, including the existing oversized JPEG, fit modes, clean exit and desktop restoration. Use the separately documented recovery procedure with sufficient timer duration before stopping the desktop. Physical Cocoa/Pi execution, acceleration, resource usage and parity are not established by dummy testing. T06.3 remains open; adoption of SDL3 as the default is conditional on review and target evidence.

##### SDL3 Wayland startup size (2026-12-15)

The user reported a visible small image during approximately the first second of the integrated SDL3 gallery startup on Raspberry Pi/Wayland, followed by fullscreen output. This confirms visible gallery startup but not all gallery acceptance criteria. No new SDL logs or measurements were supplied. The adapter previously requested the 450×800 development-window dimensions even when creating a Wayland fullscreen window. Asynchronous fullscreen configuration is a plausible explanation, consistent with the earlier preview's initial 450×800 versus final 900×1600 output, but the exact cause of this visual transition has not been established.

The SDL3 Wayland fullscreen path now queries the primary display's desktop bounds using SDL_GetDisplayBounds (logical window coordinates), requests those dimensions at SDL_CreateWindow with fullscreen already set, and retains SDL_SyncWindow before renderer creation. Actual draw geometry still uses SDL_GetRenderOutputSize; the desktop bounds are not assumed to be physical pixels. Invalid/failed bounds queries return a diagnostic instead of using the development window in fullscreen. No new sleep, display mode change, camera operation, SDL2 change, KMSDRM change or windowed behavior change. See [SDL_GetDisplayBounds](https://wiki.libsdl.org/SDL3/SDL_GetDisplayBounds), [window size versus pixels](https://wiki.libsdl.org/SDL3/SDL_GetWindowSize), and [SDL Wayland fullscreen synchronization discussion](https://github.com/libsdl-org/SDL/issues/11399).

Five additional simulated tests cover the requested fullscreen dimensions, ordering of synchronization and renderer creation, logical/physical size distinction, unchanged windowed behavior, and invalid/query-failure handling. All 206 unit tests passed on Mac Python 3.13.7 and 3.9.6; the native SDL3 3.4.22 dummy/software gallery smoke test passed on Python 3.13.7. Physical retest passed on the user’s Pi 3B+ (2026-12-15 19:05:47 local time): SDL 3.2.10, SDL_image 3.2.4, Wayland/OpenGL, ten candidates, 30-second sequential playback, cover, crop limit 40%, rotation 0. The log reported `Wayland fullscreen requested_window=900x1600 (desktop bounds)`, actual renderer output 900×1600 and maximum texture dimensions 2048×2048. Renderer initialization and first artwork presentation were logged in the same wall-clock second; the user visually confirmed correct startup without the previous small-image transition. No precise startup latency is inferred from second-resolution logs. This verifies the reported startup issue on this configuration; multiple cold starts, complete collection playback, texture-limit resizing, shutdown and comparable resource benchmarks remain to be verified. Next, run the 150-second, two-second interval accelerated gallery benchmark with `--renderer sdl3`, matching the prior Wayland SDL2 collection and settings.

##### SDL3 accelerated Wayland gallery benchmark (2026-12-15)

User-provided Raspberry Pi 3B+ ARM64 benchmark: Python 3.13.5, kernel 6.18.65+rpt-rpi-v8, SDL 3.2.10 / SDL_image 3.2.4, Wayland/OpenGL, 900×1600 output, rotation 0, cover fit, 40% auto-crop limit (inactive), 2048×2048 maximum texture, sequential order, two-second interval, one-second sampling. Both runs below use the same requested duration/configuration and reported output/renderer; the SDL2 reference is the earlier T04.4 accelerated Wayland run. System memory and swap differed before launch, so the two runs are not identical system-load controls.

| Measurement | SDL2 baseline | SDL3 candidate |
|---|---:|---:|
| Elapsed time (s) | 150.002 | 150.002 |
| Samples | 151 | 151 |
| Presentations / changes | 69 / 68 | 69 / 68 |
| Required changes | 50 | 50 |
| Consecutive repeats / invalid images / error logs | 0 / 0 / 0 | 0 / 0 / 0 |
| CPU, mean (% of one core) | 6.827 | 8.080 |
| CPU, windows with presentations | 11.915 | 14.055 |
| CPU, windows without presentations | 2.513 | 2.969 |
| RSS first presentation sample / last (MiB) | 96.10 / 113.20 | 92.77 / 110.25 |
| Sampled RSS range (MiB) | 96.03–125.06 | 92.77–147.19 |
| Sampled peak RSS (MiB) | 130.63 | 147.19 |
| System available RAM before / minimum / after (MiB) | 594.45 / 464.77 / 512.10 | 643.27 / 502.02 / 588.76 |
| System swap before / maximum / after (MiB) | 0 / 0 / 0 | 18.63 / 18.63 / 18.63 |
| Shutdown | SIGINT; exit 130 | SIGINT; exit 130 |
| Run criteria met | true | true |

SDL3 passed the accelerated Wayland run criteria with identical presentation/change counts and zero reported errors or invalid images. Mean process CPU increased by 1.253 percentage points of one logical core (18.4% relative to the SDL2 result); sampled peak RSS increased by 16.56 MiB (12.7%), although first-presentation and last RSS were lower by 3.33 and 2.95 MiB respectively. These sampled peak and endpoint values do not establish the cause of the difference or long-term memory behavior. Available system memory was higher by 48.82 MiB before launch and 37.25 MiB at the minimum reading; these system-wide values do not establish lower SDL3 memory usage. System swap was already 18.63 MiB before the SDL3 process launched and did not increase in the sampled run. Do not claim zero swap or infer process-specific swap from these data. Workload included accelerated transitions, so CPU windows without logged presentations are not exact idle measurements. The report does not certify physical appearance of each image, the specific oversized-image resize log, desktop restoration, complete cycle ordering, thermal behavior, or Zero 2 W support.

Next: compare SDL3 KMSDRM at 1600×900 physical output, rotation 90°, equivalent two-second/150-second workload with the previous SDL2 KMSDRM reference (69 changes, 8.847% one-core CPU, 130.39 MiB sampled peak RSS). Use the verified desktop recovery procedure with a timer of at least five minutes, explicitly restore the desktop and confirm its appearance. Run a normal-interval stability benchmark after accelerated comparison. Assess the specific oversized artwork and actual visual output separately; no production code or default renderer changes were made.

##### SDL3 accelerated KMSDRM gallery benchmark (reported 2026-12-16)

User-provided Raspberry Pi 3B+ ARM64 result: Python 3.13.5, kernel 6.18.65+rpt-rpi-v8, SDL 3.2.10 / SDL_image 3.2.4, KMSDRM/OpenGL, 1600×900 physical renderer output, rotation 90° (900×1600 logical portrait), 2048×2048 texture limit, sequential order, cover fit, inactive 40% auto-crop limit, two-second interval, one-second samples. Compared with the preceding accelerated SDL2 KMSDRM and SDL3 Wayland runs:

| Measurement | SDL2 KMSDRM | SDL3 KMSDRM |
|---|---:|---:|
| Elapsed time (s) | 150.002 | 150.002 |
| Samples | 151 | 151 |
| Presentations / changes | 70 / 69 | 69 / 68 |
| Required changes | 50 | 50 |
| Consecutive repeats / invalid images / error logs | 0 / 0 / 0 | 0 / 0 / 0 |
| CPU, mean (% of one core) | 8.847 | 10.340 |
| CPU, windows with presentations | 13.553 | 14.376 |
| CPU, windows without presentations | 4.710 | 6.921 |
| RSS first presentation sample / last (MiB) | 95.84 / 113.17 | 92.47 / 109.61 |
| Sampled RSS range (MiB) | 95.84–124.99 | 92.44–135.11 |
| Sampled peak RSS (MiB) | 130.39 | 146.48 |
| System available RAM before / minimum / after (MiB) | 693.97 / 558.00 / 624.75 | 677.17 / 539.87 / 600.20 |
| System swap before / maximum / after (MiB) | 0 / 0 / 0 | 0 / 0 / 0 |
| Shutdown | SIGINT; exit 130 | SIGINT; exit 130 |
| Run criteria met | true | true |

SDL3 passed the accelerated KMSDRM criteria and reported the expected output without errors. Relative to SDL2 KMSDRM, mean CPU increased by 1.493 percentage points of one core and sampled peak RSS by 16.09 MiB; first and last RSS decreased by 3.37 and 3.56 MiB. Compared with SDL3 Wayland, direct KMSDRM used 2.260 percentage points more process CPU, had a 0.71 MiB smaller sampled peak RSS, and had 37.85 MiB more minimum available system memory. System swap was zero throughout this direct run; the Wayland run had 18.63 MiB of pre-existing system swap that remained unchanged. Background memory states differ; these observations do not isolate the cause of peak allocation, CPU cost or system memory deltas. Sampling windows without a logged presentation are not exact idle measurements. The log alone cannot establish physical appearance, complete cycle order, particular texture resize, actual desktop restoration, long-term stability or compatibility with Zero 2 W.

The normal-interval run was proposed next; its result is recorded below. Visual proportions, desktop restoration and specific oversized-image verification are separate from the benchmark summary.

##### SDL3 normal-interval KMSDRM gallery benchmark (reported 2026-12-16)

User-reported Raspberry Pi 3B+ ARM64 result: Python 3.13.5, kernel 6.18.65+rpt-rpi-v8, SDL 3.2.10 / SDL_image 3.2.4, KMSDRM/OpenGL, physical output 1600×900, rotation 90° (900×1600 logical portrait), 2048×2048 texture limit, sequential order, cover fit, inactive 40% auto-crop limit, 30-second interval, one-second samples. Requested duration 1800 seconds. No minimum changes explicitly configured (required_changes=0).

| Measurement | SDL3 KMSDRM accelerated (2 s) | SDL3 KMSDRM normal (30 s) |
|---|---:|---:|
| Elapsed time (s) | 150.002 | 1800.003 |
| Samples | 151 | 1796 |
| Presentations / changes | 69 / 68 | 60 / 59 |
| Consecutive repeats / invalid images / error logs | 0 / 0 / 0 | 0 / 0 / 0 |
| CPU, mean (% of one core) | 10.340 | 3.899 |
| CPU, presentation windows | 14.376 | 19.295 |
| CPU, non-presentation windows | 6.921 | 3.367 |
| RSS first presentation sample / last (MiB) | 92.47 / 109.61 | 92.02 / 109.33 |
| Sampled RSS range (MiB) | 92.44–135.11 | 92.02–124.00 |
| Sampled peak RSS (MiB) | 146.48 | 146.24 |
| System available RAM before / minimum / after (MiB) | 677.17 / 539.87 / 600.20 | 648.39 / 556.29 / 642.93 |
| System swap before / maximum / after (MiB) | 0 / 0 / 0 | 0 / 0 / 0 |
| Shutdown | SIGINT; exit 130 | SIGINT; exit 130 |
| Run criteria met | true | true |

The normal-interval run completed the requested duration and observed 60 presentations (59 changes), exceeding 50 changes even though no explicit minimum was configured. Mean process CPU was 6.441 percentage points lower than the accelerated SDL3 KMSDRM workload; the change interval differs, so this is not a renderer optimization measurement. Sampled peak RSS was 0.24 MiB lower, final RSS increased by 17.31 MiB versus the first presentation sample, and system available memory decreased by 5.46 MiB from start to finish. No swap was used. These aggregate figures are consistent with bounded resource use over this run but do not establish absence of a memory leak; a sample time series or longer tests are needed to assess trends. Non-presentation sampling windows are not exact idle measurements.

For context, the earlier 30-minute SDL2 Wayland benchmark recorded 59 changes, 0.642% one-core mean CPU, 0.167% non-presentation CPU, 130.78 MiB sampled peak RSS and 488.94 MiB minimum system available RAM, with zero swap. The SDL3 KMSDRM result differs by +3.257 percentage points mean CPU, +15.46 MiB peak RSS and +67.35 MiB minimum available system RAM. This is not an equivalent-backend SDL version comparison; the display stack and background system memory differ. Do not attribute the deltas solely to SDL3.

Normal-interval SDL3 KMSDRM resource/functional benchmark complete. The user additionally confirmed that all images displayed correctly during the 30-minute run. Desktop restoration for the SDL3 run, full Mac/Pi parity, detailed image validation, physical Zero 2 W testing and the final SDL3 production migration decision remain pending. No code/default change is implied by the benchmark.

#### T06.1 — Capture contract implementation (2026-12-16)

The user approved the backend-independent capture design. Added `src/art_mirror/capture.py` with a Capture Protocol, CaptureError, PixelFormat.RGBA32, and a frozen VideoFrame enforcing positive integer dimensions, valid RGBA32 pitch and exact buffer length, immutable bytes, and a nonnegative integer monotonic acquisition timestamp. Frame representation omits pixel data. The class retains an already-owned bytes object rather than copying it again; it does not perform native acquisition or enforce the concrete adapter lifecycle.

Added `tests/test_capture.py`: fourteen frame tests for tightly packed/padded frames, invalid input, immutable ownership, source mutation and safe representation, and six test-double examples of documented lifecycle/no-frame/failure/shutdown behavior. These tests contain no native camera or SDL calls. All 20 new tests and the complete 226-test suite (including the 206 existing tests) passed on Mac Python 3.13.7; the full suite also passed on Python 3.9.6.

```bash
PYTHONPATH=src python3.13 -m unittest discover -s tests -p test_capture.py -v
PYTHONPATH=src python3.13 -m unittest discover -s tests -q
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -q
```

No actual capture adapter, device/profile negotiation, event routing, camera permission/disconnection, native buffer copying, camera throughput or integrated video behavior has been verified by this task. No change to the gallery renderer, configuration, CLI, Raspberry Pi, or ongoing benchmark. Next: review the isolated SDL3Capture adapter and measure real owned-buffer acquisition on the target, separately from gallery operation.

#### T06.5a — Camera mode selection (2026-12-16)

The user approved HD-first automatic selection with lower-resolution fallback and requested future manual selection of supported resolutions from interactive mirror settings. Added `src/art_mirror/captures/profiles.py` and `tests/test_camera_profiles.py`. Automatic ranking prefers native 1280×720 at 15 FPS (MJPG then YUY2), then 640×480 at 15 FPS (YUY2 then MJPG), then other eligible modes. The lightweight profile limits dimensions to 640×480. Both accept 10–15 FPS and a minimum of 320×180, exclude untested encodings, preserve the original mode/color space and rational rate, and reject empty or unsupported capability sets. Other valid modes rank by rate, area, encoding priority and stable tie-breaks. A device exposing only 30 FPS is not yet supported under this policy. The rank operation returns all eligible modes without mutating the advertised input, providing a reusable basis for future manual selection.

Nineteen new unit tests passed, including deterministic ranking over permutations. The full 245-test suite passed on Mac Python 3.13.7 and 3.9.6:

```bash
PYTHONPATH=src python3.13 -m unittest discover -s tests -p test_camera_profiles.py -v
PYTHONPATH=src python3.13 -m unittest discover -s tests -q
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -q
```

No native SDL discovery or opening, actual camera compatibility, frame delivery, switching behavior, GUI or application configuration was tested or implemented. The profile logic has not changed the running gallery or Raspberry Pi benchmark. The future manual settings requirement is recorded separately as T18.

#### T06.5b — Standalone SDL3Capture implementation (2026-12-16)

Added native camera bindings, adapter lifecycle, selected/effective native-mode checks, device-specific removal/permission handling, nonblocking acquisition, MJPG decoding, YUY2 conversion, RGBA32 owned copy and resource cleanup. SDL3 common loading/ABI helpers extracted from the gallery renderer without changing its behavior. Standalone capture drains only camera events; an integrated renderer must route those centrally. No automatic retry of a lower mode after an actual open failure yet; auto fallback selects among advertised eligible modes before opening. Unknown encodings and 30-FPS-only cameras remain outside the initial policy.

Twenty-six additional mocked tests passed (271 total) with Mac Python 3.13.7 and 3.9.6, including native discovery list cleanup, exact selected mode, permission denial/timeout/interruption, profile mismatch, no frame vs SDL error, owned/padded RGBA32 copy, lock/unlock, decode/conversion/copy error release, selected-device removal and unrelated removal. The native synthetic conversion diagnostic also passed on both Python versions with SDL 3.4.22 / SDL_image 3.4.10: YUY2 320x240 pitch 1280 and synthetic JPEG 1600x900 pitch 6400; pixel checks passed after source release/overwrite. JPEG size is a conversion-only fixture, not a supported capture profile. Native SDL3 gallery dummy/software smoke tests passed on both versions after the shared helper extraction.

```bash
PYTHONPATH=src python3.13 -m unittest discover -s tests -q
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -q
PYTHONPATH=src python3.13 examples/10-sdl3-capture/verify_capture.py --self-test
PYTHONPATH=src .venv/bin/python examples/10-sdl3-capture/verify_capture.py --self-test
PYTHONPATH=src python3.13 examples/09-sdl3-gallery/verify_renderer.py
PYTHONPATH=src .venv/bin/python examples/09-sdl3-gallery/verify_renderer.py
```

No physical camera was opened in these Mac tests. The adapter's live negotiation, permission behavior, disconnect events, throughput and native-copy cost on actual Mac/Pi hardware remain pending. Next: execute the [standalone diagnostic](../examples/10-sdl3-capture/README.md) for both profiles after the running gallery benchmark, then verify interruption and disconnect separately. No changes to gallery CLI, default renderer, target device, or installed dependencies.

##### Initial physical SDL3Capture negotiation (reported 2026-12-17)

The user ran both 30-second camera diagnostics on the Pi with the C920 and V4L2, without a renderer. Auto selected and reported effective 1280×720 MJPG 15/1 FPS (colorspace 301991328); lightweight selected and reported effective 640×480 YUY2 15/1 FPS (colorspace 554697761). Both were manually interrupted when the user saw only the camera status light and no video; the diagnostic is intentionally capture-only. Both reported capture shutdown completed and interruption, but no completed acquisition metrics or exit status were supplied. The matching selected/effective modes and reported shutdown are confirmed; frame count, FPS, conversion/copy cost, CPU/RSS and unplug/recovery remain unverified.

The diagnostic now prints the expected capture duration, first-frame metadata and a progress line approximately every five seconds, plus a partial summary on interruption if frames were acquired. This is a diagnostic-only change. Repeat both full runs without interrupting; no display window is expected.

##### Physical SDL3Capture acquisition and owned-copy measurements (reported 2026-12-17)

The user completed two 30-second acquisition-only runs on the Raspberry Pi 3B+ with the Logitech C920 and SDL3 V4L2, following the progress-message update. Selected and effective modes matched; first RGBA32 frames confirmed expected dimensions and tightly packed pitch. No renderer/window or image persistence was involved.

| Metric | Auto | Lightweight |
|---|---:|---:|
| Effective mode | 1280×720 MJPG 15/1 | 640×480 YUY2 15/1 |
| RGBA32 pitch (bytes) | 5120 | 2560 |
| Elapsed (s) | 30.002 | 30.004 |
| Frames | 446 | 447 |
| Mean frames/s (includes startup) | 14.87 | 14.90 |
| Delivery frames/s | 15.00 | 15.00 |
| First-frame delay after initialization (ms) | 338.0 | 222.0 |
| Mean conversion (ms) | 38.455 | 10.722 |
| Mean owned copy (ms) | 8.806 | 4.170 |
| Sum of mean conversion and copy (ms) | 47.261 | 14.892 |
| Owned payload (MiB/s) | 52.26 | 17.46 |
| CPU (% of one core) | 74.26 | 25.78 |
| Peak process RSS (MiB) | 48.45 | 31.31 |
| Completion reason | duration_reached | duration_reached |

Auto explicitly reported capture shutdown completed; the supplied lightweight output ended mid-line after the completed summary, so the final shutdown message/exit status was not supplied for that run. Earlier interrupted runs reported shutdown for both profiles. Both completed acquisition measurements met the expected rate with no reported capture errors.

At 15 FPS the nominal inter-frame budget is approximately 66.67 ms. The sum of measured mean conversion and copy occupies approximately 70.9% (HD) and 22.3% (VGA) of this interval. These stage means exclude renderer upload/presentation, event handling and other overhead; they do not guarantee an integrated frame rate. Copy is 8.806 ms HD and 4.170 ms VGA, roughly 18.6% and 28.0% of the two measured stages, respectively. CPU is expressed relative to one core, not total system utilization. Prior KMSDRM preview and capture-only tests used different workloads without the owned Python copy, so the CPU/RSS differences cannot be attributed solely to that copy. The results favor lightweight for constrained hardware while supporting HD-first auto on the tested camera; no runtime default or frame-contract change was made. Measure integrated rendering and latency before optimizing buffer ownership or revising profile policy.

The selected-camera removal/reconnect and lightweight shutdown follow-up results are recorded below. Integrated capture/render without proximity is next. Mac live capture, low-cost webcam and Zero 2 W remain unverified.

##### Physical selected-camera removal and reconnection (reported 2026-12-17)

The user ran the lightweight profile on the Pi/C920 through V4L2, confirmed a first 640×480 RGBA32 frame (pitch 2560), and disconnected the USB webcam. The diagnostic reported `Capture shutdown completed.` and `Capture diagnostic failed: Selected camera disconnected`. This confirms recognition of physical removal and reported cleanup, not an independently observed numeric exit code.

After reconnecting, a new process selected and negotiated the same native 640×480 YUY2 15 FPS mode and completed 30.002 s: 447 frames, mean 14.90 FPS, delivery 15.00 FPS, first-frame delay 243.7 ms, mean conversion 10.884 ms, mean owned copy 4.161 ms, owned payload 17.46 MiB/s, CPU 26.07% of one core and peak RSS 31.36 MiB. The final shutdown message was explicitly supplied. The repeat closely matches the first lightweight run (25.78% CPU, 31.31 MiB peak RSS, 4.170 ms mean copy).

Standalone physical acquisition, removal recognition and recovery by restarting a fresh process passed for the tested Pi/C920. Automatic live reconnection, integrated gallery fallback, optical latency, Mac live capture and other cameras/boards remain unverified. Next: review a manual mirror-only capture/render integration and centralized SDL event ownership before implementing it. No production runtime changes were made.

#### T06.6 — Manual mirror-only composition implementation (2026-12-17)

Added VideoRenderer port, MirrorApplication and manual SDL3 example; extended SDL3Renderer with reusable streaming RGBA32 texture, pitch-aware upload, logical horizontal mirror, existing rotation/fit, texture replacement and camera event routing. SDL3Capture supports an injected event pump and exposes a diagnostic camera timestamp; standalone mode still uses selective event consumption. No gallery default/configuration change. No proximity, persistent images, automatic reconnect or gallery fallback implemented.

Nineteen new test cases passed, with the complete 290-test suite on Mac Python 3.13.7 and 3.9.6: streaming reuse/replacement, padded pitch, texture failure/limits, gallery-after-video, reflection during redraw, camera/quit dispatch, injected event ownership, mirror loop termination/timeout/exception cleanup and relative camera timestamp metrics. Native SDL3 3.4.22 / SDL_image 3.4.10 dummy/software tests passed on both Mac Python versions: cover and contain at 0°, 90°, 270°, correct mirrored quadrant colors, padded rows, different second frame, persistent texture, black contain margins and native injected camera/Escape event routing. Existing native gallery and capture synthetic checks also passed on both versions.

```bash
PYTHONPATH=src python3.13 -m unittest discover -s tests -q
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -q
PYTHONPATH=src python3.13 examples/11-sdl3-mirror/verify_mirror.py
PYTHONPATH=src .venv/bin/python examples/11-sdl3-mirror/verify_mirror.py
PYTHONPATH=src python3.13 examples/09-sdl3-gallery/verify_renderer.py
PYTHONPATH=src .venv/bin/python examples/09-sdl3-gallery/verify_renderer.py
PYTHONPATH=src python3.13 examples/10-sdl3-capture/verify_capture.py --self-test
PYTHONPATH=src .venv/bin/python examples/10-sdl3-capture/verify_capture.py --self-test
```

Physical integrated capture/render, actual camera timestamp behavior, achieved FPS, visual latency, desktop restoration and removal handling remain unverified. The example reports stage wall times and relative delay, not optical latency. No native camera was opened in these Mac tests. Next: [manual mirror physical preview and direct-screen benchmarks](../examples/11-sdl3-mirror/README.md) on Pi and Mac; start lightweight before HD.

##### Integrated lightweight KMSDRM mirror (reported 2026-12-17)

The user ran `examples/11-sdl3-mirror/run_mirror.py --profile lightweight --fullscreen --rotation 90 --fit cover --duration 30` with KMSDRM/OpenGL and V4L2 on the Pi 3B+/C920. SDL 3.2.10 / SDL_image 3.2.4 reported original/requested physical display mode 1600×900 at 59.97 Hz and renderer output 1600×900, native_output_match=true. The effective camera mode matched the requested 640×480 YUY2 15/1 FPS, colorspace 554697761; first presented frame was RGBA32.

| Metric | Integrated lightweight |
|---|---:|
| Completion reason | duration_reached |
| Elapsed (s) | 30.001181 |
| Frames submitted | 447 |
| Mean presentation rate (FPS, includes startup) | 14.8994 |
| First presented delay after initialization (ms) | 246.501 |
| Mean capture/read (ms) | 13.612 |
| Mean render/upload/draw/present (ms) | 5.350 |
| Mean host acquisition to present-call return (ms) | 18.892 |
| CPU (% of one core) | 30.445 |
| Final relative capture-delay change (ms) | -0.408 |
| Maximum relative capture-delay change (ms) | 5.354 |
| Process peak RSS (MiB) | 99.863 |

The summary reported capture and renderer shutdown completed, no frames saved or transmitted, and no reported errors. The 447 submitted frames and 14.90 mean FPS match the expected capture rate. The observed capture + render stage means sum to approximately 18.96 ms versus a nominal 66.67 ms inter-frame interval, with no meaningful relative capture-delay growth reported during the 30-second run. Host acquisition-to-present is not optical latency; relative timestamp drift is not absolute queue age. The user subsequently reported good fluidity in both profiles and little perceived quality difference, with a grainy image in both. Precise reflection/proportions, optical lag and restored desktop were not separately confirmed.

Compare against the separate 30-second lightweight acquisition-only run (25.78% one-core CPU, 31.31 MiB peak RSS): integrated CPU is +4.665 percentage points and peak RSS +68.55 MiB, with identical 447-frame counts. Those differences include the renderer and different environment/processing measurements, not an isolated upload cost. Compared with the earlier 10-second experimental direct-native KMSDRM VGA preview, which used no owned Python copy (21.43% CPU, 98.61 MiB peak RSS), the integrated run shows +9.015 percentage points CPU and +1.25 MiB peak RSS; workloads/duration differ, so this is contextual rather than a controlled attribution.

The subsequent matching auto HD result is recorded below. Confirm physical appearance/fluency and restoration, then test selected-camera removal in integrated mode. Longer stability, Mac live capture, cheaper cameras, Pi Zero 2 W and gallery fallback remain pending. No code or configuration changes were made from this evidence.

##### Integrated auto HD KMSDRM mirror (reported 2026-12-17)

The user-reported second manual mirror session used the same SDL3 3.2.10 / SDL_image 3.2.4 KMSDRM/OpenGL backend, detected/requested 1600×900 physical mode at 59.97 Hz, rotation 90, cover fit and C920/V4L2. The auto profile selected and negotiated native 1280×720 MJPG 15/1 FPS, colorspace 301991328; native output match and first RGBA32 frame were logged.

| Metric | Lightweight VGA | Auto HD |
|---|---:|---:|
| Completion reason | duration_reached | duration_reached |
| Elapsed (s) | 30.001181 | 30.058086 |
| Frames submitted | 447 | 447 |
| Mean presentation rate (FPS) | 14.8994 | 14.8712 |
| First presented delay after initialization (ms) | 246.501 | 350.810 |
| Mean capture/read (ms) | 13.612 | 48.443 |
| Mean render (ms) | 5.350 | 9.758 |
| Mean host acquisition to present-call return (ms) | 18.892 | 58.088 |
| CPU (% of one core) | 30.445 | 90.506 |
| Final relative capture-delay change (ms) | -0.408 | -5.717 |
| Maximum relative capture-delay change (ms) | 5.354 | 17.404 |
| Peak process RSS (MiB) | 99.863 | 116.695 |

Both completed without reported errors, with capture/renderer shutdown reported and no saved/transmitted frames. Relative timestamp drift did not show sustained accumulation at the end of the 30-second HD run, but this metric cannot establish optical latency or absolute camera queue age. Capture and render means sum to 58.201 ms, leaving a theoretical 8.466 ms of the 66.667 ms frame interval (approximately 87.3% occupied), compared with 18.961 ms for VGA (28.4%). These are stage means, not worst-case guarantees. Mean process CPU is 90.506% of one core, not total four-core CPU or an isolated thread-utilization measurement. HD peak RSS is 16.832 MiB higher; CPU is +60.061 percentage points versus lightweight. HD acquisition-only previously used 74.26% CPU and 48.45 MiB peak RSS; integration is a different workload, not an isolated render-cost measurement.

HD-first auto remains the approved policy; lightweight remains the lower-resource alternative. HD reaches the requested rate on the Pi/C920, but has limited sequential frame-processing headroom for future proximity processing; measure combined workloads before choosing a production detection schedule or optimizing buffer ownership. No profile or code changes made. The user confirmed good visual fluidity in both profiles, little perceived difference in quality, and a grainy image in both, suggesting lighting as a possible cause. Cause remains unverified. Reflection/proportions and desktop restoration were not separately confirmed; integrated camera removal, Mac/cheap webcam/Zero 2 W remain unverified. Both camera sources are landscape and cover fills the portrait 900×1600 logical output by cropping to approximately 405×720 (HD) or 270×480 (VGA), then upscaling. This geometry can reduce visible detail, but does not establish the cause of perceived grain. A controlled lighting/contain comparison can be performed without changing the camera policy.

#### Pre-merge regression check (2026-12-17)

The full 290-test application suite and 42 additional example tests (5 geometry, 11 gallery benchmark, 5 camera probe, 21 experimental mirror) passed independently on macOS Python 3.13.7 and 3.9.6. Native SDL3 gallery, synthetic YUY2/MJPG capture and manual-video pixel diagnostics passed on both Python versions. The separate SDL2 native dummy gallery regression passed using Python 3.9.6, including invalid-image skip, Escape, rotation, texture limits, contain and adaptive fit. These checks do not open the physical camera or certify a new Pi run. Relative documentation file destinations and whitespace checks also passed.

## T08/T09 — State Machine (2026-12-17)

The state machine was tested independently of SDL, hardware and application timing. The initial focused run failed with ModuleNotFoundError before state_machine.py existed (TDD red phase). After implementation, all 25 state-machine tests passed; the full application suite passed on both local Mac Python versions.

```sh
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p test_state_machine.py -v
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
PYTHONPATH=src /opt/homebrew/bin/python3.13 -m unittest discover -s tests
```

| Check | Result |
|---|---|
| Focused tests, Python 3.9.6 | 25 passed |
| Full application suite, Python 3.9.6 | 315 passed |
| Full application suite, Python 3.13.7 | 315 passed |

Coverage includes startup, entry at 1 second, exit at 4 seconds, opposing and unknown signals, gaps over the provisional 0.5-second observation limit, configurable timings, repeated timestamps, camera unavailability/failure and fresh confirmation following simulated recovery, repeated cycles, independent instances and invalid inputs. Inputs use explicit simulated monotonic timestamps, not real waits.

AC-M01/02/04/05 are exercised at the isolated policy level only. Restoring an actual artwork and resetting the gallery timer (AC-M03), real detection, prolonged detector loss, camera reconnection, full application fallback and Pi performance remain pending integration. No camera, sensor, display, dependency installation or Raspberry Pi deployment was used for these tests.

## T11a — Integrated Simulated Presence (2026-12-17)

Sixteen new interactive application tests with simulated clock, camera and renderer, plus one SDL3 key-routing test, passed. Full suite: 332 tests on Mac Python 3.9.6 and 3.13.7. Existing native mirror pixel checks passed on Python 3.9.6. The new native dummy/software integration used real JPEG/PNG fixtures and synthetic RGBA32 frames with explicit simulated time; normal mode switching (80 submitted frames) and injected capture failure (20 submitted frames) each restored the same artwork, advanced to the next only after a full interval and released native window/capture resources on both Python versions.

```sh
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
PYTHONPATH=src /opt/homebrew/bin/python3.13 -m unittest discover -s tests
PYTHONPATH=src .venv/bin/python examples/12-interactive/verify_interactive.py
PYTHONPATH=src /opt/homebrew/bin/python3.13 examples/12-interactive/verify_interactive.py
PYTHONPATH=src .venv/bin/python examples/11-sdl3-mirror/verify_mirror.py
```

These checks exercise AC-M03/04 using the integrated composition, including interrupted confirmation, normal repeated sessions, camera-open failure, no-frame timeout, disconnection via event pump/read, invalid restored artwork, gallery-only/empty/single-image behavior, exit and graphics error cleanup. Counts are synthetic, not camera FPS or performance measurements. The test CLI offers a timed presence window for physical SSH testing; see [procedure](../examples/12-interactive/README.md). No real camera, off-desktop display or detector was exercised in these checks. The camera open/close lifecycle, timing and appearance with physical video, Pi camera removal and resource usage remain pending. No automatic camera reconnect in this diagnostic.

### Physical Pi Wayland transition test (user report, 2026-12-17)

The user reported that the integrated gallery/mirror diagnostic worked correctly on Raspberry Pi with the desktop active, except for noticeable lag in mirror mode. No numerical FPS/latency measurements, individual timing/LED checks or logs were supplied. The finding is consistent with earlier fullscreen Wayland preview measurements, where SDL_RenderPresent wall time was approximately 81 ms for VGA YUY2/15, versus approximately 1.9 ms in the later native-mode KMSDRM preview. These were separate earlier experiments; the cause and magnitude of the current lag are not established. Repeat the same T11a schedule and lightweight profile under KMSDRM (native 1600×900, rotation 90) using the documented desktop recovery timer, then compare perceived fluidity and gallery restoration. Physical disconnect and fallback still need validation.

### Physical Pi KMSDRM transition test (user report, 2026-12-17)

Using the matching timed presence window 3–12 s, five-second artwork interval, sequential order and cover fit, the user reported very fluid mirror video without the desktop. SDL3 3.2.10 / SDL_image 3.2.4, KMSDRM/OpenGL, native 1600×900 at 59.97 Hz and rotation 90 were logged, with native output match. C920/V4L2 requested and negotiated 640×480 YUY2 at 15 FPS.

| Log time | Observation |
|---|---|
| 12:27:09 | First artwork presented (baby_metal_2026.jpg). |
| 12:27:12 | Camera requested and effective mode reported. |
| 12:27:13 | Gallery to mirror transition. |
| 12:27:25 | Mirror to gallery transition, camera closure and restoration of the same artwork. |
| 12:27:30 | Next artwork presented (dua_lipa_2025.jpg), five seconds after restoration. |
| 12:27:36 | Oversized JPEG downscaled from 1920×2644 to 1487×2048 for the 2048 texture limit. |

These logs support the intended timing, artwork restoration and camera lifecycle behavior during a normal physical transition. The final resize log does not by itself establish presentation of the third artwork. The comparison supports direct KMSDRM as the preferred dedicated runtime for this hardware, but the user observation is qualitative; achieved FPS and optical latency were not measured in this integrated session. Final exit status/desktop restoration and physical camera-unavailable/removal fallback remain unconfirmed. No code changes were required.

### Physical Pi KMSDRM camera removal (user report, 2026-12-17)

With the same native 1600×900 at 59.97 Hz, rotation 90, KMSDRM/OpenGL and C920 640×480 YUY2/15 mode, the user ran the longer simulated presence window 3–40 s, 50-second session and five-second artwork interval. The user confirmed correct recovery. The log records:

| Log time | Observation |
|---|---|
| 12:30:04 | First artwork (baby_metal_2026.jpg), native output match. |
| 12:30:07 | Requested/effective camera mode match. |
| 12:30:08 | Gallery to mirror transition. |
| 12:30:11 | Selected camera disconnected warning, camera closed, mirror to gallery transition, original artwork restored. |
| 12:30:16 | Next artwork (dua_lipa_2025.jpg), five seconds after restoration. |
| 12:30:23 | Oversized JPEG downscaled from 1920×2644 to 1487×2048 and presented (helloween-2026.jpg). |
| 12:30:28–12:30:53 | Six further artworks presented at five-second intervals, through and beyond the scheduled presence window. |

Removal handling, close, mode transition and restoration were logged within the same one-second timestamp resolution; exact disconnection-to-display latency cannot be inferred. Gallery playback continued without reopening capture despite simulated presence remaining active. The larger interval before the oversized-image presentation includes loading/resizing/presentation, but logs alone do not isolate its cost. The gallery advanced through eight further artwork presentations after restoration and did not report a fatal error. This validates the expected physical removal/fallback policy and normal transition behavior for T11a on the tested Pi/C920 setup. Actual startup without camera, final exit status/desktop restoration, resource measurements, and automatic reconnect remain unverified or deferred. No code changes required.

## T10.1 — Initial motion workload diagnostic (2026-12-17)

Implemented low-resolution luminance sampling respecting RGBA pitch, frame differencing, changed-pixel bounds and signed brightness shift. Fourteen additional tests pass (346 total) on Mac Python 3.9.6 and 3.13.7, including fake diagnostic workload tests, native-mode selection validation and pure image tests. SDL3 dummy/software gallery-only diagnostic completed with synthetic fixtures, two artwork presentations and zero captured frames. No physical capture, motion accuracy, CPU budget or low capture mode support verified by these local tests. See workload/calibration procedure (retired diagnostic). The user found a HW-201 short-range reflected-IR module; published nominal range 2–30 cm is below the desired approximate 60 cm, so no sensor integration or circuit test was performed.

### Physical Pi KMSDRM motion workload comparison (user report, 2026-12-17)

Four separate 60-second runs used the existing Pi 3B+/C920 setup, KMSDRM/OpenGL, native 1600×900 at 59.97 Hz, rotation 90, SDL3 3.2.10/SDL_image 3.2.4, cover and a ten-second artwork interval. Each presented the same six artworks sequentially and downscaled the oversized JPEG as expected. Video preview was disabled. Both requested capture modes negotiated successfully (YUY2); all runs returned summaries.

| Metric | Gallery | Capture | Motion | Low |
|---|---:|---:|---:|---:|
| Duration (s) | 60.080 | 60.003 | 60.003 | 60.000 |
| Native capture | Off | 640×480 / 15 | 640×480 / 15 | 320×240 / 5 |
| Captured frames | 0 | 890 | 891 | 298 |
| Capture FPS | 0 | 14.833 | 14.849 | 4.967 |
| Analysis samples | 0 | 0 | 237 | 236 |
| Analysis FPS | 0 | 0 | 3.950 | 3.933 |
| Mean analysis (ms) | — | — | 74.840 | 71.059 |
| Maximum analysis (ms) | — | — | 124.792 | 127.500 |
| Mean conversion (ms) | — | 8.138 | 5.794 | 1.503 |
| Mean copy (ms) | — | 1.628 | 1.401 | 0.343 |
| CPU (% of one core) | 2.503 | 19.397 | 43.984 | 32.236 |
| Peak RSS (MiB) | 147.902 | 152.867 | 152.855 | 149.531 |
| Thermal zone before/after (°C) | 36.476 / 35.400 | 36.476 / 36.476 | 37.014 / 38.628 | 38.628 / 37.552 |
| Motion-positive comparisons | — | — | 87/236 | 19/235 |

The observed capture-plus-analysis workload increases process CPU by 24.59 percentage points relative to the same VGA capture without analysis; the latter increases CPU by 16.89 points relative to gallery alone. Lowering native capture mode reduces CPU by 11.75 points (26.7% relative), but still consumes 32.24% of one core, above the proposed 15% idle-detection design target. Both analysis modes use identical 160×120 sampling and approach 4 Hz. The measured 71–75 ms mean analysis time alone exceeds the 66.7 ms nominal 15 FPS frame interval, with maxima near 125–128 ms; a sequential mirror integration could therefore impair pacing even though capture-only acquisition counts remain near nominal. Actual queue delay, simultaneous live presentation, minimum system RAM, swap and Zero 2 W performance are unmeasured. Peak RSS includes artwork decode and is not steady-state or system-wide memory. Temperature endpoints did not indicate a large rise during these short sessions; no conclusion about long-term thermal behavior.

Provisional threshold positives were 36.9% (VGA) versus 8.1% (low). Scene motion, distance, timing of movements and lighting were not independently labeled or controlled in the supplied data, so these counts do not establish accuracy, false-positive rates or superiority of one mode. Next: isolate luminance sampling versus pixel comparison timing, evaluate smaller analysis size and optionally vectorized computation against identical synthetic frames, repeat comparable physical tests and perform calibrated near/far/stationary/lighting trials. No algorithm or configuration change made from this report.

## T10.1a — Motion backend optimization (2026-12-17)

The user authorized NumPy installation only in the Mac project virtual environment. NumPy 2.0.2 was installed in .venv (Python 3.9.6); no global or Pi environment changes. The complete suite collected 356 tests: 355 passed and one dependency-absence check skipped in the NumPy-enabled Mac virtual environment; 350 passed and six optional NumPy tests skipped under Mac Python 3.13.7 without NumPy. The optional NumPy backend passed exact reference parity tests, including padded/non-divisible RGBA sampling, extreme RGB and alpha, random/signed differences, threshold boundaries and bounding boxes. The deterministic synthetic benchmark used the same pair of padded 320×240 RGBA frames and 100 iterations per variant:

| Backend | Analysis | Mean sampling (ms) | Mean comparison (ms) | Mean total (ms) | Max total (ms) | Exact parity |
|---|---|---:|---:|---:|---:|---|
| Python | 160×120 | 3.805 | 3.672 | 7.476 | 7.878 | yes |
| Python | 80×60 | 0.968 | 0.915 | 1.884 | 2.055 | yes |
| NumPy 2.0.2 | 160×120 | 0.239 | 0.027 | 0.266 | 0.358 | yes |
| NumPy 2.0.2 | 80×60 | 0.067 | 0.015 | 0.082 | 0.093 | yes |

Mac synthetic results only; no capture, renderer, gallery, camera or Pi involved. The percentage changed differs slightly across analysis resolutions (17.552% vs 17.104%), as expected from sampling different coordinates; parity holds between backends at equal resolution, not across resolutions. NumPy is optional, production defaults unchanged. Repeat synthetic parity and the four fixed-low-mode gallery workloads on Pi before choosing a default. The 60 cm activation heuristic remains uncalibrated.

Commands:
```sh
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
PYTHONPATH=src /opt/homebrew/bin/python3.13 -m unittest discover -s tests
PYTHONPATH=src .venv/bin/python examples/13-motion/benchmark_motion.py --backend both --iterations 100
```

### Physical Pi KMSDRM optimized motion workloads (user report, 2026-12-17)

Four 60-second low-mode workloads completed on the Pi 3B+/C920 using KMSDRM/OpenGL, SDL3 3.2.10/SDL_image 3.2.4, native 1600×900 at 59.97 Hz, rotation 90, cover, sequential order and a ten-second artwork interval. Each presented six artworks, negotiated native 320×240 YUY2 at 5 FPS and ran without preview. Pixel/changed-area thresholds remained 20/255 and 5%. NumPy version 2.2.4 was available on the Pi.

| Metric | Python 160×120 | Python 80×60 | NumPy 160×120 | NumPy 80×60 |
|---|---:|---:|---:|---:|
| Duration (s) | 60.001 | 60.002 | 60.004 | 60.001 |
| Captured frames | 297 | 298 | 298 | 298 |
| Capture FPS | 4.950 | 4.966 | 4.966 | 4.967 |
| Analysis samples | 235 | 235 | 237 | 237 |
| Analysis FPS | 3.917 | 3.917 | 3.950 | 3.950 |
| Mean sampling (ms) | 46.247 | 17.342 | 7.248 | 2.821 |
| Mean comparison (ms) | 27.166 | 10.065 | 1.536 | 0.977 |
| Mean analysis (ms) | 73.317 | 27.385 | 8.818 | 3.828 |
| Max analysis (ms) | 153.402 | 53.173 | 15.941 | 5.722 |
| Max analysis observation gap (ms) | 1152.346 | 1056.452 | 984.455 | 980.968 |
| Mean conversion (ms) | 1.500 | 2.136 | 2.484 | 2.820 |
| Mean copy (ms) | 0.339 | 0.422 | 0.471 | 0.504 |
| CPU (% of one core) | 32.882 | 16.006 | 9.460 | 8.093 |
| Peak RSS (MiB) | 149.449 | 149.465 | 159.164 | 159.160 |
| Thermal zone before/after (°C) | 36.476 / 37.552 | 37.552 / 37.014 | 37.552 / 36.476 | 37.014 / 35.938 |
| Motion-positive comparisons | 59/234 | 114/234 | 9/236 | 99/236 |

Both NumPy configurations satisfy the provisional below-15%-of-one-core CPU target in these specific short gallery workloads; Python at 80×60 narrowly misses it. At 160×120 NumPy lowers observed CPU by 23.42 percentage points (71.2% relative) and mean analysis time by a factor of 8.31, at approximately 9.72 MiB additional peak process RSS. Between NumPy resolutions, the CPU difference is only 1.37 points and peak RSS is nearly identical. Recommend NumPy 160×120 for initial calibration to preserve spatial detail; compare 80×60 for detection accuracy before selecting production defaults. Python remains a dependency-free reference. These separate live scenes are not accuracy/parity tests: positive counts cannot establish sensitivity, false positives or distance. The Pi synthetic benchmark output was not supplied; exact deterministic parity was verified on Mac only.

All maximum host observation gaps exceeded the state machine's provisional 500 ms limit, including both optimized variants (about 1 s). Gallery image loading/presentation may contribute, but the logs do not isolate the cause. Near/far calibration and observation-gap instrumentation should precede integration; do not replay stale observations or relax the gap limit solely to pass a test. No combined mirror-mode performance, optical latency, long-run memory/thermal stability, system-wide memory/swap, Zero 2 W performance or desktop restoration was established by this report. Production defaults remain unchanged. See the repeatable workload procedure (retired diagnostic).

## T10.2 — Labeled motion calibration diagnostic (2026-12-17)

Added the opt-in 135-second guided gallery workload, numeric per-stage statistics, threshold sweep at fixed pixel threshold, longest continuous positive/negative observation runs, gallery work timing and counts of gaps exceeding 500 ms with/without intervening gallery work (the latter can be derived by subtraction). Six new unit/fake-clock integration tests cover preparation and stage boundaries, empty bounds, threshold inclusivity, run breaks on opposite/stale observations, all nine stages and simulated slow gallery work/stale comparison exclusion. Full suite: 362 tests collected, 361 passed/one skipped in Mac Python 3.9.6 .venv with NumPy, 356 passed/six skipped in Mac Python 3.13.7 without NumPy. No real camera or physical calibration was performed. User-reported stage adherence, results, actual sensitivity and timing gaps on target hardware are pending. See procedure (retired diagnostic). No production defaults changed.

### Physical Pi KMSDRM labeled calibration (user report, 2026-12-17)

The operator completed the nine prompted stages and reported attempting to follow the instructions as closely as possible, with possible deviations in some stages. The Pi 3B+/C920 negotiated 320×240 YUY2/5; SDL3 3.2.10 / SDL_image 3.2.4, KMSDRM/OpenGL, native 1600×900 at 59.97 Hz, rotation 90, cover, 10-second gallery interval, NumPy 2.2.4, 160×120 analysis at target 4 Hz, pixel threshold 20 and provisional changed-area threshold 5%. No video preview or mode switching. 135.001 s elapsed, 14 artwork presentations, 673 captured frames (4.985 FPS), 534 analysis samples (3.956 FPS), 514 total comparisons including preparation, 246 total positives. Mean sampling/comparison/analysis times 7.039/1.512/8.540 ms, maximum analysis 11.503 ms. Mean conversion/copy 2.467/0.463 ms. CPU 9.657% of one core (meets provisional below-15% workload goal), peak RSS 159.699 MiB, thermal-zone endpoints both 36.476 °C. No long-run or combined mirror-mode conclusions.

| Stage | Comparisons | Median changed (%) | P90 changed (%) | Positive counts at 2/5/10/15/20% | Longest positive/negative run at 5% (s) |
|---|---:|---:|---:|---|---|
| Empty | 39 | 1.79 | 2.59 | 16/0/0/0/0 | 0 / 9.601 |
| Far motion (120 cm) | 35 | 15.13 | 27.86 | 35/35/31/18/10 | 8.199 / 0 |
| Near motion (60 cm) | 39 | 24.30 | 42.75 | 39/38/36/29/26 | 5.602 / 0 |
| Near still | 39 | 2.50 | 3.11 | 26/0/0/0/0 | 0 / 9.603 |
| Near small motion | 39 | 10.29 | 15.45 | 38/29/21/4/1 | 1.430 / 0.404 |
| Close motion (30 cm) | 39 | 45.53 | 76.76 | 39/39/37/36/32 | 9.596 / 0 |
| Background motion | 39 | 2.30 | 17.53 | 26/10/6/6/2 | 2.402 / 6.999 |
| Lighting | 39 | 3.71 | 28.31 | 32/17/13/13/11 | 2.001 / 3.001 |
| Empty again | 39 | 1.46 | 2.33 | 11/0/0/0/0 | 0 / 9.403 |

A 5% threshold separates the stationary/empty stages from deliberate near motion in this session (all 117 stationary/empty comparisons negative), and the recorded 9.603-second near-still negative run is compatible with the four-second exit policy if it occurred in mirror mode. But far motion was positive on every scored comparison, and background and lighting scenes each sustained positive runs exceeding the one-second entry confirmation. These are provisional stage-level observations; no actual activation, precise distance, accuracy or generalization claim. The wider threshold sweep shows that 15–20% reduces positives from far motion but also discards many small near movements; lighting changes still exceed 20% on 11/39 comparisons. Run lengths at alternate thresholds are not known from aggregate counts.

Bounding rectangle area alone is unreliable: median area 78.65% at 120 cm versus 87.50% at 60 cm and 98.75% at 30 cm, but 50.38% for near-still and 61.07% for final empty despite very few changed pixels. Isolated changed pixels inflate the global rectangle. Median brightness coherence for the lighting stage (0.076) is below near motion (0.221), with near and close motion sometimes reaching 0.841 and 0.964; a simple coherence threshold is not a demonstrated lighting discriminator. Potentially examine spatial distribution using active tiles, central region and local brightness-compensated differences, and compare same-input candidate statistics. Consider separate entry/maintain thresholds only after evidence and evaluate state-machine semantics independently; do not change production defaults yet.

There were two host analysis gaps above 500 ms; both coincided with intervening gallery work. Maximum gap 1006.341 ms, mean/max gallery work 226.381/960.356 ms. One scored far-motion stage skipped a stale interval; the other gap was outside scored comparisons. Gallery work is implicated by coincidence and similar maximum magnitude, but not isolated as the sole cause. The gap affects confirmation continuity even though average analysis is fast. Investigate image loading/preparation and scheduling separately, without accepting stale observations or adding threads prematurely. Physical calibration collected; T10.2 tuning/confirmation remains open. No production changes, exact distance estimation, physical Zero 2 W test or desktop restoration confirmation from this report.

## T10.2b — Spatial motion candidates (2026-12-17)

Implemented an optional NumPy ROI sampler, tile activity and four-connected grouping, experimental entry/maintenance policies and raw versus median signed-offset compensated differences. Eleven added tests with NumPy: padded-frame ROI parity against a full sampled crop, stationary/uniform illumination change, localized motion plus additive light shift, disconnected changes, diagonal adjacency, lateral motion outside the entry ROI (intentionally missed by entry but found by full profile), signed extremes, invalid sample size, paired identical-frame workload/extended lateral stage, isolated workload without reference evaluation, and stale interval exclusion across all candidates. Complete suite: 373 tests collected; 372 passed/one skipped with NumPy in the project Mac virtual environment, 356 passed/17 skipped without NumPy in Mac Python 3.13.7. Synthetic results are not physical detection accuracy or Pi performance. The entry sample count is 2,400 versus 19,200 (87.5% less sample storage), not a prediction of process RAM/CPU or actual mirror performance. No new production dependencies, defaults or state changes. Physical paired calibration (150 s, 600 s gallery interval) and two isolated 60 s gallery workloads pending. See procedure (retired diagnostic).

### Physical Pi spatial comparison — partial console log (user report, 2026-12-17)

The user supplied the tail of the first paired calibration because terminal scrollback truncated the start. The entire maintenance profile and reference stage summaries are available; the entry profile is missing except for an unlabeled tail, so no entry results are inferred. The summary reports 598 maintenance samples, 578 comparisons (including preparation), mean maintenance sampling/comparison 7.875/4.549 ms; 39 scored pairs per each of ten stages. Overall paired workload: CPU 15.217% of one core, peak RSS 121.969 MiB, mean/max analysis 26.387/30.545 ms, mean conversion/copy 3.088/0.530 ms, temperature 36.476 to 35.938 °C. Zero observation gaps over 500 ms, maximum gap 404.116 ms; gallery work mean/max 235.586 ms. Start-of-run metadata is missing; the reported profile matches the experiment, but physical negotiation and elapsed time cannot be independently verified from this excerpt. The paired CPU includes three analyses; its peak memory and CPU are not directly comparable to the prior frequent-artwork workload or a real mirror session.

| Scenario | Reference positives | Maintenance raw/compensated positives | Maintenance raw/compensated longest negative run (s) |
|---|---:|---|---|
| Empty | 1 | 1/1 | 9.202/9.202 |
| Far motion | 30 | 30/30 | 0.402/0.402 |
| Near motion | 37 | 37/37 | 0/0 |
| Near still | 5 | 5/4 | 5.000/5.396 |
| Near small motion | 28 | 28/28 | 0.799/0.799 |
| Close motion | 36 | 36/36 | 0.203/0.203 |
| Background motion | 12 | 12/9 | 4.800/7.002 |
| Lighting | 3 | 3/3 | 8.801/8.801 |
| Lateral near | 35 | 35/34 | 0.399/0.801 |
| Empty again | 1 | 1/1 | 9.198/9.198 |

Compensated maintenance preserves the near/close/small-motion positive counts here, reduces background positives by three and still-scene positives by one, and loses one lateral positive. At 5% threshold, compensation still permits a 2.000 s background-positive run; lighting positives last at most 0.398 s. Near-still negative run exceeds 4 s while near-small-motion negative run is under 1 s. Evidence is encouraging for maintenance; no actual state transitions or entry discrimination demonstrated. Obtain full paired log (tee to a file outside repository) and isolated workload summaries before deciding on profiles. No code changes from partial report.

### Physical Pi spatial comparison — complete repeat (user report, 2026-12-17)

The complete log is a new 150.001-second session (16:50:23 start), distinct from the earlier partial report. Pi 3B+/C920, native 320×240 YUY2/5, SDL3 3.2.10/SDL_image 3.2.4, native KMSDRM/OpenGL 1600×900 at 59.97 Hz, rotation 90, NumPy 2.2.4, one artwork presentation at 600-second interval. All ten stages returned 39 scored comparisons each. 748 frames (4.987 FPS), 599 samples (3.993 FPS), 579 comparisons including preparation. CPU 15.608% of one core, peak RSS 122.000 MiB, mean/max total analysis 27.341/31.880 ms, mean conversion/copy 3.085/0.537 ms. Max observation gap 406.298 ms, zero gaps >500 ms, only gallery work 231.172 ms. Thermal-zone endpoints 37.552/36.476 °C. Entry sampling/comparison averaged 1.727/2.346 ms; maintenance 8.353/4.486 ms. Timing includes both raw and compensated comparison within each candidate; total paired CPU includes the reference and both candidates. No direct isolated CPU/RSS conclusion from this run.

| Stage | Reference positives | Entry raw/compensated positives | Entry compensated longest positive (s) | Maintenance raw/compensated positives | Maintenance compensated longest negative (s) |
|---|---:|---|---:|---|---:|
| Empty | 4 | 0/0 | 0 | 4/4 | 6.797 |
| Far motion | 36 | 0/0 | 0 | 36/36 | 0.197 |
| Near motion | 34 | 10/10 | 0.599 | 34/34 | 0 |
| Near still | 1 | 0/0 | 0 | 1/1 | 9.196 |
| Near small motion | 26 | 1/1 | 0 | 26/26 | 0.400 |
| Close motion | 31 | 18/16 | 1.002 | 31/31 | 0.199 |
| Background motion | 9 | 1/0 | 0 | 9/9 | 7.198 |
| Lighting | 5 | 2/2 | 0.201 | 5/5 | 8.197 |
| Lateral near | 35 | 21/21 | 1.400 | 35/35 | 0.199 |
| Empty again | 0 | 0/0 | 0 | 0/0 | 9.398 |

Entry compensation suppresses one background positive and two close-motion positives. No scored far or empty positives; lighting positives were too brief for either proposed one-second or 0.5-second confirmation. However ordinary 60 cm motion longest positive run was 0.599 s, insufficient at one second; close/lateral runs meet one second in this trial. A 0.5 s entry confirmation would be compatible with the recorded near-motion run without qualifying any of the labeled negative-stage runs in this particular trial, not proof of real activation timing. Entry compensated median/max changed ROI: far 11.33/18.75%, near 17.75/31.63%, close 16.25/41.92%, lateral 21.50/50.67%. Reducing threshold may improve sensitivity but overlaps with far motion; exact run lengths at alternative thresholds cannot be recovered from summary statistics. Recommend paired sweep of entry thresholds (e.g., 15/18/20%) and confirmation windows (0.5/1 s) on identical observations before default selection. Maintenance retains a 9.196 s still negative interval and only 0.400 s small-motion negative interval; background/lighting remain limitations, particularly for sustaining mode. Compensated and raw maintenance counts are identical across all stages in this repeat. Real approaches, actual transitions, other lighting/placement, isolated workloads and Zero 2 W remain pending. No production changes.

### Physical Pi spatial profiles — isolated workload measurements (user report, 2026-12-17)

Two separate 60-second gallery workloads completed on the Pi 3B+/C920, SDL3 3.2.10/SDL_image 3.2.4, native KMSDRM/OpenGL 1600×900 at 59.97 Hz, rotation 90, native 320×240 YUY2/5, NumPy 2.2.4, one artwork presentation per run with the 600-second interval. No preview, reference or other profile executed; both raw and compensated candidate comparisons were measured within each run.

| Metric | Entry | Maintenance |
|---|---:|---:|
| Duration (s) | 60.001 | 60.001 |
| Sampled pixels | 2400 | 19200 |
| Captured frames | 297 | 298 |
| Capture FPS | 4.950 | 4.967 |
| Analysis samples | 238 | 239 |
| Analysis FPS | 3.967 | 3.983 |
| Comparisons | 237 | 238 |
| Profile mean sampling (ms) | 1.885 | 8.886 |
| Profile mean comparison (ms) | 2.317 | 4.671 |
| Total mean analysis (ms) | 4.306 | 13.680 |
| Max analysis (ms) | 5.106 | 15.733 |
| Max observation gap (ms) | 403.612 | 404.083 |
| Gaps over 500 ms | 0 | 0 |
| Initial gallery work (ms) | 222.991 | 222.817 |
| Mean capture conversion (ms) | 3.147 | 3.105 |
| Mean copy (ms) | 0.572 | 0.536 |
| CPU (% of one core) | 6.817 | 10.302 |
| Peak RSS (MiB) | 121.941 | 122.059 |
| Thermal-zone before/after (°C) | 37.014 / 36.476 | 37.552 / 36.476 |
| Raw/compensated positives | 27/25 | 39/39 |
| Compensated longest positive run (s) | 0.604 | 6.403 |
| Compensated longest negative run (s) | 17.005 | 18.401 |

Both meet the provisional <15% of one core idle-detection target on the tested hardware. Entry reduces observed process CPU by 3.49 percentage points (33.8% relative) and total mean analysis time by 68.5% (3.18× speedup) versus Maintenance; peak process RSS is effectively identical in these tests. This supports mode-dependent computation rather than further idle CPU optimization. Camera conversion/copy, renderer and shared library/storage costs remain, explaining why an 87.5% smaller sample does not produce proportional process-wide savings. No stale gaps were observed with the normal gallery interval in these short tests; no recurring artwork changes within them. Unlabeled and differing scenes preclude interpreting positive counts as accuracy or comparing candidate sensitivity. Actual concurrent mirror video at HD/VGA, real transitions, long-run system memory/swap, Zero 2 W compatibility, and desktop restoration are not established by this report. Next: evaluate candidate entry thresholds and short confirmation on identical labeled observations, then choose policies and integrate. No algorithm or production configuration changes made.

## T10.2c — Entry threshold and confirmation sweep (2026-12-17)

Implemented opt-in Entry-only 180-second calibration with six same-observation candidate configurations, two explicit frontal approach trials and compact scored stage output. Replays actual StateMachine separately per case, stopping at the first simulated confirmation. Five additional local tests cover exact threshold/time boundaries, stale/opposite/disconnected resets, first confirmation retention, no-data stages, and full fake-clock Entry-only workload excluding preparation. Full suite: 378 collected; 377 passed / one skipped with NumPy in Mac project venv, 360 passed / 18 skipped without NumPy on Mac Python 3.13.7. No physical test or selected production thresholds yet. See procedure (retired diagnostic).

### Physical Pi Entry sweep (user report, 2026-12-17)

Complete 180.000-second KMSDRM/OpenGL run on Pi 3B+/C920, SDL3 3.2.10/SDL_image 3.2.4, native 1600×900 at 59.97 Hz, rotation 90, native 320×240 YUY2/5, NumPy 2.2.4, Entry-only 2,400 samples, 4 Hz target, one artwork at 600-second interval. 898 captured frames (4.989 FPS), 719 analyzed samples (3.994 FPS), 695 comparisons including preparation; all twelve stages provided 39 scored comparisons, no stale gaps. CPU 7.065% of one core, peak RSS 122.020 MiB, mean/max total analysis 4.393/6.249 ms, mean sampling/comparison 1.968/2.478 ms, max observation gap 404.576 ms, gallery work 223.015 ms, thermal endpoints 36.476/35.400 °C. Performance remains within the proposed idle budget.

First hypothetical confirmation relative to the first scored observation (seconds; — means not confirmed). All six policies independently replay the same numeric observations and start in gallery for each stage. Values below rounded, not actual arrival/optical latency.

| Stage | 15% / 500 ms | 15% / 1 s | 18% / 500 ms | 18% / 1 s | 20% / 500 ms | 20% / 1 s |
|---|---:|---:|---:|---:|---:|---:|
| Empty | — | — | — | — | — | — |
| Far motion | 1.598 | 8.597 | 8.399 | 8.597 | 8.399 | 8.597 |
| Near motion | 0.602 | — | 0.602 | — | 0.602 | — |
| Near still | — | — | — | — | — | — |
| Near small motion | 0.999 | 1.403 | 0.999 | 1.403 | 0.999 | 1.403 |
| Close motion | 1.403 | 9.402 | 1.403 | 9.402 | 6.402 | 9.402 |
| Background motion | — | — | — | — | — | — |
| Lighting | 0.597 | — | — | — | — | — |
| Lateral near | 1.000 | 1.404 | 1.000 | 1.404 | 1.000 | 1.404 |
| Approach front 1 | 1.001 | 1.400 | 1.001 | 1.400 | 1.001 | 1.400 |
| Approach front 2 | 0.596 | — | 0.596 | — | 0.596 | — |
| Empty again | — | — | — | — | — | — |

500 ms candidates confirm all six near/movement scenarios (including near-small-motion primarily relevant to maintenance); one-second candidates miss ordinary near movement and frontal approach 2. Every candidate confirms the prolonged 120 cm motion in this session, unlike the earlier paired repeat where Entry 20% had zero far positives. 15%/500 ms also confirms the lighting stage. 18%/500 ms and 20%/500 ms both confirm the same scenarios in this run, with one undesired far confirmation each; 18% confirmed close motion at 1.403 s versus 6.402 s at 20%. Recommend 18%/500 ms as provisional experimental entry parameters for user-reviewed integration, retaining four-second maintenance and detector-independent fallback. The recommendation favors responsiveness, not calibrated metric distance or an accepted false-activation rate. Do not claim AC-D02/05 passed; thresholds alone do not robustly discriminate distance. Test normal-use real transitions, revisit visual cues or optional range sensor if false triggers prove unacceptable. Physical Zero 2 W, full video workload, actual transition latency and system memory/swap remain pending. No production parameter changes made by this report.

## T10.3 — Motion detector contract (2026-12-17)

Implemented `detection.py` and `motion_detector.py` after user approval of provisional 18% Entry / 500 ms confirmation. Sixteen additional automated tests cover normalized observation timestamps, invalid constructor settings, missing optional backend, first-frame UNKNOWN, positive and negative synthetic motion, uniform light compensation and optional raw comparison, fixed cadence and duplicate/out-of-order filtering, mode/geometry changes, stale-gap reset and exact boundary, explicit stream reset, too-small input, backend failure and reseed, calibrated profile selection, and a synthetic complete gallery-to-mirror-to-gallery StateMachine sequence (500 ms entry, four seconds exit; no real renderer/camera). Full suite: 394 tests collected, 393 passed/one skipped with NumPy in Mac project venv; 363 passed/31 skipped without NumPy on Mac Python 3.13.7. Existing application, capture/render adapters, state-machine default and gallery defaults unchanged. No physical validation of this new adapter, actual transition latency, camera lifecycle or 60 cm accuracy; proceed to T11 design/integration with these limitations.

## T11 — Real motion integration (2026-12-17)

Implemented the opt-in motion application and detection-mode ranking with the approved provisional parameters. Twenty additional tests cover bounded profile selection, CLI wiring and missing NumPy, exclusive sequential capture lifecycle, actual NumPy detector transitions on synthetic video frames, interrupted confirmation/maintenance, preservation of artwork and timing, startup/open/read/no-frame/unknown/no-observation/detector failures, failed return to low capture, quit cleanup and fatal renderer errors. Full Mac project venv suite: 414 collected, 413 passed / 1 skipped; Mac Python 3.13 without NumPy: 382 passed / 32 skipped. Native SDL3 dummy/software CLI with intentionally unavailable camera index 999 presented the first JPEG, logged camera failure and closed camera; no live camera or physical graphics were exercised. No Pi deployment or dependency installs performed.

Physical test pending: KMSDRM with C920, low capture to lightweight then auto mirror, repeated approaches/stillness, distance/lighting false positives, reconfiguration times, actual presented FPS, unplug and no-camera startup, desktop restoration. See [T11 procedure](../examples/14-motion-integration/README.md). Resource and optical latency acceptance, cheap webcam and Pi Zero 2 W support remain unverified. Failure recovery intentionally latches gallery-only until process restart.

### Physical integrated lightweight KMSDRM session (reported 2026-12-17)

Raspberry Pi 3B+, C920, native 1600×900 KMSDRM/OpenGL output, rotation 90, SDL 3.2.10 / SDL_image 3.2.4, 30-second sequential gallery interval. User confirmed good visual quality, fluid mirror video without noticeable lag, and correct transitions in both directions. Native detection mode was 320×240 YUY2/5 and mirror mode was 640×480 YUY2/15 throughout. Logs contain three confirmed gallery-to-mirror entries, two completed mirror-to-gallery returns, two restorations of the original artwork, and final camera closure. The third mirror session ended with the application; no completed-session FPS is reported for it.

| Measurement | Entry 1 | Entry 2 | Entry 3 |
|---|---:|---:|---:|
| Profile switch to first mirror frame (ms) | 742.1 | 741.8 | 743.2 |
| Profile switch to first presentation (ms) | 760.2 | 753.9 | 753.7 |
| Completed mirror session duration (s) | 25.79 | 10.26 | — |
| Presented frames | 387 | 154 | — |
| Reported mean mirror FPS | 15.00 | 15.00 | — |

Initial/return gallery first-frame times: 804.7, 648.5 and 860.0 ms. Switch-to-first-presentation averages 755.9 ms across the three entries; this excludes motion confirmation and arrival/analysis sampling delay and is not optical latency. No failure reported in the supplied excerpt. The gallery did not remain active for a full configured interval between these mirror sessions, so the physical next-artwork deadline was not established by this run. CPU/RSS/temperature, exact inactivity timing, real camera removal/startup failure in this composition, desktop recovery, and HD with concurrent analysis remain pending.

**Distance acceptance failed:** user reports mirror activation when approaching to approximately 120 cm, consistent with T10.2c's far-motion false positives. The logs do not distinguish which individual entries occurred at each distance. AC-D02 remains open; interpreting motion coverage as physical distance is not reliable. Do not mark T11 fully accepted. Preserve the working integration and evaluate a separate proximity cue in a labeled low-resolution experiment before modifying the entry decision; compare near and far approaches using identical calibration conditions. No threshold or runtime behavior change made by recording this result.

### Pre-commit checkpoint review (2026-12-17)

Re-ran the full automated suite on Mac: 413 passed / 1 skipped (414 collected) in the NumPy-enabled project environment, and 382 passed / 32 skipped (414 collected) with Python 3.13 without NumPy. All 42 additional example unit tests passed; native SDL3 dummy/software simulated normal and camera-failure transitions passed, restoring the same artwork and full interval. Git diff whitespace check passed. Removed generated caches, macOS metadata and the obsolete test-directory placeholder; log files are excluded from Git. Updated README runtime requirements and status to match the physical lightweight evidence. No runtime behavior, detector defaults, or physical deployment changed in this review. The distance false-positive limitation remains open.

## T11.1a — Fixed-background prototype (2026-12-17)

Added isolated NumPy background measurements and a paired camera calibration mode in the existing motion diagnostic. Synthetic tests cover fixed median reference, stationary foreground, smaller/larger regions, raw versus brightness-compensated results, dominant-foreground compensation failure, disconnected/noisy tiles, invalid inputs, identical fresh-pair confirmation replay, preparation/reference exclusion and diagnostic cleanup. Full Mac suite: 426 collected, 425 passed / 1 skipped with NumPy; Python 3.13 without NumPy: 383 passed / 43 skipped. Diff whitespace check passed. Physical Pi C920 measurements pending; no production detector or OpenCV dependency changes. The experiment is a feasibility check, not a decision to maintain a custom background model. OpenCV comparison follows regardless of the outcome.

### Physical fixed-background calibration (reported 2026-12-17)

Completed all 15 labeled stages (225.005 s) on Raspberry Pi 3B+ with C920, SDL 3.2.10 / SDL_image 3.2.4, NumPy 2.2.4, KMSDRM/OpenGL 1600×900, rotation 90. Negotiated 320×240 YUY2/5; one artwork presentation, no live preview or actual mode switches. Reference seeded from eight empty-scene measurements and frozen. Captured 1,122 frames (4.987 FPS), 898 analysis samples (3.991 Hz), 868 comparisons including preparation, and 577 scored paired comparisons (31 in initial empty stage, 39 in each remaining stage). No >500 ms analysis gaps or skipped stage gaps; maximum gap 405.87 ms. Summary present through final JSON closing brace.

| Metric | Earlier isolated Entry (T10.2b) | Fixed-background paired calibration |
|---|---:|---:|
| CPU (% of one core) | 6.817 | 8.873 |
| Mean analysis (ms) | 4.306 | 9.490 |
| Peak RSS (MiB) | 121.941 | 122.438 |
| Analysis FPS | 3.967 | 3.991 |

Mean background comparison 4.083 ms, maximum 9.160 ms, maximum overall analysis 16.579 ms; temperature 36.476 to 35.400 °C. These are different-length/scenario workloads, not a controlled matched resource benchmark. CPU rose by about 2.06 percentage points of one core, peak RSS by about 0.50 MiB. The feasibility run remained responsive at the target cadence; Zero 2 W remains untested.

| Stage | Raw median largest region (%) | Compensated (%) | Motion-only confirmation | Highest tested confirmed size gate (%) |
|---|---:|---:|---|---:|
| Empty | 0.7 | 0.7 | No | — |
| 150 cm | 31.8 | 31.6 | No | — |
| 120 cm trial 1 | 35.1 | 34.6 | Yes | 30 |
| 100 cm | 35.9 | 35.3 | Yes | 30 |
| 80 cm | 36.8 | 36.0 | Yes | 30 |
| 60 cm trial 1 | 38.1 | 37.8 | Yes | 30 |
| 40 cm | 46.7 | 45.6 | Yes | 40 |
| 60 cm still | 46.0 | 44.5 | No | — |
| 120 cm trial 2 | 36.2 | 36.1 | No | — |
| 60 cm trial 2 | 36.5 | 36.0 | Yes | 40 |
| Frontal approach | 36.7 | 36.6 | No | — |
| Lateral approach | 38.3 | 38.5 | Yes | 30 |
| Background motion | 26.7 | 27.0 | No | — |
| Empty again | 29.3 | 29.4 | No | — |
| Lighting | 82.2 | 35.2 | No | — |

Raw and compensated foreground gates produced identical stage-level confirmation outcomes for the tested thresholds. All gates from 5–30% preserved the 120 cm trial-1 false activation. 40% rejected that activation and retained 40 cm and one 60 cm trial, but rejected the other 60 cm trial and lateral approach. Frontal approach did not confirm even under motion-only, so adding an AND gate cannot recover it. No tested size gate satisfies both objectives; untested intermediate thresholds cannot be assessed from these aggregate results. Still/empty/lighting stages did not activate with motion required. The initial empty vs later empty region median (0.7% vs 29.4% compensated) indicates substantial apparent scene/reference mismatch if both labeled scenes were truly empty; cause unknown (scene, exposure, lighting or operator position). Lighting compensation reduced the final lighting-stage median from 82.2% raw to 35.2%, but did not eliminate foreground. User/operator labels are approximate; no frames retained and no exact distance discrimination or generalization established.

**Decision:** fixed background provided useful feasibility/performance evidence but failed the desired proximity discrimination on this run. Do not integrate as production. OpenCV availability/footprint and comparative algorithm evaluation remain planned; an optional live fixed-background integration was subsequently requested (T11.1a.1). AC-D01/02/05 and hardware resource acceptance remain open. No camera or production code changed in this results review.

## T11.1a.1 — Live fixed-background integration

Added an opt-in, configurable background gate for actual gallery/mirror
transitions, preserving the baseline detector as default. Tests exercise
reference calibration and persistence across camera resets, rejection of a
smaller moving region, acceptance of a larger moving region, geometry mismatch,
duplicate frames, interrupted calibration, CLI validation and composition,
real detector-driven transitions with synthetic frames, and initial calibration
timeout versus no-frame watchdog. Full Mac project virtual environment:
436 collected, 435 passed / 1 skipped; system Python 3.9.6 without NumPy:
387 passed / 49 skipped. No target-device deployment, physical camera test or
resource measurement performed during the initial implementation review. The 40% threshold is an
experimental starting point, not a validated proximity cutoff. Physical
procedure: live fixed-background test (retired diagnostic).

### Physical live background session (reported 2026-12-17)

Raspberry Pi 3B+, C920, KMSDRM/OpenGL native 1600×900, rotation 90,
SDL 3.2.10 / SDL_image 3.2.4, 30-second sequential gallery interval,
40% compensated connected foreground gate. The approximately 120-second
live session used 320×240 YUY2/5 in gallery and 640×480 YUY2/15 in mirror.
The user reported good behavior when approaching approximately 50 cm
(estimated, not measured). The reference became ready seven seconds after
the first gallery frame log, and was not recalibrated on return from mirror.

| Measurement | First entry | Second entry |
|---|---:|---:|
| Profile switch to first frame (ms) | 804.0 | 764.8 |
| Profile switch to first presentation (ms) | 821.0 | 777.2 |
| Completed mirror session (s) | 15.06 | — |
| Presented frames in completed session | 226 | — |
| Mean presented FPS | 15.01 | — |

Average profile switch to first presentation: 799.1 ms, excluding detection
and confirmation time; not optical latency. The second session was active
until shutdown and no completed-session FPS was logged. First entry restored
the Dua Lipa artwork on exit, and the gallery capture reopened at low rate
(first frame 857.1 ms). The subsequent entry succeeded without reseeding.
The camera closed at the end; no errors or warnings appear in the supplied log.

Eight logged rejected gate candidates had compensated region areas from
21.8% to 34.4%; four logged accepted candidates ranged from 40.7% to 60.9%.
These are rate-limited candidate logs, not total frame counts or labeled
distance trials. Two entries were confirmed. A single accepted candidate
does not itself establish continuous motion confirmation. No precise distance
labels, independent inactivity timing, CPU/RSS/temperature measurement,
full gallery interval after restoration, or desktop recovery confirmation
were provided for this run.

**Decision:** live integration is successful for the reported scenario and
provides a useful comparison baseline. Keep the 40% gate optional and
unchanged; do not infer reliable 60 cm discrimination or a demonstrated
120 cm rejection rate from this run. The earlier labeled calibration
limitations still apply. OpenCV comparison is the next planned task.
Pi Zero 2 W support remains unverified. No application code or dependencies
changed in this results review.

## T11.1b.1 — OpenCV environment and operator smoke test (2026-12-17)

Mac ARM64 Python 3.9.6: user authorized installation only inside the project
venv. Installed the binary opencv-python-headless 4.10.0.84 wheel (54.8 MB)
without dependency changes; cv2 4.10.0 and existing NumPy 2.0.2 import
successfully, pip check passed. The wheel build reported GCD as the parallel
framework and COCOA in its GUI build information; no GUI API was used.
The initial setNumThreads(1) call reported 20 threads; switched to
setNumThreads(0) to disable internal parallel regions and confirmed reported
one thread, OpenCL disabled. No global package or pip upgrade. Full existing
suite after installation: 435 passed / 1 skipped (436 collected).

Each isolated 80×60 synthetic process ran 1,000 operator iterations and
correctly produced 0%, 25%, 0% foreground for empty/occupied/empty. The NumPy
operator is minimal fixed-reference subtraction, not the full detector.

| Backend | Peak RSS after workload (MiB) | Mean CPU per iteration (ms) |
|---|---:|---:|
| NumPy | 30.48 | 0.003126 |
| OpenCV absdiff | 53.03 | 0.003924 |
| OpenCV MOG2 | 52.73 | 0.030687 |
| OpenCV KNN | 54.06 | 0.078369 |

Peak after NumPy import ranged 29.91–31.12 MiB in OpenCV runs; after OpenCV
import 50.98–52.27 MiB. These are peak process measurements, not incremental
current RSS, and timings are synthetic Mac operators rather than full
detection. They show an import footprint and no speed advantage for absdiff
at this size in this environment, not the performance on ARM Linux.
Debian Trixie publishes python3-opencv 4.10.0 but its dependency closure on
the actual Pi is unknown. Pi installation, import, footprint and live camera
tests remain pending. No product detector change. See
[procedure and upstream references](../examples/15-opencv/README.md).

### Raspberry Pi package simulation (2026-12-17)

User reported Debian Trixie ARM64 candidate python3-opencv 4.10.0+dfsg-5,
not installed. The exact command `apt-get -s install --no-install-recommends
python3-opencv` proposed 71 new packages, 0 upgraded, 0 removed, 18 not
upgraded. This includes GDAL, VTK, MPI, Qt5 OpenGL, OCR, database and AMD
compute libraries. No disk-size estimate was present in the simulation;
package count alone does not establish RAM consumption. Prefer the PyPI
4.10.0.84 ARM64 headless wheel (29.3 MB compressed) in a platform-local venv
with system site packages, reusing NumPy 2.2.4. Binary-only installation
without dependency changes; validate import and operators on Python 3.13
before live tests. The apt alternative remains uninstalled, and this is
a proposed strategy, not a successful target installation. References and
commands are in the OpenCV environment example.

### Raspberry Pi operator smoke test (reported 2026-12-17)

User supplied the complete four-process synthetic test results on Pi 3B+
(aarch64 Linux, Python 3.13.5, NumPy 2.2.4, OpenCV 4.10.0). All four
backends passed 0%, 25%, 0% foreground recognition (empty/occupied/empty)
at 80×60, 1,000 iterations each. OpenCV reported one thread after requesting
zero (disable internal parallel regions), OpenCL disabled.

| Backend | Import time (ms) | Peak after NumPy import (MiB) | Peak after all imports (MiB) | Peak after workload (MiB) | Mean CPU per iteration (ms) | Mean wall per iteration (ms) |
|---|---:|---:|---:|---:|---:|---:|
| NumPy | 381.803 | 23.29 | 23.29 | 23.47 | 0.089004 | 0.089027 |
| OpenCV absdiff | 476.256 | 23.29 | 37.84 | 38.96 | 0.040806 | 0.040824 |
| OpenCV MOG2 | 464.613 | 23.29 | 37.84 | 39.34 | 0.666413 | 0.666537 |
| OpenCV KNN | 464.503 | 23.30 | 37.84 | 39.21 | 1.121076 | 1.121144 |

Unlike the Mac results, the Pi OpenCV absdiff operator was about 2.18× as
fast as the minimal NumPy fixed-reference operator (54.2% lower measured
CPU time). OpenCV process peak RSS was 15.49–15.87 MiB above the NumPy
process. These are separate-process peaks, not additive measurements of
the integrated application. MOG2 and KNN perform different modeling
operations, so timing alone does not establish a better detector.
At four analyses per second, the measured synthetic operator CPU costs
alone correspond to about 0.036%, 0.016%, 0.267%, and 0.448% of one core
respectively; these are arithmetic estimates, not measured live CPU.
No capture, spatial gating, display, or presence transitions were
exercised. Runtime compatibility is established for these operations;
the exact installed package origin, pip check, and installed disk size
were not included in the supplied output. Pi Zero 2 W remains untested.

**Decision:** environment/operator task complete. Preserve the existing
NumPy live background baseline and evaluate absdiff for equivalent
fixed-reference behavior alongside MOG2 and KNN. Compare actual
camera-driven transitions and end-to-end resources with matched
settings. No product code changes in this results review.

## T11.1b.2 — OpenCV live entry models (2026-12-17)

Implemented selectable live absdiff, MOG2 and KNN entry gates using the
existing NumPy motion detector and foreground-area policy; SDL3 camera and
renderer, mirror maintenance, default gallery and default motion behavior
are unchanged. Fixed absdiff matched the NumPy compensated/raw connected
region areas in randomized signed brightness/clipping cases. Adaptive
models use native masks, a bounded 64-call calibration replay and a
provisional learning rate of 0.001 on fresh gallery observations only.
Tests cover small/large movement, unchanged foreground, retained models
across reopens, changed geometry, stale/duplicate frames, adaptive update
scope, optional dependency failure, native processing errors, CLI wiring,
and actual detector-driven synthetic gallery/mirror transitions including
same-artwork restoration for all three backends.

Full Mac project venv with NumPy/OpenCV: 445 collected, 444 passed / 1
skipped. System Python 3.9.6 without NumPy/OpenCV: 389 passed / 56 skipped.
Git diff whitespace check passed. No Pi deployment, actual camera test,
live resource measurement or dependency installation performed in this
implementation step. The lack of metric depth remains, and
adaptive absorption, startup duration, lighting sensitivity and overall
resource costs remain to be evaluated on the Pi 3B+ and later Zero 2 W.
See [live comparison procedure](../examples/15-opencv/README.md#live-comparison-on-raspberry-pi).

### Physical live OpenCV comparison (reported 2026-12-17)

Pi 3B+/C920, SDL 3.2.10 / SDL_image 3.2.4, KMSDRM/OpenGL 1600×900,
rotation 90, OpenCV 4.10.0, one reported thread, OpenCL disabled,
foreground gate 40%, 30-second sequential gallery interval,
320×240 YUY2/5 gallery and 640×480 YUY2/15 mirror. Three requested
120-second sessions. The user preferred absdiff for response and approximate
50–70 cm activation. MOG2 activated at approximately 120 cm and was less
selective; the display went black during that run. KNN had good distance
selectivity when it activated, but the user reported long delays around
50 cm even while accepted foreground candidates were logged. Distances
are operator estimates, not individually timestamped labeled trials.

| Metric | absdiff | MOG2 | KNN |
|---|---:|---:|---:|
| Confirmed entries / logged first presentations | 5 | 2 | 3 |
| Completed mirror sessions / restorations | 5 | 2 | 2 |
| Mean switch-to-first-presentation (ms) | 750.34 | 739.95 | 799.20 |
| Min–max switch-to-first-presentation (ms) | 691.6–803.8 | 739.2–740.7 | 746.2–828.1 |
| Completed mirror frames | 891 | 358 | 458 |
| Completed mirror duration (s) | 59.39 | 23.85 | 30.54 |
| Completed session FPS range | 14.99–15.01 | 15.01 | 15.00 |
| Total process elapsed (s) | 122.93 | unavailable | 121.90 |
| User + system CPU time (s) | 23.85 | unavailable | 25.97 |
| GNU time reported CPU (% of one core) | 19 | unavailable | 21 |
| Peak RSS (MiB) | 144.43 | unavailable | 133.48 |
| Process swaps | 0 | unavailable | 0 |
| Exit status | 0 | not reported | 0 |

KNN's third mirror session remained active to shutdown (about 35 seconds
from the logged transition); no final session FPS was provided. Mixed
mode workloads were not matched (different mirror durations, art loading,
and page faults). Total CPU/RSS are not idle-only or algorithm-only
measurements; ranking their resource usage requires matched workloads.
All three recorded similar post-confirmation camera switch/presentation
latencies. This excludes the preceding motion/foreground evidence and
confirmation time, and is not optical latency.

KNN printed accepted candidates at 20:46:20, :22, :25 (40.9%, 69.1%,
79.1%), but Entry was confirmed only at :26. At 20:47:14, :16, :19 it
reported accepted areas 74.1%, 72.4%, 72.3%, confirming at :20.
An accepted candidate represents a single positive observation; the
state machine requires consecutive positive observations spanning 500 ms,
resetting on ABSENT, UNKNOWN or a gap over 500 ms. Gate logs are
rate-limited and do not show all observations; gaps in evidence or motion
interruptions are plausible, but the exact reason for delay is unproven.
No need to change KNN thresholds or confirmation semantics based on this
log alone. Similar intermittent candidates are visible for absdiff.

MOG2 log contains `ERROR: Could not queue pageflip: -22` followed by
a logged artwork presentation at 20:44:59 and later accepted candidates.
User reported a black screen. The excerpt has no shutdown, resource
summary, or confirmed desktop restoration. Cause is not established;
treat this as a separate KMSDRM/display stability finding, not proof of
a MOG2 computation failure. Check display-manager/recovery-timer journal
and reproduce separately if necessary.

**Decision:** absdiff is the provisional preferred candidate for further
testing based on user-observed near/far behavior, responsiveness and the
complete successful run. Keep the NumPy baseline and all selectable
backends, leave defaults unchanged pending user decision, and do not
infer a reliable 60 cm cutoff or verified Zero 2 W compatibility.
MOG2 comparison is incomplete and the display incident remains open.
Next validate the preferred detector in matched gallery-only and mirror
workloads with CPU/RSS and extended operation; confirmation diagnostics
may help discriminate intermittent evidence from actual capture delay.
No application code changed in this results review.

## T11.1b.3 — Optional live timing and phase diagnostics (2026-12-17)

Added `--motion-diagnostics` to collect actual state-machine confirmation
starts/interruptions/confirmation/presentation events, fresh analysis
counts, reason counts, gap and analysis latency aggregates, CPU and wall
time by gallery/mirror/profile switch phases, and process-wide peak RSS.
The first accepted candidate since entering the gallery phase is not a
ground-truth approach time; elapsed time may include unrelated movement.
Per-phase CPU includes applicable rendering and capture work, but excludes
final teardown. No camera frames or per-sample histories retained.
State-machine presence/absence timing, capture profiles, and gate thresholds
are unchanged. Test coverage includes real state-machine interruption by
foreground rejection and stale gap, exact successful confirmation span,
phase CPU, confirmed but unpresented fallback, integrated synthetic
transitions with instrumentation, CLI opt-in, and dependency-free operation.
Full Mac venv: 449 collected, 448 passed / 1 skipped; system Python:
393 passed / 56 skipped. Diff whitespace check passed. No Pi deployment
or physical test performed. Next perform the short instrumented 120 s
test with absdiff followed by an empty-scene 600 s gallery test using an
appropriately extended desktop recovery timer. See
[instrumented validation procedure](../examples/15-opencv/README.md#instrumented-absdiff-validation).
No code consolidation or commit performed.

### Instrumented physical absdiff session (reported 2026-12-17)

Pi 3B+/C920, KMSDRM/OpenGL 1600×900 rotation 90, SDL 3.2.10 /
SDL_image 3.2.4, OpenCV 4.10.0, 320×240 YUY2/5 gallery and
640×480 YUY2/15 mirror, fixed compensated absdiff, 40% region threshold,
30 s sequential gallery, diagnostic enabled. The user measured activation
at 80 cm and reported failure to activate naturally when approaching
frontally from beyond 100 cm to 40–50 cm; additional movement close to the
camera was required. These physical scenarios were not timestamp-labeled
in the log, so individual candidate events cannot be assigned to distances.

Four entries confirmed/presented; three completed mirror sessions restored
the same artwork (729 frames, 48.60 s combined, 14.99–15.00 FPS).
The fourth mirror session was active at the duration limit. Camera closed,
exit status 0, no warning/error or process swap reported.

| Entry | Uninterrupted confirmation (ms) | First candidate to confirm (ms) | Confirm to present (ms) | First candidate to present (ms) |
|---|---:|---:|---:|---:|
| 1 | 601.3 | 601.3 | 796.4 | 1397.7 |
| 2 | 798.6 | 7000.7 | 823.5 | 7824.2 |
| 3 | 800.1 | 800.1 | 822.0 | 1622.1 |
| 4 | 598.2 | 3201.3 | 858.4 | 4059.6 |

Four interrupted confirmations: three motion_negative, one
foreground_rejected; zero analysis gaps over 500 ms in either mode.
The logged continuous confirmation and switch-to-presentation phases
were generally under one second each; first-candidate delay varied widely.
The first candidate is not a measured physical approach timestamp.
The summary counted 166 motion-negative gallery observations for which
no foreground gate was evaluated, 19 foreground-accepted, 21 rejected,
28 calibrating and 3 motion-baseline observations (237 samples, 298
captured frames). Thus lack of consecutive motion-positive evidence is a
demonstrated interruption cause, but whether a particular frontal
approach exceeded the foreground threshold is unknown: the current
gate short-circuits when adjacent-frame motion is insufficient.

| Phase | Wall seconds | CPU (% of one core) |
|---|---:|---:|
| Gallery (includes initial calibration) | 59.60 | 8.11 |
| Mirror | 53.80 | 24.72 |
| Switch to gallery | 3.38 | 30.62 |
| Switch to mirror | 3.23 | 23.29 |

Gallery mean/max analysis 5.54/15.21 ms; mirror mean/max
8.35/14.22 ms. Gallery maximum observation gap 404.40 ms; mirror
271.45 ms. Overall peak RSS 144.46 MiB, GNU time mixed CPU 17%,
121.99 s total elapsed. Phase CPU includes associated processing,
initial gallery startup, and logging; no long idle-only workload or
per-phase memory measurement was made.

**Decision:** instrumentation validated on target. Frontal approach and
80 cm activation remain product limitations; do not consolidate or commit
yet. Evaluate foreground-region evidence independently of adjacent-frame
motion at low analysis cadence to distinguish approach from frame-to-frame
motion. A foreground threshold crossing/approach cue with a bounded
confirmation window is a candidate alternative; preserve existing
motion-only mirror maintenance, and ensure a stationary foreground does
not immediately retrigger after returning to gallery. The 40% threshold
is an image occupancy heuristic, not a distance; compare measured
80/60/40 cm scenarios before choosing a threshold. No runtime changes
made in this results review.

## Pending Validation

- [x] Integrated gallery with cover fit and physical portrait HDMI presentation under KMSDRM (rotation 90°).
- [x] Desktop restoration after the accelerated KMSDRM benchmark (confirmed by user).
- [ ] Rotated contain/auto fit, local Esc and additional SSH interruption/recovery scenarios.
- [x] At least 50 accelerated changes on Raspberry Pi 3B+ with Wayland (68 observed).
- [x] A 30-minute Wayland session using the current production configuration (30-second interval; 59 changes).
- [x] Initial Wayland accelerated RAM, RSS, peak memory, CPU and swap measurements.
- [x] 30-minute Wayland resource measurements.
- [ ] Broader high-resolution image tests and longer-term memory stability.
- [x] Initial accelerated Wayland/KMSDRM resource comparison using the same interval and logical output size.
- [x] 30-minute normal-interval SDL3 KMSDRM gallery benchmark (59 changes; zero errors/repeats/swap).
- [x] User-confirmed physical image presentation during the normal-interval SDL3 KMSDRM benchmark.
- [ ] Confirm SDL3 KMSDRM desktop restoration; additional dedicated-profile verification.
- [ ] Raspberry Pi Zero 2 W and Raspberry Pi OS Lite.

T02 and T03 evidence does not establish acceptance of every V0.1 criterion or certified support for other models.

## T11.1b.4 — Independent OpenCV detector (2026-12-17)

The previous OpenCV adapter used the legacy NumPy motion gate before
foreground subtraction and for mirror maintenance. This change replaces
that composition, not just the foreground operator. All three OpenCV
selectors now use native resize, grayscale, signed absdiff/compare,
morphological closing, connected-component statistics and changed-pixel
counting. The fixed reference uses a median of empty-scene samples;
foreground brightness compensation estimates the signed offset at the
perimeter. NumPy supports frame views and median reductions only. The
legacy implementations are retained unchanged as explicit comparison
choices. The default camera-driven detector becomes opencv-absdiff;
missing OpenCV leaves the gallery active without switching algorithms.

The new entry check is independent of pairwise motion when armed. After
mirror activation, the latch prevents stationary reentry until the scene
clears below the lower threshold for 500 ms or new qualifying movement
provides confirmed evidence. Existing 500 ms entry confirmation and
four-second inactivity timing, gallery restoration and capture profiles
remain unchanged.

Mac project venv (Python 3.9.6, NumPy 2.0.2, OpenCV 4.10.0):
453 tests collected, 452 passed, 1 skipped. System Python without the
optional dependencies: 453 collected, 394 passed, 59 skipped.
Diff whitespace check passed. Synthetic tests cover native signed
brightness correction, foreground region measurement, gradual approach
without legacy detector construction, stationary latch, retreat/rearm,
deliberate motion reentry, adapter errors, geometry changes, timing and
integrated switching.

No new packages installed, no Raspberry Pi commands executed, no commit
or push. The 40% threshold is provisional because native pixel component
area differs from the legacy tile estimate. Physical validation is
pending for measured 120/80/60/40 cm movement and slow frontal approach,
stationary timeout/reentry, lighting, per-mode CPU, peak RSS and analysis
gaps. Pi Zero 2 W remains an untested minimum design target.

### Independent OpenCV physical session (reported 2026-12-17)

User reported that a direct frontal approach now activates mirror without
the additional close-range movement previously required. However, activation
was estimated at about 100 cm, beyond the desired approximately 60 cm.
Distance estimates were not timestamp-labeled, so particular foreground
percentages cannot be assigned to measured distances.

Pi 3B+/C920, SDL3 KMSDRM/OpenGL 1600×900 rotation 90, OpenCV 4.10.0
(single reported thread, OpenCL disabled), 320×240 YUY2/5 gallery,
640×480 YUY2/15 mirror, 40% foreground threshold and 120 s run.
Four entries confirmed/presented, four completed mirror sessions
(1,138 frames, 75.82 s total, 15.00–15.02 FPS), four restorations of
the same artwork. No interrupted confirmations, no reported runtime
errors, and zero observation gaps over 500 ms. Camera closed at the end.

| Metric | Previous shared motion/OpenCV path | Independent OpenCV path |
|---|---:|---:|
| Gallery CPU (% of one core) | 8.11 | 6.31 |
| Mirror CPU (% of one core) | 24.72 | 28.40 |
| Mean gallery analysis (ms) | 5.54 | 3.10 |
| Mean mirror analysis (ms) | 8.35 | 3.79 |
| Peak process RSS (MiB) | 144.46 | 145.27 |
| Interrupted entry confirmations | 4 | 0 |

Phase CPU is observational, not a controlled matched workload. Gallery
analysis max 59.18 ms, mirror max 4.55 ms, with maximum observation gaps
404.13 and 272.17 ms respectively. Candidate-to-presentation times:
1596.6, 1394.3, 1347.3, 1372.5 ms (mean 1427.7 ms); camera
switch-to-first-presentation mean 772.3 ms. No optical latency inference.

Eleven foreground_latched observations occurred, including approximately
49.5% and 49.4% after the third return, followed by an accepted 57.3%
observation while disarmed. The log demonstrates latch behavior but does
not independently establish whether the operator was stationary.
The first logged foreground coverage after calibration was 4.6%;
the final gallery period showed approximately 27–28%. Scene occupancy
and lighting were not independently recorded; this is not proof of
background drift.

Next: repeat the same physical procedure with the existing CLI threshold
set to 55% (no detector code change), using measured distance stages and
unchanged camera placement and lighting. Compare at 120, 100, 80, 60
and 40 cm, slow frontal approach, stationary timeout and reentry.
Adjust threshold only after the observed near/far separation; 55% is
a trial value, not a calibrated distance. Keep the current default
40% until target behavior is validated. No commit/push.

### Foreground threshold comparison (reported 2026-12-17)

Three sequential runs on the same Pi 3B+/C920, OpenCV 4.10.0 and SDL3
KMSDRM/OpenGL configuration. User reported 55% remained too sensitive
(similar to 40%), 65% activated around 65 cm and felt best, and 70%
activated around 65–70 cm but the program appeared to hang. Distance
values are operator estimates, not timestamp-labeled measurements.

- 55%: two confirmed/presented entries visible, one completed 195-frame
  mirror session at 15.01 FPS. Second entry had multiple interruptions
  including the post-mirror latch and a 15.37 s first-candidate-to-present
  interval. No final diagnostics summary or shutdown log supplied;
  reasons for ending this run are unknown.
- 65%: completed 120 s, three entries and restorations, 665 frames in
  44.33 s (14.99–15.00 FPS), two foreground-rejected interruptions and
  zero observation gaps over 500 ms. Candidate-to-present durations
  2056.8, 2452.4 and 1557.3 ms; camera switch-to-presentation
  847.4, 841.7 and 744.4 ms. Gallery/mirror analysis means
  3.094/3.575 ms; phase CPU 6.97/26.69% of one core, process peak
  RSS 133.78 MiB. Final summary and camera shutdown logged.
- 70%: one entry confirmed/presented after 2263.3 ms from first
  candidate, one 154-frame/10.26 s mirror session, then return to
  gallery. Repeated native SDL KMSDRM `Could not queue pageflip: -22`
  after entry, including on artwork restore. Logs show capture and
  detector continued after the first pageflip error; no final summary
  or shutdown visible. This is a recurring output issue (also observed
  in the earlier MOG2 comparison), not evidence that the 70% threshold
  causes a hang. Logged frame counts do not prove visible presentation
  during native errors. Root cause and shutdown status are unknown.

Raw foreground before brightness compensation sometimes exceeded 80–90%
while corrected coverage was substantially smaller. This supports keeping
the compensation, but occupancy and illumination were not independently
measured. A higher threshold may miss a close subject because region
coverage depends on scene, framing, posture and contrast, not just distance.

**Decision:** 65% is the preferred trial threshold; retain the configurable
40% default until repeated measured-distance and stability tests. No need
to test 80% unless a shorter activation zone is specifically desired.
Repeat 65% with a fresh desktop recovery timer scoped to one run, and
check whether the display manager restarted near any incident. Capture
kernel DRM/VC4 messages, display-manager journal and process status if
the error recurs. The earlier five-minute recovery timer might expire
during multiple consecutive tests; this is a hypothesis, not a diagnosed
cause. References for the output incident: SDL KMSDRM source
(https://github.com/libsdl-org/SDL/blob/main/src/video/kmsdrm/SDL_kmsdrmopengles.c),
SDL issue #16174 (https://github.com/libsdl-org/SDL/issues/16174; different
device/version), and Raspberry Pi DRM forum
(https://forums.raspberrypi.com/viewtopic.php?t=388536; different setup).
No code/configuration changes or commit.

## T11.1b.5 — OpenCV consolidation (2026-12-17)

Owner selected 65% connected foreground coverage after the physical trials
(approximately 65 cm in the tested setup). The CLI and OpenCV adapter now
share this default; `--foreground-percent` remains an explicit override.
OpenCV absdiff is the default; native MOG2 and KNN remain selectable
experimental OpenCV models. Removed the six custom Python/NumPy analysis
modules, seven exclusive test files and the retired motion-only example
directory. The isolated OpenCV operator diagnostic now exercises only
OpenCV models. Shared capture, rendering, detector protocol, mode
controller, diagnostics and gallery were retained; NumPy remains required
for OpenCV frame arrays and median reductions. No native dependencies or
hardware configuration changed.

Mac project venv: 374 tests collected, all 374 passed. System Python:
374 collected, 363 passed and 11 skipped (optional OpenCV/NumPy).
All three OpenCV synthetic operator smoke checks passed. CLI regression
tests cover the new default, explicit model and threshold overrides,
rejection of removed selectors, and gallery fallback without OpenCV.
Synthetic integration uses the selected threshold. Diff whitespace check
passed. No Raspberry Pi run, commit or push in this cleanup. Historical
results above remain evidence of prior revisions; retired diagnostic
commands are not executable in the current checkout. Dedicated KMSDRM
stability and Pi Zero 2 W acceptance remain pending.

## T12/T13 — Console boot baseline (2026-12-21)

Owner reported completing the persistent console-boot setup using
`systemctl set-default multi-user.target` and reboot. Post-boot command
output has not yet been supplied, so display-manager inactivity, SSH,
DRM availability and resource baseline are pending confirmation. The
existing desktop installation is retained; this is not OS Lite validation.
The [console-boot stability procedure](../examples/14-motion-integration/README.md#preferred-stability-test--boot-to-console-t12t13)
records a controlled 120-second absdiff/65% lightweight KMSDRM retest
without desktop recovery timers, including kernel and display-manager
journals. No physical run or root cause is established yet.


### T12.1 — Initial console-boot motion retest (2026-12-21)

The owner supplied the final application log for a bounded 120-second
absdiff/65% lightweight run after configuring console boot. Initial
launch failed with exit 127 because the relative venv interpreter could
not be found; the subsequent launch completed with exit 0 and logged
camera closure. The trailing shell message `timeout:: command not found`
appeared after the successful exit status and is not an application
failure; its exact cause is not established.

- Two confirmed entries, both presented, no entry interruptions.
- Gallery phase: 92.852 s, 455 frames, 363 analysis samples,
  8.34% CPU of one core, 3.747 ms mean analysis and 404.29 ms maximum
  observation gap.
- Mirror phase: 24.051 s, 363 frames, 98 analysis samples,
  24.47% CPU of one core, 3.274 ms mean analysis and 272.14 ms maximum
  observation gap. About 15.09 captured frames per phase second,
  not independently measured displayed FPS.
- Both phases reported zero observation gaps over 500 ms. Profile switch
  phases totaled 1.466 s to mirror and 1.862 s to gallery.
- Process peak RSS 174.61 MiB versus 133.78 MiB in the prior 65% run.
  This is a peak comparison, not evidence of a leak; sample RSS over time
  during the longer run.
- Oversized JPEG resized from 1920x2644 to 1487x2048 and presented
  according to the log.
- The supplied final excerpt contains no pageflip errors, but the full
  application log, kernel/display-manager journals, post-boot service
  states and visual observations have not been supplied. Confirm these
  before declaring T12.1 fully passed or attributing the prior KMSDRM
  incident to the desktop.

Next: confirm visual behavior and journal evidence, then repeat in the
same configuration for 30 minutes, recording repeated transitions,
CPU/RSS over time, temperature, errors and normal shutdown.


## T12.2 — 30-minute console-boot motion stability run (2026-12-22)

Reviewed the six owner-supplied log/report files from the Pi 3B+/C920
run (22:27:57–22:58:03 local time, 1800.000 s of measured runtime).
SDL 3.2.10/SDL_image 3.2.4, KMSDRM/OpenGL, native 1600x900 output,
rotation 90°, ten local images, sequential order, 30 s interval, cover
fit with 40% crop limit, OpenCV 4.10.0 absdiff fixed reference (65%,
one thread, OpenCL disabled), 320x240 YUY2/5 gallery and 640x480
YUY2/15 mirror. This is the pre-mat runtime, not a mat or systemd test.

| Metric | Result |
|---|---:|
| Exit status | 0 |
| Confirmed / presented entries | 10 / 10 |
| Completed mirror sessions / same-artwork restorations | 10 / 10 |
| Artwork presentations (including initial, excluding restores) | 48 |
| Mirror session FPS range | 14.99–15.01 |
| Confirmed entry to first presentation | 690.9–850.0 ms (mean 772.1 ms) |
| Gallery / mirror phase CPU (one core) | 6.58% / 26.83% |
| Overall CPU from summed phase times (one core) | 9.46% |
| Gallery / mirror mean analysis | 3.09 / 3.60 ms |
| Gallery / mirror gaps over 500 ms | 8 / 0 |
| Gallery / mirror maximum observation gap | 1084.36 / 273.01 ms |
| Process peak RSS (application diagnostic) | 186.77 MiB |
| RSS after first 10 s / last sample | 119.56 / 140.61 MiB |
| Maximum sampled RSS (10 s cadence) | 156.17 MiB |
| Minimum available system RAM | 587.61 MiB |
| Maximum sampled temperature | 37.014 °C |
| Swap used (all samples and after exit) | 0 MiB |

The application logged no warnings, errors, exceptions or pageflip
failures; final camera closure was logged. Kernel and display-manager
reports both contained "No entries". No startup service-state report
was supplied, so desktop inactivity is not independently established
and the earlier pageflip failure's cause remains unproven. The process
PID was unchanged across all 180 samples. RSS increased during warmup
and later fluctuated around 130–144 MiB, with the final sample at
140.61 MiB; this does not demonstrate an ongoing leak, but the higher
186.77 MiB transient peak and longer-run behavior require monitoring.
System available RAM after exit was 709 MiB. The 10-second CPU samples
are lifetime averages, not instantaneous load. No physical Zero 2 W
test has been performed.

**Detection responsiveness remains open.** The owner reported slow
activation even very close to the camera, including hand movement.
There were 39 interrupted entry confirmations: 31 foreground_rejected
and 8 foreground_latched. Examples:

- 22:41:32–22:41:41: several accepted samples (up to 77.0%) interleaved
  with rejected samples; confirmation interrupted repeatedly after
  about 204–802 ms before the eventual entry.
- 22:38:03–22:39:00: large foreground repeatedly rejected by the reentry
  latch (armed=False); accepted samples also occurred, but did not
  sustain confirmation. The next confirmed entry was at 22:41:41.
- 22:44:21–22:45:02: intermittent accepted samples even up to 78.8%,
  repeatedly interrupted by both rejection and latch, then confirmed.

These are illustrative intervals, not measured approach-to-screen
latencies: physical movements and distances were not timestamped.
Current code requires uninterrupted PRESENT observations for one
second; after leaving mirror mode, rearming requires 0.5 s below
48.75% foreground or at least 18% central inter-frame motion for each
accepted sample while the foreground is at least 65%. Both the strict
size gate and the reentry policy can therefore suppress detection.
Fixed-reference foreground values also rose from near zero initially
to roughly 52% at the end; no empty-scene label is available, so
lighting/reference drift is a hypothesis, not a confirmed cause.

The bounded runtime completed successfully, with no observed
render/capture crash, but interaction acceptance remains pending.
Recommended next: isolate size-threshold flicker and reentry behavior,
log motion strength and rearm transitions, compare a bounded temporal
confirmation/hysteresis policy against the 65% baseline, and verify
measured near/far, stationary and deliberate reentry scenarios. Keep
the four-second mirror inactivity rule and camera failure behavior.
Then repeat the longer stability run. No runtime code or device
configuration was changed as part of this review.


## T12.3 — Camera entry responsiveness candidate

Implemented on the Mac after T12.2. Local source inspection establishes
that the previous live composition used 500 ms strict confirmation
(the generic controller default was one second); the new candidate
uses one second, full threshold 65%, 60% hold threshold at the default
configuration, and at most one negative sample per attempt. A second
negative, unknown evidence, stale gap or camera loss cancels entry;
a positive final sample is mandatory. The previous 18% continuous
reentry motion gate is replaced by an 8% central motion onset with the
full foreground threshold, followed by nearby foreground confirmation.
Four-second exit, capture profiles, frame dimensions, analysis cadence,
OpenCV operations, and failure fallback are unchanged. No added
dependency or frame history. Diagnostics record tolerated samples,
reactivation onset/motion and rearming; confirmation_ms replaces the
historical uninterrupted_ms label.

Mac project venv: 397 unit tests passed (12 new), including synthetic
threshold sequences, a single missed sample, second miss reset, gap and
unknown resets, stationary/reentry behavior, no distant reentry, and
unchanged mirror exit/fallback. Existing integrated fake-capture and
native OpenCV synthetic tests pass. Actual Pi responsiveness, false
activation rates and resource impact have not yet been measured.
The longer confirmation is a deliberate trial, not a claim of faster
end-to-end response. No Pi deployment, configuration change or commit.
See the [T12.3 physical procedure](../examples/14-motion-integration/README.md#t123--entry-responsiveness-validation).

### T12.3 — Physical responsiveness review (2026-12-22)

Reviewed the supplied six-minute Pi 3B+/C920 application log
(23:17:40–23:23:40) with the new policy confirmed at startup. Owner
reports delayed frontal approach response (approximately 1–2 seconds)
and missed lateral movement at close range until turning/moving the
head. The exact timestamps/distances of individual physical actions
were not marked.

- Exit 0, final camera closure, nine confirmed and presented entries,
  nine completed mirror sessions at 14.99–15.00 FPS, no logged
  warnings/errors. One interrupted confirmation and one tolerated
  negative sample; five reactivation candidates logged.
- Successful confirmation duration: mean 1134.1 ms (1001.6–1399.7 ms).
  Confirmation-to-presentation: mean 810.5 ms (736.2–861.2 ms).
  Mean sum 1944.6 ms, excluding time before the successful candidate.
  One interrupted attempt at 23:18:46 delayed the first-candidate to
  presentation metric to 12181.4 ms; this is not a timestamped user
  approach latency. Other eight first-candidate to presentation times
  ranged from 1799.6–2254.6 ms.
- Extended intervals of foreground rejection despite corrected region
  readings around 51–58% (e.g. 23:22:10–23:23:08), below the 65% entry
  threshold. At 23:21:29–23:21:37 corrected region was around 58% while
  raw coverage was 92–94%; the next accepted reactivation reached 69.1%
  with 43.6% central motion. Raw and compensated connected region
  measures are not equivalent to distance. This illustrates the
  coverage gate limitation independently of confirmation timing;
  the exact user action at that moment is unknown.
- Gallery/mirror CPU 7.32/26.92% of one core; peak RSS 187.46 MiB;
  mean analysis 3.37/3.62 ms; one gallery gap over 500 ms (maximum
  1085.95 ms), none in mirror. No kernel or resource sampling report
  was supplied for this run.

Responsiveness acceptance remains open. Recommend a controlled diagnostic
comparison at 55% with the current policy (do not adopt it as default:
prior trials found excessive range at 55%), then evaluate shorter
confirmation and alternative spatial evidence separately. Also evaluate
a single continuous VGA capture session with 4 Hz gallery analysis
against the current two-profile camera reopen design: it could remove
most of the observed profile-switch delay, but idle capture cost and
detector calibration geometry must be validated on target hardware.
Do not attribute the missed movements to CPU saturation. No runtime
changes made during this review.

### T12.3 — Provisional threshold decision and deferral

The owner reports that the 55% trial immediately detected at about
80–100 cm, but lateral movement around 60 cm still required additional
movement. No timestamped log or quantitative metrics were supplied for
that trial. The owner selected 60% as the provisional development
default and requested deferral of further proximity work. No 60% physical
acceptance data has been supplied. This sets 55% hold and 45% rearm;
one-second confirmation, one tolerated negative sample, 8% reentry
motion threshold, four-second mirror exit, and capture profiles are
unchanged. CLI override remains available. Updated the detector default,
unit expectations, and dedicated service argument. Mac project venv:
397 tests passed. Resume T14.1 manual service validation; retain spatial
discrimination and shorter/persistent-capture latency evaluation under
T12.4. No Pi deployment or service configuration changed by this review.

## T14.1 — Initial systemd deployment candidate (2026-12-22)

Prepared `deploy/systemd/art-mirror@.service` and its deployment guide
on the Mac while the Pi stability test was running. The template uses the
existing non-root account, console boot guard, known KMSDRM configuration,
SIGINT cleanup, capped failure restarts and journald. No production Python
code, Pi installation, global logging configuration or boot setting changed.
Mac project venv regression suite: 374 tests passed. Diff whitespace check
passed. systemd-analyze is unavailable on the Mac; native unit verification,
actual device access outside an SSH session, service lifecycle, restart
behavior, journal persistence and reboot acceptance remain pending on the Pi.


### T14.1 — Owner-reported service test

After receiving the manual systemd installation/start/stop procedure and
full project synchronization command, the owner reported that the test
worked well. Individual command outputs, service lifecycle details and
journal evidence were not supplied; confirm these before marking the
manual acceptance checklist complete. Boot enablement, reboot and
unexpected failure recovery remain unverified.

### T14.2 — Automatic boot test

The owner reported successful execution of the enable-and-reboot
procedure for the dedicated systemd service. Automatic startup is
owner-confirmed on the Pi 3B+; individual service status, desktop state,
and journal outputs were not supplied. Unexpected process termination,
camera-absent fallback under systemd, restart limits and rollback are
separate pending acceptance scenarios. No direct device changes were
made from the Mac during this review.

### T14.2 — Unexpected process termination

The owner confirmed that the controlled one-time SIGKILL recovery test
worked on the Pi. The service recovered according to the owner; the
MainPID, NRestarts and journal outputs were not supplied, so restart
timing and counters were not independently measured. Repeated-failure
rate limiting, camera-absent startup, and rollback remain unverified.

### T14.2 — Startup without camera

The owner reported that the controlled startup-without-camera and
camera restoration procedure worked. Gallery-only behavior and normal
operation after reconnect/restart are owner-confirmed; exact journal
output and restart counters were not supplied. The core dedicated
service scenarios (manual operation, boot, single unexpected exit and
camera-absent startup) are now owner-confirmed. Extended operation,
failure-rate limiting, detailed journal evidence and rollback remain
pending; resume visual mat validation without treating all deployment
acceptance criteria as complete.

## T25 — Digital mat initial implementation (2026-12-22)

Implemented opt-in SDL3 mat with validated immutable config and pure inset
geometry, preserving disabled output and bypassing mirror/black fallback.
Default configuration and Raspberry Pi runtime were not changed.
Mac venv: 385 unit tests passed (11 new). Native SDL 3.4.22 / SDL_image
3.4.10 dummy/software gallery smoke test passed, including nine mat
fit/rotation combinations checking rendered pixels, mirror bypass and
artwork restoration. No physical display or camera used in these checks.
Pi SDL 3.2 compatibility, visible aesthetics and resource impact remain
pending. No new dependency, commit or push.


### T25 — Preserve complete artwork with mat (2026-12-23)

Owner reported cropped images and unreadable text at artwork borders
during the initial physical mat test. The initial implementation applied
the configured cover/auto fit inside a smaller inset, so cropping was
expected with cover; distortion itself was not measured. Owner requests
proportional, complete artwork within the mat. Revised SDL3 artwork draw
to force contain when mat is enabled, independent of configured fit.
Unframed gallery, mirror fitting, black fallback, rotation, margin and
color retain previous behavior. No change to configuration or dependencies.

Mac venv: all 399 unit tests passed (two additional renderer tests).
Native SDL 3.4.22 / SDL_image 3.4.10 dummy/software smoke test passed:
all four distinctly colored artwork edges remain visible across nine
mat-enabled fit/rotation combinations; mirror bypass, restoration and
black fallback also passed. Native output is not a physical display
test. Corrected Pi visual acceptance (including poster text and
different source aspect ratios) and performance comparison pending.
No Pi deployment performed during this change.

### T25 — Mat size feedback (2026-12-23)

Owner supplied physical display photos of the revised contain mode.
Artwork appears centered with the complete image extent, but the owner
finds the vertical margins excessive, particularly for portraits and
near-square concert posters. Local source dimensions were inspected:
Marilyn 630x800, Dune 1012x1500, The Offspring 1179x1134, Linkin Park
640x640. The existing geometry, for logical 900x1600 output, predicts
respectively 720x914, 720x1067, 720x692 and 720x720 with a 10% mat;
with a 5% mat it predicts 810x1028, 810x1200, 810x779 and 810x810.
These are calculated dimensions, not physical pixel measurements.
Recommend comparing the existing 5% margin setting before adding an
adaptive mat policy. Near-square sources cannot fill portrait output
without cropping, distortion or additional background. No change to
rendering code or configuration; final visual acceptance remains open.

Owner subsequently tested a black mat (`#000000`) with 3% margins on the
physical display and reports improved appearance but excessive top and
bottom space. Photos include Helloween (1920x2644) and a portrait print
(1290x1800). Calculated complete-image sizes at logical 900x1600 are
846x1165 and 846x1180 respectively; even with zero margin they are only
900x1239 and 900x1255. This confirms a geometric aspect-ratio constraint,
not an adjustable margin issue. Consider optional background treatments
(e.g. solid or blurred artwork-derived background) separately from the
mat without altering the original artwork. No implementation approved
or made in this follow-up.

### T25 — Configurable adaptive mat color (2026-12-23)

Owner approved configurable solid/adaptive background color. Implemented
`mat.color_mode` (default `solid`, optional `adaptive`) in SDL3. Adaptive
mode samples up to 64 perimeter pixels on the decoded texture-bounded
surface, ignores alpha below 128, and uses 75% of the mean RGB. Configured
color remains the fallback for color-key surfaces, unreadable pixels or
no sufficiently opaque samples. Cached RGB is reused on redraw and is
committed only after successful presentation; mirror and black fallback
remain unchanged. No geometry, original image, user config or dependency
changes.

Mac: 404 unit tests passed (five additional tests). Native dummy/software
smoke test passed, including adaptive color changes and transparent
fallback at 0/90/270 rotations as well as the existing fixed-mat and
mirror checks. Local artwork palette samples at 3%: Marilyn #39886F,
Dune #84765F, Helloween #2C1A1A, The Offspring #0E111C, Linkin Park
#671B22, portrait print #5E5D56. These are computed RGB values, not
physical display observations. Pi SDL3 3.2 runtime, visual acceptance
and resource comparison pending. No Pi deployment, commit or push.

Owner reports satisfaction with adaptive color appearance and proposes a
further optional edge-adaptive treatment: extend independently sampled
colors from the top, bottom, left and right artwork edges into the
surrounding mat with smooth transitions. Preserve existing solid and
single-color adaptive modes, artwork proportions and mirror behavior.
Candidate approach: small interpolated background texture, generated per
artwork/layout rather than per video frame. Design and implementation
pending approval; no new runtime measurements supplied.

### T25 — Adaptive edge extensions (2026-12-23)

Owner approved the third `mat.color_mode` value `adaptive_edges`.
Implemented independent 16-position edge profiles with shared corners,
three-point smoothing (preserving endpoints), nearest-edge projection
outside the artwork and smooth weighted interior blending for alpha.
The already decoded surface is sampled at most 64 times, with duplicate
coordinates eliminated. Configured color substitutes for low-alpha
samples and is the solid fallback for color-key surfaces, read failures
or entirely transparent sampled edges. Unlike single-color adaptive mode,
no global darkening is applied. The texture is 64x64 RGBA32 (16 KiB pixel
payload), renderer-limited, with linear scaling and the same rotation as
artwork; no changes to contain geometry. Reuse it across gallery redraws;
rebuild on changed edge profiles/layout, release on mirror entry, fallback,
black and shutdown. No new dependencies or user configuration changes.

Mac: 413 unit tests passed (nine additional tests). Native SDL3
3.4.22/SDL_image 3.4.10 dummy/software smoke test passed for four distinct
edge colors, original center, rotation at 0/90/270, mirror bypass,
restoration, transparent fallback and black output, plus all preceding
solid and adaptive checks. Unit tests also cover changing colors along an
edge, corner continuity, texture caching/resizing, release and failed
presentation cleanup/recovery. Native readback is not a physical screen
or performance measurement. Pi SDL3 3.2/KMSDRM visual acceptance and
resource impact remain pending. No Pi deployment, commit or push.

### T25 — Owner visual acceptance on Raspberry Pi (2026-12-23)

Owner reports the adaptive edge presentation integrates the artwork well
regardless of its size and supplied four physical display photos: a
vintage print, Marilyn Monroe, Man With a Mission and Dune. In the
photographs, the pale/dark upper and lower extensions of Dune and the
concert poster and the turquoise surround of Marilyn are visually
consistent with the corresponding artwork edges. The complete artwork
extent appears preserved; cables obscure small portions of the display
in some photos. Visual acceptance recorded for the examples shown, not
a quantitative pixel, latency, memory or CPU measurement. Recommended
owner trial setting is adaptive_edges with 3% margin; existing solid and
adaptive modes remain available. Actual settings were not supplied with
the photographs. Mat-specific physical mirror round-trip and matched
resource comparison remain open; no further visual changes requested.

### Pre-commit review — runtime stability and digital mat (2026-12-23)

Reviewed production imports, top-level symbols, example references, working
configuration and documentation. No unreferenced production module or
obsolete detector implementation was identified; retain SDL2 and the
standalone diagnostics as reproducible baseline/validation tools. Restore
the tracked SDL2-compatible gallery configuration and keep customized
settings in an ignored local configuration. Exclude raw local benchmark
output from version control. Correct the digital mat example to reference
the existing synthetic JPEG/PNG fixtures, and update current runtime,
service and mat status in the README, specification and architecture.
Historical benchmark records and unresolved acceptance criteria are retained.

Mac: all 413 application unit tests and 42 example unit tests passed (455
combined). Native dummy/software SDL3 gallery, mirror and interactive
transition checks passed; SDL3Capture synthetic YUY2/MJPG conversion passed.
The documented adaptive-edge gallery CLI example discovered two fixtures,
presented both and exited cleanly on SIGINT (130). No physical camera or
Pi deployment was performed in this review; mat-specific resource impact,
physical mirror round-trip and remaining service acceptance stay pending.

### Provisional threshold adjustment (2026-12-23)

Owner reports excessive activation distance at 60% and requests 63%.
Updated detector/CLI default and dedicated systemd template to 63%; hold
is 58% and rearm is 47.25% under the unchanged hysteresis and latch rules.
One-second entry confirmation and four-second mirror inactivity remain
unchanged. Updated threshold boundary tests and current documentation;
older 60% and 65% measurements remain historical. All 413 application
unit tests passed on Mac. No new physical distance measurements supplied;
target retest remains open. The tracked config.json now explicitly
includes the adaptive_edges mat preset with 3% margin, disabled for
compatibility with the default SDL2 CLI. The existing local configuration
is preserved. No target deployment performed.
