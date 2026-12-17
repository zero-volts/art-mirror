# SDL3 Live Mirror Preview — T06 Experiment

An isolated, bounded camera-to-display experiment for selecting a practical video profile before migrating the production gallery. It uses Python ctypes, native SDL3 and SDL3_image (3.2 API family) and the existing gallery geometry helpers; no PySDL2, OpenCV, recording, network transfer or new dependencies. Do not run it alongside the gallery benchmark. The camera is opened only when explicit camera and format indices are supplied.

## Pipeline

1. Discover and request an exact advertised camera mode using the bindings from `07-sdl3-environment`.
2. Acquire a borrowed native surface. For MJPG, decode its compressed memory buffer using SDL3_image; for raw formats, use the surface directly. Convert to RGBA32 with SDL3 if needed. This is a common baseline format for the experiment, not a production frame-contract decision.
3. Upload to one reusable streaming texture with `SDL_UpdateTexture` and release temporary conversion/decoded surfaces and the acquired frame. No Python pixel copies or extra application frame queue.
4. Clear to black, calculate contain or cover geometry and reflect horizontally with `SDL_RenderTextureRotated`. Present, then wait for the next available camera frame. No forced refresh interval or frame duplication. The SDL camera and graphics backends may buffer internally.
5. Close the camera, texture, renderer and window on completion, error, Esc, window close or Ctrl+C. Any detected camera removal or a five-second acquisition stall fails the experiment; production fallback to art mode is outside scope.

Default: 450×800 window, contain fit (full camera image with black margins), rotation 0, ten-second preview. `--fullscreen`, `--fit cover`, `--rotation 90` or `270`, and `--duration` (up to 60 seconds) are available. Cover fills the display with centered cropping and can remove much of a landscape webcam image on portrait output. The experiment does not select a permanent fit or camera profile.

## Synthetic test (no camera)

From the project root, on Mac:

```bash
PYTHONPATH=src python3.13 examples/08-sdl3-mirror/preview_mirror.py --self-test
PYTHONPATH=src python3.13 -m unittest discover -s examples/08-sdl3-mirror -v
```

On Pi:

```bash
PYTHONPATH=src python3 examples/08-sdl3-mirror/preview_mirror.py --self-test
```

The hidden dummy/software test uploads synthetic YUY2 grayscale quadrants three times per rotation (0/90/270) and validates mirrored quadrant samples and black contain margins. It also decodes the existing synthetic JPEG in memory, uploads it three times and checks its rendered center and black margin. The JPEG check uses a simulated MJPG surface prefix; it does not establish the behavior of a particular webcam's compressed frames. Simulated API tests cover fit geometry, reuse, wrong dimensions, conversion and decode failures, frame release, camera removal and escape events. No live camera is initialized by these tests.

## macOS live test

Run from the Mac desktop terminal. Enumerate available camera modes first (does not open a camera):

```bash
SDL_CAMERA_DRIVER=coremedia PYTHONPATH=src \
python3.13 examples/07-sdl3-environment/probe_camera.py
```

Choose an index and mode that the connected camera advertises. Example only (replace `0` and `0` with the listing indices, preferably 640×480 or 1280×720 at 15 or 30 FPS):

```bash
SDL_CAMERA_DRIVER=coremedia SDL_VIDEODRIVER=cocoa PYTHONPATH=src \
python3.13 examples/08-sdl3-mirror/preview_mirror.py \
  --camera 0 --format 0 --duration 20
```

Approve the camera permission if prompted. If no camera is available, skip live Mac testing and use the Pi. Confirm horizontal mirroring, colors, proportions, smoothness and exit behavior. CoreMedia may advertise different formats than V4L2, so never reuse Pi indices on Mac.

## Raspberry Pi live test over SSH (Wayland)

Transfer `08-sdl3-mirror/` to the Pi's `art-mirror/examples/` directory, with the previously transferred `07-sdl3-environment/`, `01-pysdl2/fixtures/` and `src/` in their existing locations. The gallery must not be running. Leave the desktop active; no display-manager changes are needed. Re-run discovery if the camera changes or reconnects:

```bash
SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
python3 examples/07-sdl3-environment/probe_camera.py
```

Example from the measured C920 listing (index 0, mode 22: 1280×720 MJPG 15 FPS). Verify the indices against the current listing:

```bash
XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 \
SDL_VIDEODRIVER=wayland SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
timeout --signal=INT --kill-after=5s 40s \
python3 examples/08-sdl3-mirror/preview_mirror.py \
  --camera 0 --format 22 --fullscreen --duration 20
```

