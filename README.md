# Art Mirror

Art Mirror repurposes an old or unused HDMI monitor as a standalone digital picture frame for artwork and photographs. It is designed for Raspberry Pi and other resource-constrained devices.

Art Mirror also provides an optional SDL3 camera-driven mirror mode and a configurable digital mat. The gallery, camera-driven switching, adaptive edge mat and core dedicated systemd startup/recovery scenarios have been tested on Raspberry Pi 3B+. Proximity accuracy, extended stability, matched mat resource measurements and minimum-hardware validation remain open. The standalone gallery remains the default CLI mode.

## Features

- Local JPEG and PNG image gallery.
- Fullscreen portrait presentation with configurable cover, contain or adaptive fitting, without aspect-ratio distortion or animations.
- Automatic in-memory downscaling when images exceed the renderer's maximum texture dimensions.
- Automatic image changes at a configurable interval.
- Random or sequential playback, without repeating an image within the same cycle.
- SDL2 gallery baseline and SDL3 renderer for gallery, digital mat and mirror.
- Optional solid, single-color adaptive and edge-adaptive digital mats that preserve the complete artwork.
- Dedicated console startup with a systemd template, journal logging and bounded restart policy.
- Manual mirrored live video with reusable streaming textures, automatic HD-first camera selection and a lightweight capture profile.
- Explicit 90° or 270° rotation for landscape outputs.
- Invalid image handling, a black screen when no images are available, and console logging.
- Experimental motion-driven gallery/mirror switching, low-rate idle capture, same-artwork restoration and gallery-only recovery on camera/detector failure.
- Modular Python implementation with automated tests, including optional OpenCV detector tests.

## Platforms

| Platform | Status |
|---|---|
| Raspberry Pi 3B+ · 64-bit Raspberry Pi OS | Gallery operation verified under the Wayland desktop. |
| macOS ARM64 | SDL2 Cocoa/Metal graphics verified; SDL3 native dummy/software gallery and mirror checks passed. SDL3 live camera preview remains pending. |
| Raspberry Pi 3B+ · KMSDRM | Gallery and manual mirror tested at 1600×900 with 90° rotation; 30-minute gallery benchmark and VGA/HD manual mirror runs passed. Real-motion lightweight transitions verified at 15 FPS, but distant motion can still activate the mirror. Console startup, reboot, unexpected-exit recovery and camera-absent startup/restart are owner-confirmed; full service acceptance and mat-specific resource testing remain pending. |
| Raspberry Pi Zero 2 W · 512 MB | Minimum design target; physical testing pending. |

## Installation

Baseline requirements: Python 3, SDL2, SDL2_image and PySDL2. Tested with Python 3.9.6 on macOS and Python 3.13.5 on Raspberry Pi OS.

**macOS** (from the repository root):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install PySDL2==0.9.17 pysdl2-dll==2.32.10
```

**Raspberry Pi OS (64-bit)**:

```bash
sudo apt update
sudo apt install --no-install-recommends python3-sdl2 libsdl2-2.0-0 libsdl2-image-2.0-0
```

For SDL3 gallery, digital mat or mirror operation, install native SDL3 and SDL3_image 3.2 or newer (Homebrew packages `sdl3 sdl3_image` on Mac, APT runtime packages `libsdl3-0 libsdl3-image0` on Raspberry Pi OS Trixie). No additional Python package is needed for SDL3 gallery or manual mirror operation. Install only the runtime required by the selected adapter, or keep both available for separate benchmark processes. See [SDL3 gallery evaluation](examples/09-sdl3-gallery/README.md) and [manual mirror guide](examples/11-sdl3-mirror/README.md).

Camera-driven mode requires NumPy and OpenCV in the Python environment running Art Mirror. Use a platform-local environment with the headless OpenCV binding; see the [installation and smoke test guide](examples/15-opencv/README.md). Gallery and manual mirror do not require either package.

Use each platform's native libraries. Do not transfer virtual environments or binaries between macOS and Linux.

## Usage

Run in a development window using the included synthetic test images:

```bash
PYTHONPATH=src .venv/bin/python -m art_mirror --windowed --config examples/03-gallery/config.json
```

On Raspberry Pi, from an active graphical session:

```bash
PYTHONPATH=src python3 -m art_mirror --config examples/03-gallery/config.json
```

To use your own gallery, place JPEG/PNG files in `images/` and run without `--config`. The directory contains no third-party images; local image files are excluded from Git.

Configuration is loaded at startup. The tracked `config.json` is a portable SDL2-compatible gallery example, including an optional digital mat preset (disabled by default; enable it with `--renderer sdl3`). For local customization, copy it to `config.local.json` (excluded from Git) and select it with `--config config.local.json`. Preserve the Pi-local configuration when transferring code; the service defaults to `config.json`. Example gallery settings:

```json
{
  "images_directory": "images",
  "interval_seconds": 30,
  "order": "sequential",
  "fit": "auto",
  "auto_crop_limit_percent": 40
}
```

| Parameter | Default if omitted | Description |
|---|---|---|
| images_directory | images | Absolute path or path relative to the JSON file. |
| interval_seconds | 600 | Positive, finite number of seconds between image changes. |
| order | random | random shuffles each cycle; sequential sorts by case-insensitive filename. |
| fit | cover | cover fills the output with centered cropping; contain displays the complete image with black margins when needed; auto selects one of the two per image. |
| auto_crop_limit_percent | 40 | Maximum estimated percentage of source image area that cover may crop in auto mode (0–100, inclusive). |

For posters or photographs where all content must remain visible, set `"fit": "contain"` and restart. With `"fit": "auto"`, the renderer calculates the estimated cover crop from the texture and logical output aspect ratios: it selects cover at or below the configured limit and contain otherwise. The default limit is 40%; a smaller value preserves more of the image. This is geometric fitting, not content or subject detection. Each new auto-mode presentation logs the estimated crop and selected mode. Texture-limit downscaling is independent of fitting and does not modify the original files.

### Optional digital mat (SDL3)

Add the following object to the existing JSON configuration (the omitted
or disabled mat preserves the previous output):

```json
"mat": {
  "enabled": true,
  "color_mode": "solid",
  "color": "#EAE4D8",
  "margin_percent": 10
}
```

The margin is the same pixel width on all four sides, calculated as a
percentage of the shorter logical display dimension (0–30, inclusive;
fractional values allowed). With the mat enabled, gallery artwork always
uses proportional contain fitting inside the inset, regardless of the
configured fit; all source edges remain visible. Extra space uses the
mat color. Set `color_mode` to `solid` (default) to use the configured
`color`, `adaptive` for a subdued average perimeter color, or
`adaptive_edges` for smooth extensions of the four independently sampled
artwork edges. The edge mode keeps the actual edge colors (no global
darkening), and uses a small reusable background texture. Colors are
computed when presenting artwork (layout changes only regenerate the
edge texture); neither mode enlarges the artwork or eliminates the
aspect-ratio space. The configured color is the fallback for unavailable
samples.
Unframed artwork and mirror video retain the configured fit;
black fallback remains black. Enabled mat requires
`--renderer sdl3`; SDL2 remains unchanged. Restart to apply settings.

Preview with synthetic fixtures without changing your existing config:

```bash
PYTHONPATH=src .venv/bin/python -m art_mirror --renderer sdl3 --windowed \
    --config examples/09-sdl3-gallery/config-mat.json
