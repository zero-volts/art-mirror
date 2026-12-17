# T06.6 — Manual SDL3 Mirror

This example composes the production capture and renderer adapters with a manual mirror session. It does not change the gallery entry point or default renderer and has no proximity detection, gallery transitions, storage or transmission. The camera is active only for the session.

## Synthetic checks

```bash
PYTHONPATH=src python3 examples/11-sdl3-mirror/verify_mirror.py
PYTHONPATH=src python3 -m unittest discover -s tests -q
```

The native dummy/software check uses padded RGBA32 quadrants at rotations 0, 90, 270 and both cover/contain. It verifies reflection, pixel updates, texture reuse, contain margins, camera-event routing and Escape, without a camera or physical display. On Mac use the selected Python executable, such as `python3.13` or `.venv/bin/python`.

## Physical preview

Use a normal Mac desktop Terminal (without the V4L2 environment setting), or Raspberry Pi with its desktop running, for an initial windowed preview:

```bash
# Pi over SSH; camera index is session-local.
XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 \
  SDL_VIDEODRIVER=wayland SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  python3 examples/11-sdl3-mirror/run_mirror.py \
    --camera 0 --profile lightweight --fit cover --duration 20
```

Check that the image behaves as a mirror (e.g. raise the right hand), has no vertical distortion, updates smoothly and exits on Escape, Ctrl+C or duration. If the Mac camera advertises only unsupported formats, list its capabilities with the previous diagnostic and report them; do not bypass the policy. Earlier fullscreen Wayland preview showed excessive presentation delay on Pi, so use KMSDRM for the intended dedicated-screen performance test.

## Pi direct-screen benchmark

Save desktop work and keep SSH active. Temporarily stopping the display manager ends the graphical session. Follow the [verified recovery procedure](../03-gallery/README.md#kmsdrm-without-a-desktop); do not run the mirror as root. Verify the restoration timer is scheduled before stopping the display manager:

```bash
sudo systemd-run --unit=art-mirror-restore-integrated --on-active=5min \
  --timer-property=AccuracySec=1s /usr/bin/systemctl start display-manager.service
systemctl list-timers --all art-mirror-restore-integrated.timer
```

Only if a next trigger is scheduled:

```bash
sudo systemctl stop display-manager.service
systemctl is-active display-manager.service ssh.service
```

Expected states: inactive display manager, active SSH. From the repository root, test lightweight first, then auto if the first test succeeds. The known physical landscape mode is 1600×900 with rotation 90; if the output is already portrait use rotation 0. Do not force HDMI modes.

```bash
env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 60s \
  python3 examples/11-sdl3-mirror/run_mirror.py \
    --camera 0 --profile lightweight --fullscreen --rotation 90 --fit cover --duration 30
```

Repeat with `--profile auto` if the first run looks correct. Use the same duration, lighting, fit and graphics backend. Restore the desktop even if the test fails, and cancel the timer only after confirming the desktop is visible:

```bash
sudo systemctl start display-manager.service
systemctl is-active display-manager.service
# After visual confirmation:
sudo systemctl stop art-mirror-restore-integrated.timer
```

The timer mitigates loss of SSH control, not all failures. Do not leave a stopped display manager unattended.

## Measurement and acceptance

The summary reports frames submitted, mean FPS, capture and render stage wall times (read incl. event handling/normalization/copy; render incl. upload/draw/present), first presented delay after initialization, host acquisition-to-present-call-return mean delay, relative camera timestamp drift (when valid), process CPU relative to one core and peak RSS. These are not optical latency nor independent monitor refresh measurements. The relative delay compares elapsed camera and host acquisition times, not clock epochs; it is null with unavailable or regressing timestamps. There is no Python frame backlog, but SDK/driver queues may still accumulate delay. Observe perceived lag separately.

The first integrated Pi/C920 lightweight KMSDRM benchmark completed: 447 frames in 30 s, 14.90 mean FPS, 30.445% one-core CPU, 99.86 MiB peak RSS, 5.35 ms mean render and 5.354 ms maximum relative delay change. Native output matched 1600×900 with rotation 90; both adapters reported shutdown. The matched auto HD run also completed (447 frames, 14.87 FPS, 90.506% one-core CPU, 116.70 MiB peak RSS, 9.758 ms mean render, 17.404 ms maximum relative delay change, matching output and reported shutdown). User reported good fluidity in both profiles, little visible quality difference and grainy images in both. Lighting and portrait cover cropping may affect perceived detail; cause not established. A matched lighting/contain retest can isolate those factors. Separate reflection/proportions, desktop restoration and integrated removal remain pending. See [validation](../../docs/validation.md#integrated-lightweight-kmsdrm-mirror-reported-2026-12-17).

Initial target: approximately 15 presented FPS on the Pi/C920 for the lightweight profile, no stretching, correct logical reflection, no accumulating relative delay or obvious visual lag, and normal shutdown/restored desktop. Test HD under identical conditions and record results rather than assuming the same performance. After successful normal runs, test camera removal in a separate session (nonzero exit, cleanup and desktop recovery). Gallery fallback and automatic reconnect are future work. Compare with previous experimental KMSDRM preview, noting its direct native upload path did not copy into owned Python frames. Use [validation](../../docs/validation.md) to record measured behavior.
