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

**V0.1 result: 144/144.** No native SDL, display, camera or real timers required.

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

## Pending Validation

- [ ] Integrated gallery, cover fit, portrait presentation and physical HDMI rotation with KMSDRM.
- [ ] Local Esc, SSH interruption and desktop restoration.
- [ ] At least 50 accelerated changes and a session of at least 30 minutes using production configuration; extend duration if necessary.
- [ ] Available RAM, RSS, peak memory, CPU, swap, high-resolution images and stability.
- [ ] Comparison with and without a desktop under equivalent conditions.
- [ ] Raspberry Pi Zero 2 W and Raspberry Pi OS Lite.

T02 and T03 evidence does not establish acceptance of every V0.1 criterion or certified support for other models.
