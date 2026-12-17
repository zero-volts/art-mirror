# T10.1 — Camera Motion Experiment

Experimental frame differencing using the existing SDL3Capture adapter, standard-library Python and an optional vectorized NumPy backend. The analysis samples 160×120 luminance images at a target 4 Hz, compares successive samples with an adjustable pixel threshold (initially 20/255), and reports percentage changed, bounding rectangle, mean absolute difference and mean signed brightness shift. An initial 5% changed-area threshold labels a motion candidate; it is not calibrated against a person or a 60 cm distance.

All samples are local and ephemeral; the first sample only establishes a baseline. No frames are stored or sent. The full image is analyzed in this first experiment; spatial filtering, exposure rejection and distance heuristics will be evaluated after measurement. No new dependency or physical sensor is required for the reference Python backend.

## Comparable workloads

Run each in a separate process, using identical gallery, sequential order, display backend, interval, duration and comparable scene/lighting. The gallery remains visible for all four; no video is rendered during the benchmark.

| Case | Camera | Analysis |
|---|---|---|
| gallery | Off | Off |
| capture | Lightweight, preferably VGA YUY2/15 | Off |
| motion | Same as capture | 160×120, target 4 Hz |
| low | Exactly advertised 320×240 at 5 FPS, YUY2 preferred | Same as motion |

The low case is an explicit experimental mode request, not a change to production profile defaults. It fails clearly if unadvertised or negotiated differently. All camera cases still normalize/copy every acquired frame through SDL3Capture; the low case reduces native capture workload as well. Compare capture versus motion to estimate incremental analysis overhead; gallery versus capture includes capture, conversion/copy and polling overhead. Low versus motion includes a different capture mode and may also change sensitivity.

