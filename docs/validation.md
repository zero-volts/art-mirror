# Validation and Benchmarks

## Scope and Status

Art Mirror V0.1 implements the gallery, CLI, configurable playback order and renderer rotation. Component tests and basic operation on Raspberry Pi 3B+ have been verified. Full product acceptance and the dedicated profile remain pending.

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

## Pending Validation

- [ ] Integrated gallery, cover/contain/auto fit, portrait presentation and physical HDMI rotation with KMSDRM.
- [ ] Local Esc, SSH interruption and desktop restoration.
- [ ] At least 50 accelerated changes and a session of at least 30 minutes using production configuration; extend duration if necessary.
- [ ] Available RAM, RSS, peak memory, CPU, swap, high-resolution images and stability.
- [ ] Comparison with and without a desktop under equivalent conditions.
- [ ] Raspberry Pi Zero 2 W and Raspberry Pi OS Lite.

T02 and T03 evidence does not establish acceptance of every V0.1 criterion or certified support for other models.
