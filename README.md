# Art Mirror

Art Mirror repurposes an old or unused HDMI monitor as a standalone digital picture frame for artwork and photographs. It is designed for Raspberry Pi and other resource-constrained devices.

The architecture also accounts for a future mirror mode with a camera and proximity detection. The current version implements the image gallery; mirror mode is not yet available.

## Features

- Local JPEG and PNG image gallery.
- Fullscreen portrait presentation with configurable cover, contain or adaptive fitting, without aspect-ratio distortion or animations.
- Automatic in-memory downscaling when images exceed the renderer's maximum texture dimensions.
- Automatic image changes at a configurable interval.
- Random or sequential playback, without repeating an image within the same cycle.
- SDL2 rendering with backend selection and acceleration diagnostics.
- Explicit 90° or 270° rotation for landscape outputs.
- Invalid image handling, a black screen when no images are available, and console logging.
- Modular Python implementation with 179 unit tests.

## Platforms

| Platform | Status |
|---|---|
| Raspberry Pi 3B+ · 64-bit Raspberry Pi OS | Gallery operation verified under the Wayland desktop. |
| macOS ARM64 | Graphics execution verified with Cocoa/Metal. |
| Raspberry Pi 3B+ · KMSDRM | Feasibility verified with the prototype; integrated physical rotation and dedicated mode still require validation. |
| Raspberry Pi Zero 2 W · 512 MB | Minimum design target; physical testing pending. |

## Installation

Requirements: Python 3, SDL2, SDL2_image and PySDL2. Tested with Python 3.9.6 on macOS and Python 3.13.5 on Raspberry Pi OS.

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

Configuration is loaded at startup. The `config.json` file defines the gallery settings, for example:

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

CLI options:

```text
--config PATH           JSON file (default: config.json)
--windowed              Development window instead of fullscreen
--rotation {0,90,270}   Clockwise fullscreen rotation (default: 0)
--help                  CLI help
```

Press Esc or Ctrl+C to exit the gallery. No additional rotation is applied to an already portrait-oriented output. For SSH execution, file transfer and KMSDRM testing with desktop recovery, see the [execution guide](examples/03-gallery/README.md).

## Architecture

Single-process application with separated responsibilities and a backend-independent rendering port.

```mermaid
flowchart LR
    Main["CLI / Config"] --> App["Application"]
    Main --> Catalog["Catalog"]
    Catalog --> Gallery["Gallery"]
    App --> Gallery
    App --> Renderer["Renderer"]
    Renderer --> SDL["SDLRenderer"]
    SDL --> Geometry["Geometry"]
    SDL --> Display["HDMI"]
```

The gallery does not depend on SDL, the graphics system or the clock. SDLRenderer manages textures and minimizes work while waiting.

## Testing

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The unit tests use the Python standard library and do not require SDL or a display. Additional native tests are documented in [examples](examples/README.md).

## Documentation

- [Functional specification](docs/spec.md)
- [Architecture](docs/architecture.md)
- [Roadmap and tasks](docs/tasks.md)
- [Validation and benchmarks](docs/validation.md)
- [ADR-0001: graphical output profiles](docs/adr/0001-rendering.md)
- [ADR-0002: graphics stack selection](docs/adr/0002-gallery-renderer.md)
- [Examples and diagnostics](examples/README.md)

## Roadmap

1. Local gallery: implementation and basic operation verified.
2. Integrated validation: dedicated mode, HDMI orientation, memory, CPU and stability.
3. Mirror mode: video capture and horizontally flipped presentation.
4. Proximity interaction and state machine.
5. Standalone deployment, recovery and physical design.

## License

Distributed under the [MIT License](LICENSE).