```

See the [native and visible renderer checks](examples/09-sdl3-gallery/README.md).
The Pi 3B+ physical display was visually accepted for solid, adaptive and adaptive-edge modes. Mat-specific physical mirror round-trip and matched resource measurements remain pending.

CLI options:

```text
--config PATH           JSON file (default: config.json)
--windowed              Development window instead of fullscreen
--rotation {0,90,270}   Clockwise fullscreen rotation (default: 0)
--renderer {sdl2,sdl3}  Graphics adapter (default: sdl2)
--motion                Experimental camera-driven mirror (requires sdl3)
--detector MODE         opencv-absdiff (default with --motion), opencv-mog2, opencv-knn
--foreground-percent N  Connected foreground area limit (default: 63)
--motion-diagnostics    Opt-in entry timing and per-mode resource summary
--camera INDEX          Camera index (default: 0)
--camera-profile PROFILE  auto (default) or lightweight for mirror capture
--duration SECONDS      Optional bounded motion session
--help                  CLI help
```

Press Esc or Ctrl+C to exit the gallery. No additional rotation is applied to an already portrait-oriented output. For SSH execution, file transfer and KMSDRM testing with desktop recovery, see the [execution guide](examples/03-gallery/README.md).

### Manual SDL3 mirror preview

Run from a normal graphical session with a compatible USB camera and the native SDL3 runtime installed:

```bash
PYTHONPATH=src python3 examples/11-sdl3-mirror/run_mirror.py \
  --profile lightweight --fit cover --duration 30
```

Use `--profile auto` for HD-first selection or `--profile lightweight` for a VGA-limited resource profile. Camera formats are selected from native advertised capabilities (currently MJPG or YUY2 at 10–15 FPS). The mirror does not save or transmit frames. The separate preview exits after the requested duration or on Escape/Ctrl+C; it does not switch back to the gallery. See the [manual mirror guide](examples/11-sdl3-mirror/README.md) for Raspberry Pi SSH and KMSDRM execution, desktop recovery and performance measurements.

### Integrated SDL3 mode switching (development)

```bash
PYTHONPATH=src python3 examples/12-interactive/run_interactive.py \
  --profile lightweight --interval 5 --presence-window 3 12 --duration 27
```

The simulated presence window permits an SSH-controlled transition test without a local keyboard. Omit it for M/G keyboard simulation. The single renderer restores the previous artwork and restarts the gallery timer after mirror mode; camera failure returns to gallery. See the [integrated diagnostic](examples/12-interactive/README.md). Native synthetic checks and physical Pi 3B+ KMSDRM simulated transitions, including camera removal, passed. The normal gallery CLI is unchanged.

### Camera-driven mirror (experimental)

With SDL3, SDL3_image, NumPy and OpenCV available, opt in to camera-driven detection:

```bash
PYTHONPATH=src .venv/bin/python -m art_mirror --renderer sdl3 --motion --windowed \
  --camera-profile lightweight --duration 90
