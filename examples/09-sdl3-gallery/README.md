# T06.3 — SDL3 Gallery Renderer Evaluation

This example exercises the production-compatible SDL3 implementation of the existing Renderer port. SDL2 remains the default and the verified baseline until the comparison is reviewed. Selecting `--renderer sdl3` loads only the native SDL3/SDL3_image libraries through Python ctypes; it does not import PySDL2 or require a camera, OpenCV, development headers or a compiler. The minimum SDL API version is 3.2.

## Native smoke test (Mac and Pi)

Run from the repository root. This uses the dummy/software backend and generated PNGs; no physical display or camera is opened.

```bash
PYTHONPATH=src python3 examples/09-sdl3-gallery/verify_renderer.py
PYTHONPATH=src python3 -m unittest discover -s tests -q
```

On Mac, use the chosen Python executable (for example `python3.13` or `.venv/bin/python`). The test reads rendered samples before presentation: JPEG/PNG, cover/contain/auto, preservation of the current image after invalid input, black output, transparent PNG scaled to a deliberate 32×32 texture bound, Escape event, native 90°/270° quadrant orientation and cleanup. The forced bound is a test-only setting; no production hardware limit is hard-coded. This is not an acceleration or physical HDMI test.

## Mac visible gallery

From a normal desktop Terminal:

```bash
PYTHONPATH=src python3.13 -m art_mirror --renderer sdl3 --windowed \
  --config examples/03-gallery/config.json
```

Check that the two fixture images alternate every two seconds; close with Esc or Ctrl+C. If using a different Python executable, substitute it. Compare the output with `--renderer sdl2` in a separate process.

## Digital mat preview (T25)

```bash
PYTHONPATH=src .venv/bin/python -m art_mirror --renderer sdl3 --windowed \
  --config examples/09-sdl3-gallery/config-mat.json
```

The separate sample enables adaptive edge mat color with a dark solid fallback
and 5% short-side margin. Set `color_mode` to `solid` for the exact configured
`color`, `adaptive` for the subdued artwork-derived color, or `adaptive_edges`
for smooth extensions of the four edges. The native
smoke test also verifies adaptive color changes, transparent fallback
and black output at all three rotations, plus independent edge color
projection, mirror bypass and restoration. Change the sample locally to try
other colors and margins;
no need to edit the production config. Enabled mat always uses contain,
even if the configured fit is cover or auto. The native smoke test checks
all four marked source edges, mat edges, mirror bypass, restoration and
black fallback at rotations 0, 90 and 270 with all three configured fit modes. Test physical Pi presentation only
after the current stability workload; compare gallery resources with mat
enabled versus disabled using the same collection and run configuration.

## Pi Wayland fullscreen over SSH

Transfer the updated `src/`, `tests/` and `examples/` directories; do not overwrite the target's local photos or gallery configuration, or copy a Mac virtual environment. The existing SDL3 and SDL3_image runtime packages from T06.0 are sufficient. Run the native smoke test on the Pi first.

With the desktop running, use the existing user-owned collection:

```bash
cd ~/art-mirror
XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 \
  SDL_VIDEODRIVER=wayland PYTHONPATH=src \
  python3 -m art_mirror --renderer sdl3
```

Verify the reported logical portrait size, fitting, image order, oversized-image log (where applicable), and that the desktop returns when Ctrl+C is pressed. The Wayland fullscreen adapter now logs `Wayland fullscreen requested_window=... (desktop bounds)` before the renderer output; check that cold startup does not briefly show the small development-size image. The user’s Pi retest passed with both requested and actual output 900×1600, and no visible startup flash. Desktop bounds are logical coordinates, not necessarily renderer pixels. Confirm the mode visually; SDL's reported renderer name is not independent proof of acceleration. Use a separate temporary config to exercise contain and auto without changing the original gallery preferences.

After the visible run succeeds, use [the existing benchmark](../04-gallery-benchmark/README.md) with `--renderer sdl3`:

```bash
XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 \
  SDL_VIDEODRIVER=wayland \
  python3 examples/04-gallery-benchmark/benchmark_gallery.py \
    --renderer sdl3 --duration 150 --interval 2 --min-changes 50 \
    --report /tmp/art-mirror-sdl3-wayland-fast.json
```

