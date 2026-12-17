# T04.4 — Integrated Gallery Benchmark

Measure the real gallery process on Linux without adding dependencies or instrumentation to the production application. The benchmark runs the existing entry point with a temporary copy of the validated configuration. It preserves the original JSON, image collection, fit and order; only the interval is overridden when explicitly requested. Select `--renderer sdl2` (default) or `--renderer sdl3` for an independent run; the latter requires native SDL3/SDL3_image and is under evaluation. See [SDL3 gallery evaluation](../09-sdl3-gallery/README.md).

## Prerequisites

- Python and the SDL dependencies described in the [installation guide](../../README.md#installation).
- A current copy of Art Mirror on Raspberry Pi OS, with at least two distinct, valid images for the accelerated test.
- An active, usable graphical backend. Stop other Art Mirror instances before starting.
- Run from the repository root on the Pi, not on macOS. The tool uses Linux `/proc` for resource samples.

The benchmark needs no additional packages or root permissions.

## Wayland: Accelerated Test

Over SSH as the graphical session's user:

```bash
cd ~/art-mirror
XDG_RUNTIME_DIR=/run/user/$(id -u) \
WAYLAND_DISPLAY=wayland-0 \
SDL_VIDEODRIVER=wayland \
python3 examples/04-gallery-benchmark/benchmark_gallery.py \
  --duration 150 --interval 2 --min-changes 50 \
  --report /tmp/art-mirror-wayland-fast.json
```

Watch the HDMI output: verify orientation, fitting, image order and absence of black flashes or unexpected freezes. Include oversized JPEG and PNG images in the collection for texture-limit testing if available. The run must reach the requested duration, record at least 50 actual changes (not counting the first presentation), have no consecutive repeats or error logs, and exit cleanly after SIGINT. Warnings for invalid images are counted separately.

## Wayland: Normal Interval

After a successful accelerated test, use the same collection and settings for at least 30 minutes. Omitting `--interval` preserves the configured interval.

```bash
XDG_RUNTIME_DIR=/run/user/$(id -u) \
WAYLAND_DISPLAY=wayland-0 \
SDL_VIDEODRIVER=wayland \
python3 examples/04-gallery-benchmark/benchmark_gallery.py \
  --duration 1800 --report /tmp/art-mirror-wayland-normal.json
```

Extend the duration as needed to observe representative images and complete cycles. This is a stability check, not a requirement to reach 50 changes at the normal interval.

## KMSDRM: Equivalent Comparison

First complete the [dedicated execution and desktop recovery procedure](../03-gallery/README.md#kmsdrm-without-a-desktop), including physical rotation and restoration verification. Save desktop work before stopping the display manager and keep SSH active. The recovery timer must allow the benchmark duration plus sufficient setup and cleanup time: the three-minute timer from the short smoke test is not suitable for a 30-minute session. Confirm an active recovery timer before stopping the display manager; restore it explicitly after the run, then cancel the timer only once the desktop has been verified.

With the desktop stopped, use the same image collection, interval, fit, order, sample period and effective portrait output. For a landscape DRM output mounted clockwise:

```bash
env -u DISPLAY -u WAYLAND_DISPLAY SDL_VIDEODRIVER=kmsdrm \
SDL_KMSDRM_DEVICE_INDEX=0 \
python3 examples/04-gallery-benchmark/benchmark_gallery.py \
  --rotation 90 --duration 150 --interval 2 --min-changes 50 \
  --report /tmp/art-mirror-kmsdrm-fast.json
```

Select rotation based on the actual display mounting (0, 90 or 270 degrees). A normal-interval comparison can use `--duration 1800` without the interval or minimum-change overrides and with a separate report path, after arranging an appropriately longer recovery timer.

## Report

The terminal displays gallery logs followed by the JSON summary. Optional `--report` writes the same summary without image paths; choose a new filename for each trial. Ctrl+C cancels the test and attempts to stop the gallery. On a normal timeout the benchmark requests SIGINT and expects the application's exit code 130. The benchmark itself exits with 0 when the run criteria are met, 1 when they fail, and 130 when interrupted.

| Field | Interpretation |
|---|---|
| `backend` | SDL video driver, renderer, output size, rotation, fit and texture limits; SDL2 reports its acceleration flag, SDL3 reports native library versions. |
| `renderer` | Requested gallery adapter (sdl2 or sdl3). |
| `presentations` / `image_changes` | Confirmed presentations from gallery logs; the initial image is not a change. |
| `consecutive_repeats` / `invalid_images` / `error_logs` | Repeated paths on consecutive presentations, skipped-image warnings and error records. |
| `sampled_cpu` | Time-weighted average process CPU usage (% of one logical core), overall and split into sampling windows with or without confirmed presentations. |
| `rss_first_presentation_sample_mib` / `rss_last_sample_mib` | Process resident memory in the first sampled presentation and last sample. |
| `rss_min_mib` / `rss_max_mib` | Sampled resident memory after the first confirmed presentation. |
| `sampled_peak_rss_mib` | Maximum observed process resident memory high-water mark. |
| `system_available_before_mib` / `min_system_available_mib` / `system_available_after_mib` | Linux estimate of available system memory before, during and after execution. |
| `system_swap_before_mib` / `max_system_swap_used_mib` / `system_swap_after_mib` | System swap usage before, during and after execution. |
| `run_criteria_met` | Execution checks only; not a performance or hardware certification. |

Default sample period: one second. CPU windows without a confirmed presentation are not exact idle measurements: loading may overlap windows. RSS and high-water marks are kernel estimates; discrete samples cannot capture every transient, and GPU or compositor memory is not necessarily attributed to the application. System memory and swap include other processes, including desktop services and the benchmark itself. Compare repeated runs when background load is similar; report observed differences rather than attributing every difference to the display backend. The benchmark counts consecutive repeated paths, not complete cycle order or visual correctness; those are covered by existing functional tests and observation.

Metric definitions: [proc_pid_stat(5)](https://man7.org/linux/man-pages/man5/proc_pid_stat.5.html), [proc_pid_status(5)](https://man7.org/linux/man-pages/man5/proc_pid_status.5.html), [proc_meminfo(5)](https://man7.org/linux/man-pages/man5/proc_meminfo.5.html).

## Tests

The benchmark's parsing, summary and process management tests can run on macOS or Linux without SDL:

```bash
python3 -m unittest discover -s examples/04-gallery-benchmark -v
```

Real resource measurements still require Linux/physical Raspberry Pi execution. See the [validation record](../../docs/validation.md).
