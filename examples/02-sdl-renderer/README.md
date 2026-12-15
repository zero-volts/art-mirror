# T03.6 — SDLRenderer Verification

Integration test of the production graphics adapter, independent of Application and the CLI. Uses the synthetic prototype fixtures and a temporary invalid file. It does not modify configuration or local images.

## Running on macOS

From the project root, with the [dependencies installed](../../README.md#installation):

```bash
PYTHONPATH=src .venv/bin/python examples/02-sdl-renderer/verify_renderer.py
```

The test verifies four stages:

1. Landscape JPEG, centrally cropped in a portrait window.
2. Invalid file: console diagnostic without replacing the previous image.
3. Portrait PNG without distortion or bars.
4. Black screen and automatic exit.

It ends after approximately nine seconds or on Esc/window closure.

## Running Without a Display

```bash
SDL_VIDEODRIVER=dummy PYTHONPATH=src .venv/bin/python examples/02-sdl-renderer/verify_renderer.py
```

The dummy backend allows initialization and native calls to be verified, but does not replace visual inspection.

## Raspberry Pi with Wayland

From the project root in an SSH session under the same user account as the desktop:

```bash
XDG_RUNTIME_DIR=/run/user/$(id -u) \
WAYLAND_DISPLAY=wayland-0 \
SDL_VIDEODRIVER=wayland \
PYTHONPATH=src \
python3 examples/02-sdl-renderer/verify_renderer.py --fullscreen
```

Expected output for all four stages:

```text
1/4 JPEG presented (center cover).
2/4 Expected invalid image: IMG_Load(.../invalid.jpg): Unsupported image format
    The previous JPEG should remain visible.
3/4 PNG presented.
4/4 Black presented.
Smoke test completed.
```

Fullscreen testing requires an already portrait-oriented output. For landscape output with explicit rotation, use the [gallery CLI](../03-gallery/README.md).

## Tests and Results

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

See [validation](../../docs/validation.md) for recorded runs on macOS and Raspberry Pi.