Keep the collection, config/order/fit, logical output, driver/renderer, sample period and interval equivalent to the SDL2 baseline. Compare CPU, RSS, peak RSS, available system memory, swap, changes, repeats, error counts and clean shutdown. Repeat SDL2 with `--renderer sdl2` and a new report path if conditions differ. Do not claim a performance improvement without comparable evidence. The first Pi SDL3 accelerated Wayland run passed (68 changes, no repeats/invalid images/errors, SIGINT exit 130); mean process CPU was 8.080% of one core and sampled peak RSS 147.19 MiB versus 6.827% and 130.63 MiB for the SDL2 reference. Existing 18.63 MiB system swap remained unchanged. See the validation record for limitations and exact configuration.

## Pi KMSDRM fullscreen

Only after the Wayland check, save GUI work and follow the [existing desktop recovery procedure](../03-gallery/README.md#kmsdrm-without-a-desktop). Keep SSH active, verify a scheduled recovery timer (allow at least five minutes for a 150-second run), never launch Art Mirror as root. The SDL3 adapter explicitly preserves the original current display dimensions on KMSDRM and checks both renderer and SDL-reported display dimensions before and after drawing. It does not set permanent HDMI configuration. With the desktop stopped:

```bash
env -u DISPLAY -u WAYLAND_DISPLAY SDL_VIDEODRIVER=kmsdrm \
  SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  python3 examples/04-gallery-benchmark/benchmark_gallery.py \
    --renderer sdl3 --rotation 90 --duration 150 --interval 2 --min-changes 50 \
    --report /tmp/art-mirror-sdl3-kmsdrm-fast.json
```

Restore the display manager explicitly even on failure, confirm the actual desktop returns, and only then cancel the recovery timer. Except for the selected adapter, match the previous KMSDRM 150-second benchmark. If SDL reports a different original resolution, do not force 1600×900. A native mode match is a software check, not monitor certification. The first SDL3 accelerated KMSDRM benchmark passed with 68 changes, zero repeats/invalid images/errors, SIGINT exit 130, 10.340% one-core CPU, 146.48 MiB sampled peak RSS and zero system swap. Visual confirmation and desktop restoration for this run remain pending. The 30-minute normal-interval KMSDRM benchmark uses `--duration 1800 --interval 30` with a fresh recovery timer of at least 40 minutes; restore the desktop explicitly after the run. The user-reported 30-minute SDL3 KMSDRM result passed (60 presentations, 59 changes, zero repeats/invalid/errors, SIGINT exit 130, 3.899% one-core CPU, 146.24 MiB sampled peak RSS, 556.29 MiB minimum available RAM, zero system swap). The user confirmed that all images displayed correctly during the 30-minute run; desktop restoration remains to be confirmed. See [validation](../../docs/validation.md#sdl3-normal-interval-kmsdrm-gallery-benchmark-reported-2026-12-16) for the full comparison.

## Acceptance and references

- Existing application and configuration behavior and all gallery acceptance criteria must remain intact. Do not activate the camera.
- Native image presentation, invalid input, texture limit handling, rotation, fitting, quit and cleanup must work on both platform runtimes.
- Comparable 150-second accelerated runs must meet the existing benchmark criteria (at least 50 changes, no consecutive repeats or error logs, clean exit) while preserving output. The normal-interval SDL3 KMSDRM run passed; longer-term memory trend analysis, actual display quality and Zero 2 W testing remain separate target work.
- See [validation](../../docs/validation.md), [ADR-0003](../../docs/adr/0003-mirror-sdl-version.md) and [renderer properties](https://wiki.libsdl.org/SDL3/SDL_GetRendererProperties), [surface scaling](https://wiki.libsdl.org/SDL3/SDL_ScaleSurface), [source blending](https://wiki.libsdl.org/SDL3/SDL_SetSurfaceBlendMode), [event wait](https://wiki.libsdl.org/SDL3/SDL_WaitEventTimeout), [SDL3 KMSDRM fullscreen mode fix](https://github.com/libsdl-org/SDL/releases/tag/release-3.4.22). Related Pi driver context is linked in [the preceding KMSDRM experiment](../08-sdl3-mirror/README.md#kmsdrm-comparison-with-desktop-recovery).