Use the existing [KMSDRM desktop recovery procedure](../11-sdl3-mirror/README.md#pi-direct-screen-benchmark), with a recovery timer of at least seven minutes for four sequential 60-second runs. Check the scheduled trigger before stopping the desktop. From the repository root on Pi:

```sh
for case in gallery capture motion low; do
  env -u DISPLAY -u WAYLAND_DISPLAY \
    SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
    SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
    timeout --signal=INT --kill-after=5s 90s \
    python3 examples/13-motion/measure_motion.py \
      --case "$case" --fullscreen --rotation 90 --duration 60 --interval 10
done
```

Restore the desktop afterward. Report all summaries and any unsupported mode error. CPU refers to process CPU normalized to one core; peak RSS is process lifetime peak; temperature is the Linux thermal-zone reading if available. CPU measurement starts after device initialization, including gallery loading/change and logging costs. Processing wall-time statistics exclude verbose printing. No optical latency, accurate distance or combined production-mode performance is established by these tests.

## Initial physical results

All four workloads completed on the Pi 3B+/C920 in KMSDRM; both capture modes negotiated as requested. Gallery/capture/motion/low consumed 2.50/19.40/43.98/32.24% of one core respectively. VGA and low-motion analysis averaged 74.84/71.06 ms per analyzed frame, with approximately 4 observations/s. No live video was rendered. The lower native mode reduces overhead, but analysis remains expensive; optimize and calibrate before integrating. See [validation record](../../docs/validation.md#physical-pi-kmsdrm-motion-workload-comparison-user-report-2026-12-17) for full results and caveats.

## Optimization comparison

The default reference is unchanged (`--backend python --analysis-size 160x120`). Select `--analysis-size 80x60` to reduce analysis pixels by 75%, or `--backend numpy` for optional vectorized sampling and differences. NumPy is lazily imported only when explicitly selected; the diagnostic fails clearly if unavailable. It is not a required application dependency. No camera profile, threshold or default gallery behavior changes. Both backends use the same nearest-neighbor coordinates, integer luminance weights, signed/absolute differences and inclusive bounds at a given analysis resolution.

Check NumPy in the active interpreter and run a camera-independent deterministic comparison, on Mac or Pi:

```sh
python3 -c "import numpy; print(numpy.__version__)"
PYTHONPATH=src python3 examples/13-motion/benchmark_motion.py --backend both --iterations 100
```

For the Mac project virtual environment substitute .venv/bin/python. The synthetic test uses two identical inputs for all variants (padded 320×240 RGBA frames with a deterministic changed region); luminance bytes and motion metrics must match the reference at each resolution. It excludes capture, display and gallery. Local Python 3.9.6/NumPy 2.0.2 results on Mac ARM64 averaged 7.476/1.884 ms for Python 160×120/80×60 and 0.266/0.082 ms for NumPy; see validation. These are not target-device performance predictions.

Next compare the four variants with native low mode (320×240 YUY2/5) and the same gallery/interval as the previous test; keep lighting and motion comparable. From the repo root on Pi, after verifying the desktop recovery timer and stopping the display manager as described above:

```sh
for backend in python numpy; do
  for size in 160x120 80x60; do
    env -u DISPLAY -u WAYLAND_DISPLAY \
      SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
      SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
      timeout --signal=INT --kill-after=5s 90s \
      python3 examples/13-motion/measure_motion.py \
        --case low --backend "$backend" --analysis-size "$size" \
        --fullscreen --rotation 90 --duration 60 --interval 10
  done
done
```

Restore the desktop and report the summaries. The output now separates sampling and comparison wall time, records selected backend/version and maximum gap between analysis observations (host read time, not optical timing). Resolution changes may affect detection accuracy even when backend parity is exact. Physical Pi low-mode workloads completed with NumPy 2.2.4: Python 160×120/80×60 used 32.88/16.01% CPU of one core; NumPy used 9.46/8.09%, respectively. Both NumPy modes satisfy the provisional CPU target on Pi 3B+; recommend 160×120 for initial calibration, with 80×60 as a comparison candidate. Max observation gaps were approximately 1 s even with NumPy; investigate before state-machine integration. See [full validation](../../docs/validation.md#physical-pi-kmsdrm-optimized-motion-workloads-user-report-2026-12-17). Pi synthetic benchmark output, combined mirror pacing, near/far calibration and Zero 2 W performance remain pending.

## T10.2 — Labeled calibration with gallery visible

Use the optimized NumPy 160×120 backend, native 320×240 YUY2/5 and target 4 Hz. Keep the camera fixed in its intended position, mark roughly 30/60/120 cm from the screen, and use comparable gentle movement at both 120 and 60 cm. No mirror video or automatic mode transitions are enabled. Keep lighting constant except for the lighting stage. The operator must be able to read the SSH terminal while following instructions.

After ensuring NumPy is available and scheduling/confirming a desktop recovery timer (at least four minutes), stop the desktop as described above. Run:

```sh
env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 180s \
  python3 examples/13-motion/measure_motion.py \
    --case low --backend numpy --analysis-size 160x120 --calibrate \
    --fullscreen --rotation 90 --interval 10
```

The nine 15-second stages last 135 seconds total. Each starts with an instruction and five seconds to prepare, followed by a MEASURE NOW message and ten seconds for the instructed activity. Do not move to the next position until prompted; during the lighting stage, toggle illumination while keeping people out of the camera view (use a switch outside the view if possible). If a stage cannot be performed or the timing is missed, label it as such in the report.

| Stage | Operator action |
|---|---|
| empty | Empty view, stable lighting. |
| far_motion | Gentle repeated side-to-side motion at 120 cm. |
| near_motion | Repeat equivalent motion at 60 cm. |
| near_still | Stand as still as possible at 60 cm. |
| near_small_motion | Small head or hand movements at 60 cm. |
| close_motion | Gentle motion at 30 cm. |
| background_motion | Move at the edge of the view or in the background. |
| lighting | Change lighting without people in view. |
| empty_again | Empty view, stable lighting. |

Restore the desktop afterward. Report the complete JSON summary and any deviations. The stage report excludes preparation and cross-stage comparisons, and reseeds the baseline after host observation gaps exceeding 500 ms. It includes min/median/p90/max of changed-pixel percent, bounding rectangle area and center (normalized image percentages; centers omitted if no bounds), signed brightness shift, brightness coherence (absolute signed shift divided by mean absolute difference), and analysis time. Coherence near one may indicate global directional brightness changes but is not proof of lighting. Threshold sweep counts at 2/5/10/15/20% reuse the same differences without changing the 20/255 pixel threshold. The longest positive/negative run uses actual observation timestamps, opposite samples and stale-gap breaks; compare with the proposed one-second/four-second policy, not actual mode transitions. All-run CPU/capture/analysis metrics include preparation and gallery presentation, whereas per-stage summaries exclude preparation.

New gap counters and gallery work timings identify how many gaps over 500 ms coincide with a gallery presentation attempt between observations; coincidence does not prove causation. No camera frames are saved. These are operator-labeled scenarios, not frame-level ground truth. A single threshold may not distinguish distance, and results may change with lighting, camera field of view, clothing and speed. Repeat at 80×60 (same command with that analysis size) after the initial run if needed; compare similar movements, not identical frames. Do not select production thresholds or integrate the detector until results are reviewed.

## T10.2b — Mode-dependent spatial candidates

Experimental NumPy profiles sample different areas of the same camera-frame pair. The entry profile directly samples a centered 60×40 region of an 80×60 grid (2,400 pixels, central 75% of width and two-thirds of height); the maintenance profile samples the full 160×120 grid (19,200 pixels). No full-grid intermediate is allocated for entry. Source-frame conversion and ownership remain unchanged.

| Candidate | ROI sample | Tiles | Active tile threshold | Minimum changed ROI | Minimum connected active tiles |
|---|---|---|---|---|---|
| Entry | 60×40 | 6×4 of 10×10 | 20% | 20% | 4 |
| Maintenance | 160×120 | 8×6 of 20×20 | 20% | 5% | 1 |

Four-connected tile groups exclude diagonally touching-only tiles. Each candidate reports raw and median-offset-compensated differences (pixel threshold 20/255); the compensation subtracts the median signed luminance difference within its ROI before taking absolute differences. A uniform additive light change may be suppressed, but clipping, localized shadows, exposure changes and large foreground movement can invalidate the model. Raw and compensated outputs are retained for comparison. These fixed experimental thresholds are neither calibrated centimeters nor production defaults. Entry is intentionally narrower; an off-center approach can be missed.

First run the paired comparison using the normal 600-second artwork interval (no forced gallery changes in this short test). The existing nine calibration stages remain and a tenth lateral near-approach stage precedes the final empty scene. Duration 150 seconds: 5 seconds preparation then 10 seconds measurement per prompt.

```sh
env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 180s \
  python3 examples/13-motion/measure_motion.py \
    --case low --backend numpy --spatial compare --calibrate \
    --fullscreen --rotation 90 --interval 600
```

Use the KMSDRM desktop recovery procedure described above (at least seven minutes if running this and both isolated workloads in one session). For the lateral near stage, approach repeatedly from the left/right at approximately 60 cm, including the edge of the field of view. Report deviations and the full summary. Reference and both spatial profiles are compared on identical source frame pairs; per-stage counts exclude preparation/cross-stage/stale intervals. The `calibration` field reports reference metrics and `spatial_profiles` reports each candidate's raw and compensated changed percentages, active/connected tile statistics, positive counts, and longest fresh positive/negative runs. The paired total CPU includes all three candidates and is not representative of a deployed detector.

Then measure profiles in isolation for 60 seconds each, keeping the gallery visible and scene similar:

```sh
for profile in entry maintenance; do
  env -u DISPLAY -u WAYLAND_DISPLAY \
    SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
    SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
    timeout --signal=INT --kill-after=5s 90s \
    python3 examples/13-motion/measure_motion.py \
      --case low --backend numpy --spatial "$profile" \
      --fullscreen --rotation 90 --duration 60 --interval 600
done
```

For long reports, capture the full output while viewing prompts: append `2>&1 | tee ~/art-mirror-spatial-compare.log` to the paired command (use Bash `set -o pipefail` to preserve failure exit status). Save the file outside the repository. Terminal scrollback truncation cannot be recovered from the diagnostic unless it was captured. Transfer the log via SCP or attach it instead of copying terminal output.

Restore the desktop afterward. Both isolated runs compute raw and compensated statistics for the selected profile; reference and the other profile are not evaluated. The aggregate positive count uses the compensated candidate and `analysis_size` is null (ROI geometry is reported under `spatial_profiles`). Measurements include capture/conversion, display and both raw/compensated calculations, not production mirror streaming. Report CPU, RSS, cadence and timing. Compare the paired stage outcomes before deciding on either policy; do not interpret separate live-scene results as exact parity or an estimate of absolute distance. No new dependency, state transitions, profile switching, recording or frame saving.

## T10.2c — Entry threshold and confirmation sweep

Run one 180-second gallery calibration (12 stages, 5 seconds preparation and 10 seconds measurement each). Use only Entry's existing 2,400-sample ROI and compensated numeric observations; no maintenance/reference processing or additional capture. The original ten spatial stages remain, with two frontal approach trials inserted before the final empty stage. For each approach start at about 120 cm during preparation, then approach about 60 cm only at MEASURE NOW. Keep the camera fixed and note deviations.

After scheduling and confirming a desktop recovery timer of at least five minutes, stop the display manager as documented above. Use Bash with pipefail and save the full log outside the repository:

```sh
set -o pipefail
env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 220s \
  python3 examples/13-motion/measure_motion.py \
    --case low --backend numpy --spatial entry-sweep --calibrate \
    --fullscreen --rotation 90 --interval 600 \
  2>&1 | tee ~/art-mirror-entry-sweep.log
```

Restore the desktop. The `entry_sweep` summary evaluates 15/18/20% changed ROI and 500/1000 ms confirmation for every stage on the same scored data. Per-pixel and per-tile thresholds remain 20/255 and 20%, with at least four connected active tiles. Each candidate starts in gallery for each scenario and replays the real existing state machine on the numeric compensated observations, stopping at its first hypothetical entry; opposite observations and gaps over 500 ms break pending confirmation. Preparation, cross-stage and stale comparisons are excluded. No actual transitions or camera profile switching. A null confirmation means no observed confirmation, not a measured failure rate; stages with no scored comparisons are inconclusive. `from_first_observation_seconds` is relative to the first scored observation, not a physical arrival timestamp; `positive_run_seconds` is the observed confirmation streak. The reference Entry 20% still drives the top-level workload positive count, not the six alternatives. Compare repeat approach, near and lateral stages against empty, far, background and lighting stages; near-small-motion is mainly a maintenance use case. Select parameters only after reviewing evidence. Full paired timing and real mirror latency remain separate tests.

## Visual calibration (separate run)

With the desktop running, use the following Pi SSH command. Preview rendering and verbose logging add overhead, so this is not comparable to the four workloads above.

```sh
XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 \
  SDL_VIDEODRIVER=wayland SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  python3 examples/13-motion/measure_motion.py \
    --case motion --preview --verbose --duration 60
```

On a local Mac desktop, omit Linux-specific environment variables. Test the following scenes with stable camera placement and a marked approximate distance:
- No movement for 10 seconds.
- Movements around 120 cm, then around 60 cm, then closer.
- Stand still near the camera, then move slowly.
- Move outside the intended activation region and vary lighting separately.

Record changed percentage, bounding rectangle and brightness shift. Large uniform changes may be exposure/lighting, not a nearby person. The 5% provisional threshold and motion area are not reliable distance measurements. Do not tune thresholds from one scene alone.

## Optional hardware candidate: HW-201

The photographed module is marked HW-201 and LM393. Published module descriptions indicate reflected-IR binary obstacle detection, adjustable nominal 2–30 cm and 3.3–5 V supply; actual detection depends on the target and module. This is below the roughly 60 cm target, so it remains an optional short-range trigger experiment, not part of T10.1. Verify actual output voltage at 3.3 V supply before any GPIO connection, with wiring performed unpowered; Raspberry Pi GPIO is not 5 V tolerant.

References: [Chile supplier module specifications](https://rambal.com/ir-distancia-tacto/2157-hw-201-sensor-proximidad-infrarrojo.html), [alternate module specifications](https://www.pcfelectronics.nl/en/infrarood-sensor-module.html), [official Raspberry Pi GPIO documentation](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html), [Raspberry Pi forum discussion of IR obstacle detection](https://forums.raspberrypi.com/viewtopic.php?p=1676554).
