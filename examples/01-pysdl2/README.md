# T02 — PySDL2 Rendering Prototype

Isolated feasibility test of Python + SDL2 for the image gallery. Measures loading and presentation time, CPU consumption while waiting, and process memory. It does not depend on production modules.

## Execution

Install dependencies according to the [main README](../../README.md#installation). Run from the project root.

**macOS:**

```bash
.venv/bin/python examples/01-pysdl2/render_images.py --duration 20
```

**Raspberry Pi OS with Wayland, over SSH:**

```bash
XDG_RUNTIME_DIR=/run/user/$(id -u) \
WAYLAND_DISPLAY=wayland-0 \
SDL_VIDEODRIVER=wayland \
python3 examples/01-pysdl2/render_images.py --fullscreen --duration 20
```

The development window is 450×800 pixels. The included fixtures are a 1600×900 landscape JPEG and a 900×1600 portrait PNG. The default interval is five seconds; use `--interval` to change it. Image files may also be passed as positional arguments.

## Diagnostics

The output records:

- Python, PySDL2, SDL and SDL_image versions.
- Video backend, renderer and acceleration.
- Image and destination resolutions, load and presentation time in milliseconds.
- CPU usage while waiting, expressed as a percentage of one core.
- RSS on Linux and peak process memory on Linux/macOS.

Prototype measurements are documented in [validation](../../docs/validation.md).

## KMSDRM Without a Desktop

For direct HDMI testing, first follow the [controlled desktop recovery procedure](../03-gallery/README.md#kmsdrm-without-a-desktop). After confirming that the recovery timer is active, the desktop is stopped and SSH is active, execute the following instead of the gallery:

```bash
env -u DISPLAY -u WAYLAND_DISPLAY SDL_VIDEODRIVER=kmsdrm \
SDL_KMSDRM_DEVICE_INDEX=0 timeout --kill-after=5s 40s \
python3 examples/01-pysdl2/render_images.py --fullscreen --duration 20
```

Restore the desktop when finished, even if the test fails. The prototype does not implement explicit screen rotation.

## References

- [SDL2: SDL_GetRendererInfo](https://wiki.libsdl.org/SDL2/SDL_GetRendererInfo)
- [SDL2: SDL_HINT_KMSDRM_DEVICE_INDEX](https://wiki.libsdl.org/SDL2/SDL_HINT_KMSDRM_DEVICE_INDEX)
- [SDL2_image: IMG_Load](https://wiki.libsdl.org/SDL2_image/IMG_Load)
