# T11 — Camera-driven gallery and mirror validation

This procedure exercises the current OpenCV detector with the actual CLI. See [OpenCV validation](../15-opencv/README.md#instrumented-absdiff-validation) for detailed timing diagnostics.
It does not use keyboard or synthetic presence. No camera images are saved.
The normal gallery remains the default when `--motion` is omitted.

## Raspberry Pi 3B+ — dedicated output via SSH

From the project root, confirm SDL3, SDL3_image, NumPy and OpenCV are already available.
Save desktop work and keep SSH connected. Follow the [existing recovery procedure](../11-sdl3-mirror/README.md#pi-direct-screen-benchmark). Schedule the recovery timer before stopping the desktop:

```bash
sudo systemd-run --unit=art-mirror-restore-motion --on-active=5min \
  --timer-property=AccuracySec=1s /usr/bin/systemctl start display-manager.service
systemctl list-timers --all art-mirror-restore-motion.timer
```

Only if a next trigger is scheduled:

```bash
sudo systemctl stop display-manager.service
systemctl is-active display-manager.service ssh.service
```

Expected states: inactive display manager, active SSH. Run from the repository root.
The known landscape mode is 1600x900, rotated 90 degrees logical portrait. If the
output is already portrait, use rotation 0.

```bash
set -o pipefail
env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 110s \
  .venv/bin/python -m art_mirror --renderer sdl3 --motion --detector opencv-absdiff \
    --foreground-percent 65 --motion-diagnostics \
    --camera 0 --camera-profile lightweight --rotation 90 --duration 90 \
  2>&1 | tee ~/art-mirror-t11-lightweight.log
```

Use the normal config interval (currently 30 seconds on the development device). The
procedure does not edit config.json. For the first test, leave the scene clear for
10 seconds. Then perform these actions in order, allowing time to see each change:

1. Approach the screen from the front to approximately 60 cm. Move normally.
   Expect a switch to mirror once entry is confirmed and the new stream is usable.
2. Move occasionally (less than four seconds apart). Verify mirror stays active.
3. Remain still for at least six seconds. Expect return to the same artwork after
   four seconds of qualifying inactivity, plus analysis/presentation latency.
4. Approach again. Verify the camera can change profiles a second time.
5. Leave the area and observe the gallery; check the next artwork occurs a full
   configured interval after restoration, not while the mirror was active.
6. Observe far motion (approximately 120 cm) and room lighting changes separately;
   report false activations rather than assuming precise distance discrimination.

Logs should show gallery low-rate mode (C920 expected 320×240 YUY2/5),
mirror mode (640×480 YUY2/15 for the lightweight profile), one close before each
new open, first frame and first presentation latency, mode changes and mirror FPS.
Measure perceived fluidity separately; 500 ms is confirmation time, not end-to-end
response. The first mirror frame can arrive later because the camera reopens.

Restore the desktop even on failure:

```bash
sudo systemctl start display-manager.service
systemctl is-active display-manager.service
# After confirming desktop visible:
sudo systemctl stop art-mirror-restore-motion.timer
```

Repeat with a fresh verified timer for `--camera-profile auto` and a separate log
if lightweight succeeds. HD performance with live analysis is not yet verified.

## Foreground calibration

The fixed-reference absdiff detector requires an empty view until
`Background reference ready` (about seven seconds). The selected initial
threshold is 65% based on the Pi 3B+ / C920 installation. Compare measured
120, 100, 80, 60 and 40 cm scenarios with `--foreground-percent N` if
recalibrating. Keep camera position and lighting fixed; use a fresh
recovery timer for every run. The gate measures connected image area,
not distance. After a stationary timeout, verify that no immediate
reactivation occurs and that new movement or retreat/reapproach works.

## Failure scenarios (separate runs)

- Unplug the camera while mirror is visible: expect gallery restoration immediately
  when removal is reported, otherwise after the three-second no-frame watchdog.
  No auto-reopen; restart the application after reconnecting.
- Start with the camera disconnected: expect gallery-only operation and one
  diagnostic. Depending on device enumeration, specify an unavailable index
  (e.g. 999) to test deterministic startup failure.
- Test a cheaper webcam when available: record advertised and effective profiles.
  Low capture falls back to eligible native modes up to VGA/15 FPS. Unsupported
  formats/rates, opening failures and missing OpenCV or NumPy safely disable motion.
- Check desktop recovery and the camera LED after shutdown.

All tests concern physical responsiveness and behavior; exact 60 cm range,
Zero 2 W performance and automatic reconnect are not validated.