```

Gallery mode uses a low-workload camera profile. Keep the view empty for approximately seven seconds at startup. Confirmed foreground evidence switches to live mirror video; four seconds without qualifying motion restore the previous artwork. Use `--camera-profile auto` (default) for the HD-first mirror policy. The camera stays active across normal gallery/mirror operation except during sequential profile changes. Foreground size is a heuristic, not a precise distance or person detector. The revised OpenCV pipeline has been tested on Pi 3B+; lateral detection and range calibration remain open. Missing camera/detector or a runtime capture failure leaves the gallery active until restart. No frames are stored or transmitted. See the [physical integration procedure](examples/14-motion-integration/README.md). Default gallery behavior is unchanged.

The default `opencv-absdiff` detector uses OpenCV for grayscale conversion, resizing, brightness-corrected differences, binary masks, connected regions and mirror motion. Entry evaluates foreground on every fresh gallery sample, including slow approaches. After mirror timeout, a stationary foreground cannot immediately reopen mirror: the detector rearms after clearing the zone or starts a new candidate after qualifying nearby movement. The experimental `opencv-mog2` and `opencv-knn` selectors use native adaptive foreground masks with the same OpenCV pipeline. The provisional default connected foreground threshold is 63% (58% hold), increased from 60% after excessive detection range was reported; lateral detection and range calibration remain open; use `--foreground-percent N` to recalibrate for another installation. Older custom detectors have been removed. No automatic detector fallback is used. The standalone gallery needs neither NumPy nor OpenCV. See [live validation](examples/15-opencv/README.md#instrumented-absdiff-validation).

### Dedicated console startup

The [systemd deployment guide](deploy/systemd/README.md) describes the non-root
SDL3/KMSDRM service, console boot, restart and rollback. Verify that no desktop
or second renderer is active before launching a manual diagnostic. Core service
scenarios are owner-confirmed on Pi 3B+; detailed journal, restart-limit and
rollback validation remain open.

## Architecture

Single-process application with separated responsibilities and a backend-independent rendering port.

```mermaid
flowchart LR
    Main["CLI / Config"] --> App["Gallery or Motion Application"]
    Main --> Catalog["Catalog"]
    Catalog --> Gallery["Gallery"]
    App --> Playback["GalleryPlayback"]
    Playback --> Gallery
    Playback --> Renderer["Renderer"]
    App --> Renderer
    App --> State["StateMachine (motion)"]
    App --> Detector["FramePresenceDetector (motion)"]
    App --> Capture["Capture (motion)"]
    Capture --> Camera["SDL3Capture / USB camera"]
    Renderer --> SDL["SDLRenderer or SDL3Renderer"]
    SDL --> Geometry["Geometry"]
    SDL --> Display["HDMI"]
```

The gallery does not depend on SDL, the graphics system or the clock. The selected adapter manages textures and minimizes work while waiting. The manual mirror uses a separate Capture and VideoRenderer port with an owned RGBA32 VideoFrame contract. Only one SDL major version is loaded per application process.

## Testing

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The unit tests use the Python standard library and do not require SDL or a display. OpenCV-dependent tests are skipped when OpenCV or NumPy is not installed. Additional native tests are documented in [examples](examples/README.md). The [integrated Linux benchmark](examples/04-gallery-benchmark/README.md) measures playback stability, process CPU and memory, and system memory/swap without modifying the production application.

## Documentation

- [Functional specification](docs/spec.md)
- [Architecture](docs/architecture.md)
- [Roadmap and tasks](docs/tasks.md)
- [Validation and benchmarks](docs/validation.md)
- [Dedicated systemd deployment](deploy/systemd/README.md)
- [Related projects and feature research](docs/related-projects.md)
- [ADR-0001: graphical output profiles](docs/adr/0001-rendering.md)
- [ADR-0002: graphics stack selection](docs/adr/0002-gallery-renderer.md)
- [ADR-0003: consistent SDL version for mirror mode](docs/adr/0003-mirror-sdl-version.md)
- [Examples and diagnostics](examples/README.md)

## Roadmap

1. Local gallery: implementation and basic operation verified.
2. Integrated validation: dedicated mode, HDMI orientation, memory, CPU and stability.
3. Manual mirror mode: SDL3 capture and horizontally flipped presentation tested on Pi 3B+; integrated removal and broader platform validation pending.
4. Experimental proximity interaction: real-motion integration tested; refine near/far discrimination and validate resource usage.
5. Standalone deployment: core startup and recovery scenarios passed; finish service acceptance and physical design.
6. Digital mat: all three modes implemented and visually accepted; complete matched resource and physical mirror round-trip checks.
7. Future feature evaluation: display brightness, mirror information, camera illumination, local web management, owner-operated server integration, gestures and Alexa. See the [proposed backlog](docs/spec.md#future-feature-backlog--proposals-for-evaluation). These remaining proposals are not release commitments.

## License

Distributed under the [MIT License](LICENSE).
