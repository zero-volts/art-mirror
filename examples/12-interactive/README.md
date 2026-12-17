# T11a — Integrated Gallery and Mirror with Simulated Presence

This bounded development session uses one SDL3 renderer and the production SDL3Capture adapter. It starts in gallery mode. Simulated presence opens the camera and confirms entry using usable live frames; simulated absence confirms return to the same artwork and restarts its entire gallery interval. The camera closes on return. Camera failure falls back to gallery-only operation for the rest of the session; restart to attempt capture again. This is not a real presence detector.

The regular gallery CLI and manual mirror example are unchanged. No frames are saved or transmitted. The gallery fit setting also applies to mirror video in this example. The lightweight profile is the diagnostic default, not a change to the HD-first capture policy.

## Local checks

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONPATH=src python3 examples/12-interactive/verify_interactive.py
```

The latter uses SDL3 dummy/software rendering, real JPEG/PNG fixtures, synthetic video, a simulated clock and a simulated disconnection. It verifies restoration, the restarted interval and native cleanup without opening a physical camera or display.

## Interactive development

From a local graphical session:

```sh
PYTHONPATH=src python3 examples/12-interactive/run_interactive.py \
  --profile lightweight --interval 5 --duration 60
```

Press M once for sustained simulated presence, G for sustained absence and Esc to quit. Each simulates a state, not a forced mode switch. Confirmation takes at least 1 second of usable video for entry and 4 seconds of absence for return. Camera startup may add latency. Ctrl+C also exits. The interval override does not change config.json.

## Raspberry Pi over SSH (no local keyboard required)

Use the desktop for the first transition test. Run from the repository root:

```sh
XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 \
  SDL_VIDEODRIVER=wayland SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  python3 examples/12-interactive/run_interactive.py \
    --profile lightweight --interval 5 --presence-window 3 12 --duration 27
```

A timed presence window starts and ends at elapsed session seconds. During timed runs the schedule is authoritative (M/G are ignored); Esc and Ctrl+C remain available. Repeat the flag for multiple windows. Use a longer duration if more time is needed for visual checks, up to 300 seconds. Add --fullscreen for a fullscreen transition check; Wayland fullscreen performance was previously limited on Pi. Dedicated KMSDRM testing should follow the [existing desktop recovery procedure](../11-sdl3-mirror/README.md#pi-direct-screen-benchmark), substituting this example and the appropriate rotation.

Expected observations:
- An artwork appears immediately; camera LED is initially off.
- At about 3 s the camera opens; mirror mode starts after at least 1 s of fresh usable video.
- At about 12 s simulated absence begins; at about 16 s return to the last artwork, not the next one; camera closes.
- The next artwork appears at least 5 s after restoration. Logs distinguish "Image restored" from "Image presented".
- The window is never recreated between modes. Visual timing depends on camera startup, rendering and the detector sampling cadence.

Repeat with the camera unplugged from the start: gallery should continue through the presence window, with a diagnostic at the first activation attempt. In a separate run, unplug during mirror mode: expect immediate fallback when removal is reported, or a three-second no-frame timeout if no removal event is delivered. The current artwork is restored and the gallery continues. Reconnection is deliberately not attempted automatically in this diagnostic.

If an artwork was removed or became invalid during mirror mode, normal gallery recovery selects another valid item or black. Verify this separately if desired.

## Physical follow-up: direct KMSDRM

The user reported successful integrated transitions under the Pi desktop, but noticeable mirror lag. Prior standalone preview measurements suggest fullscreen Wayland presentation may be the bottleneck; the current integrated lag has not been quantified. Use the same profile, schedule and interval for a direct-display comparison.

Save desktop work, maintain SSH access and schedule a reversible recovery timer using the procedure linked above. Verify that timer before stopping the display manager. With the known physical 1600×900 landscape output mounted vertically:

```sh
env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 60s \
  python3 examples/12-interactive/run_interactive.py \
    --profile lightweight --fullscreen --rotation 90 \
    --interval 5 --presence-window 3 12 --duration 27
```

Restore the display manager and confirm the desktop before cancelling the timer. Compare perceived lag, native output, return to the same artwork and camera activity; report console logs. Physical KMSDRM normal transitions were reported fluid, with native output matching, camera closure, same-artwork restoration and next artwork five seconds later. Physical camera removal also passed: the selected-camera-disconnected warning, capture shutdown and same-artwork restoration were logged in the same second, with the next artwork five seconds later and continued playback without retries. Startup without a camera, desktop restoration confirmation and combined resource measurements remain pending. Automatic reconnect remains deferred.