The screen should show a mirrored live camera image for approximately 20 seconds and return to the desktop. Move one hand and confirm that the image behaves like a mirror, not an unflipped camera. With contain, a landscape source will have black areas above and below on a portrait screen; try `--fit cover` separately to assess physical appearance. Stop early with Ctrl+C in SSH if necessary. Do not force a different HDMI orientation for this Wayland test.

Once the visible test passes, compare the same profiles as T06.2 under the same lighting, using contain, full screen, identical graphics backend and ten-second windows. These indices are specific to the observed C920 discovery:

```bash
report_dir=$(mktemp -d /tmp/art-mirror-preview.XXXXXX)
for format in 98 97 24 23 22 19; do
  echo "=== Preview format $format ==="
  XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 \
    SDL_VIDEODRIVER=wayland SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
    timeout --signal=INT --kill-after=5s 30s \
    python3 examples/08-sdl3-mirror/preview_mirror.py \
      --camera 0 --format "$format" --fullscreen --duration 10 \
      > "$report_dir/$format.log" 2>&1
  status=$?
  cat "$report_dir/$format.log"
  echo "Exit status: $status"
done
echo "Reports: $report_dir"
```


## Graphics-stage comparison (after the first fullscreen benchmark)

Keep the same camera mode (C920 index 0 / format 98, 640×480 YUY2 15 FPS), lighting, cover fit and ten-second duration; rediscover indices if the device changes. Compare Wayland/OpenGL with and without fullscreen, then request OpenGL ES 2 at fullscreen using SDL's renderer driver hint:

```bash
for test in windowed fullscreen gles2; do
  echo "=== Graphics test: $test ==="
  driver=opengl
  fullscreen=--fullscreen
  if [ "$test" = windowed ]; then fullscreen=; fi
  if [ "$test" = gles2 ]; then driver=opengles2; fi
  XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 \
    SDL_VIDEODRIVER=wayland SDL_RENDER_DRIVER="$driver" \
    SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
    timeout --signal=INT --kill-after=5s 30s \
    python3 examples/08-sdl3-mirror/preview_mirror.py \
      --camera 0 --format 98 --fit cover --duration 10 $fullscreen
  status=$?
  echo "Exit status: $status"
  sleep 2
done
```

Confirm the actual renderer and final output in the logs; renderer selection may fail if the requested API is unavailable. No desktop stop is needed. A smaller window is a diagnostic control, not a product requirement. If output scale or backend substantially changes time inside `SDL_RenderPresent`, investigate graphics configuration before optimizing capture. Test KMSDRM separately with the existing desktop recovery procedure. Record perceived lag for each successful profile in addition to the numeric metrics.


## KMSDRM comparison with desktop recovery

The tested Pi 3B+ reached 15.01 presentation FPS in a 450×800 Wayland/OpenGL window, but only 10.91 FPS fullscreen at 900×1600 (81.08 ms average `SDL_RenderPresent`). OpenGL ES 2 fullscreen did not improve the result. The next experiment removes the desktop compositor without changing the camera profile. No production or boot configuration changes are needed. The first SDL3 KMSDRM preview achieved 15.10 FPS (mean `SDL_RenderPresent` 2.15 ms) with excellent visual fluidity, but output unexpectedly changed from 1600×900 to 1280×960 and the user noticed slight distortion. The result was not resolution-equivalent to the Wayland run. SDL 3.4.22 documents a related KMSDRM fullscreen-mode fix. The example now uses the original detected display dimensions and requests an exact advertised fullscreen resolution before entering KMSDRM fullscreen, then logs the final SDL display mode and renderer size. No SDL upgrade or boot changes are requested. The physical Pi/C920 retest confirmed original-mode preservation in SDL: original/requested/final mode 1600×900 at 59.97 Hz, final renderer output 1600×900, `native_output_match=true`, 15.04 presentation FPS, mean `SDL_RenderPresent` 1.92 ms, maximum relative capture-delay change 5.0 ms, and peak RSS 98.61 MiB. The user subsequently confirmed the vertical distortion disappeared and the image looked correct; desktop restoration for this corrected run has not been explicitly reported.

**Save all desktop work first. This temporarily stops the graphical session. Keep SSH active, never stop SSH, and do not run the preview as root.** Follow the [existing recovery procedure](../03-gallery/README.md#kmsdrm-without-a-desktop). From the Pi repository root, list compiled SDL3 video drivers without initializing the camera or display:

```bash
PYTHONPATH=examples/07-sdl3-environment:src python3 - <<'PY'
import ctypes as C
from verify_sdl3 import load_library, bind, decode
sdl = load_library("SDL3")
bind(sdl, "SDL_GetNumVideoDrivers", C.c_int)
bind(sdl, "SDL_GetVideoDriver", C.c_char_p, C.c_int)
print([decode(sdl.SDL_GetVideoDriver(i)) for i in range(sdl.SDL_GetNumVideoDrivers())])
PY
ls -l /dev/dri/
id
systemctl is-active display-manager.service ssh.service
```

Continue only if KMSDRM is listed, the known device and permissions are available, and both services are active. Schedule and verify the desktop recovery timer before interrupting the desktop (use a fresh unit name if this one is already in use):

```bash
sudo systemd-run --unit=art-mirror-restore-mirror --on-active=3min \
  --timer-property=AccuracySec=1s /usr/bin/systemctl start display-manager.service
systemctl list-timers --all art-mirror-restore-mirror.timer
```

**Verify a scheduled next trigger before stopping the display manager.**

```bash
sudo systemctl stop display-manager.service
systemctl is-active display-manager.service ssh.service
```

The expected states are `inactive` for the display manager and `active` for SSH. Execute the same C920 mode 98, cover fit and 10-second duration as the graphics comparison. Rotation 90° matches the previously observed 1600×900 initial physical KMSDRM output and mounted portrait screen; if the physical output is already portrait use rotation 0. The updated preview requests the detected current resolution explicitly to avoid an unintended resolution change. No fixed HDMI mode is hard-coded. Request the same OpenGL renderer as the Wayland baseline; if it cannot initialize, restore the desktop and report the error before testing another renderer.

```bash
env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 30s \
  python3 examples/08-sdl3-mirror/preview_mirror.py \
    --camera 0 --format 98 --fit cover --fullscreen --rotation 90 --duration 10
```

Restore the desktop immediately afterward, including on failure:

```bash
sudo systemctl start display-manager.service
systemctl is-active display-manager.service
```

Confirm the physical desktop is restored before canceling the timer:

```bash
sudo systemctl stop art-mirror-restore-mirror.timer
```

The expected logs for the previously observed mode are `KMSDRM original_mode=1600x900`, `requested_mode=1600x900`, `final_output=1600x900` and `native_output_match=true`; the script reports failure if final display or renderer dimensions differ. If the detected original mode is different, report it rather than forcing a system-wide mode. Confirm absence of visual distortion separately; the match is a software-level check, not physical monitor certification. The timer mitigates loss of the SSH connection but cannot guarantee recovery from a system failure. Compare the actual logical output, FPS, split stage times, relative delay, CPU/RSS, and visual behavior against Wayland fullscreen. Rotation and backend changes mean this is not a perfectly isolated compositor-only comparison. No change in framebuffer configuration, firmware or service defaults is intended. The [SDL3 device selection hint](https://wiki.libsdl.org/SDL3/SDL_HINT_KMSDRM_DEVICE_INDEX), [driver enumeration](https://wiki.libsdl.org/SDL3/SDL_GetNumVideoDrivers) and Raspberry Pi forum [KMSDRM/OpenGL on Pi 3](https://forums.raspberrypi.com/viewtopic.php?t=350564) support the preflight and caution against assuming a renderer/backend combination works on all versions.

## Metrics and interpretation

- Report actual native negotiated mode, capture and video driver, renderer name, VSync interval (queried, not changed), initial/final output sizes and fit. Initial Wayland output may precede fullscreen configuration; verify final output and physical display. Cumulative progress is printed roughly every five seconds. Ctrl+C during the capture loop produces a partial summary and exits with status 130, rather than claiming a successful complete run. An interruption during setup may still exit without a summary.
- `acquired`/`presented` count frames that the application acquires and submits successfully. The two FPS rates use the first-to-last event interval; mean presented FPS includes startup wait. The counts do not measure frames dropped inside camera/SDL/graphics or actual monitor refreshes.
- `relative_capture_delay_ms` and `relative_capture_delay_max_ms` compare elapsed host acquisition time and elapsed camera timestamp time since the first valid frame. A positive increase suggests increasing age relative to the first acquisition, but this is not an absolute camera queue delay or optical latency; it can also reflect timestamp behavior. Zero or regressing camera timestamps make this metric unavailable.
- `first_presented_delay` starts after camera permission, mode negotiation and texture allocation. It is not physical scene-to-display latency.
- Mean conversion includes JPEG decode and RGBA normalization where needed; upload is the `SDL_UpdateTexture` call. `mean_draw_ms` covers the output query, geometry, clear and draw submission, and `mean_present_call_ms` measures the `SDL_RenderPresent` call; `mean_render_present_ms` is their sum. SDL can batch rendering until presentation, so these are API wall times, not separate CPU/GPU execution timings. These wall-time stages are not independent GPU timings and exclude some resource cleanup and event processing. CPU is process CPU time over the preview window, as a percentage of one core; peak RSS is whole-process peak memory.
- A successful run and visual confirmation establish functional preview at that profile. Compare matched YUY2/MJPG runs before selecting production defaults. A fully rendered 15 FPS is an initial candidate, not a release requirement. A 10-second run is not a stability benchmark. Later evaluate more efficient native YUV textures or lock-based upload if measurements warrant it; do not assume this baseline is optimal.
- Physical Pi/C920 cover preview and desktop restoration were confirmed, but the user initially observed about two seconds of delay and limited fluidity. Three subsequent fullscreen 15 FPS profiles delivered 8.62–10.94 presentation FPS, with draw/present wall time of 77.29–90.60 ms. The later graphics comparison reached 15.01 FPS in a 450×800 Wayland/OpenGL window (visually mirror-like), but fullscreen OpenGL and ES 2 achieved only 10.91 and 10.54 FPS. See [validation](../../docs/validation.md). Original-resolution preservation in SDL3 KMSDRM passed the physical Pi/C920 retest (1600×900, rotation 90°, 15.04 presentation FPS and 1.92 ms presentation call). Direct KMSDRM HD tests also preserved 1600×900: 1280×720 MJPG 15 FPS delivered 15.08 presentation FPS (63.21% one-core CPU, 113.41 MiB peak RSS); the 30 FPS mode delivered 22.13 presentation FPS (93.14% one-core CPU, 113.48 MiB peak RSS, +274.7 ms relative delay change). Conversion and upload together took 41.51 ms at 30 FPS, exceeding its 33.33 ms nominal frame budget. The 640×480 YUY2 15 FPS and 1280×720 MJPG 15 FPS profiles are candidates for review, not fixed camera defaults. The user subsequently confirmed that the vertical distortion disappeared and that the short VGA/HD comparison showed no substantial perceived image-quality difference; a longer, more detailed comparison may reveal differences. This supports the low-resource profile recommendation without proving equivalent quality. Desktop restoration for the corrected/HD runs, physical Mac camera preview, calibrated latency, inexpensive webcams, Zero 2 W, integrated gallery/video operation and long-term stability remain pending. No production capture adapter or frame contract is finalized by this example.

## References

- KMSDRM: [SDL 3.4.22 fullscreen mode fix](https://github.com/libsdl-org/SDL/releases/tag/release-3.4.22), [current mode](https://wiki.libsdl.org/SDL3/SDL_GetCurrentDisplayMode), [closest fullscreen mode](https://wiki.libsdl.org/SDL3/SDL_GetClosestFullscreenDisplayMode), [explicit fullscreen mode](https://wiki.libsdl.org/SDL3/SDL_SetWindowFullscreenMode), [window synchronization](https://wiki.libsdl.org/SDL3/SDL_SyncWindow).
- SDL3: [surface layout and MJPG length](https://wiki.libsdl.org/SDL3/SDL_Surface), [surface conversion](https://wiki.libsdl.org/SDL3/SDL_ConvertSurface), [memory stream](https://wiki.libsdl.org/SDL3/SDL_IOFromConstMem), [texture update](https://wiki.libsdl.org/SDL3/SDL_UpdateTexture), [presentation](https://wiki.libsdl.org/SDL3/SDL_RenderPresent), [batching](https://wiki.libsdl.org/SDL3/SDL_FlushRenderer), [renderer selection](https://wiki.libsdl.org/SDL3/SDL_HINT_RENDER_DRIVER), [rotation and reflection](https://wiki.libsdl.org/SDL3/SDL_RenderTextureRotated), [frame release and capture FIFO](https://wiki.libsdl.org/SDL3/SDL_ReleaseCameraFrame), [event polling](https://wiki.libsdl.org/SDL3/SDL_PollEvent), [VSync query](https://wiki.libsdl.org/SDL3/SDL_GetRenderVSync).
- SDL3_image: [in-memory image decoding and stream ownership](https://wiki.libsdl.org/SDL3_image/IMG_LoadTyped_IO).
- Raspberry Pi forum: [USB UVC camera formats](https://forums.raspberrypi.com/viewtopic.php?t=347113), [USB bandwidth and YUYV/MJPG tradeoffs](https://forums.raspberrypi.com/viewtopic.php?p=1988549).
