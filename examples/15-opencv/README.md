# T11.1b — OpenCV environment and operator smoke test

This first step measures import and synthetic operator cost separately from
capture, rendering and detection policy. OpenCV is the sole image-analysis
implementation for opt-in camera-driven mode, and does not control camera or display. No images are saved.

## macOS (development)

Reuse the project virtual environment and NumPy. The 4.10.0.84 headless wheel
matches the major/minor version offered by Debian Trixie, not necessarily the
same native build. Use binary wheels only (no source compilation):
```bash
.venv/bin/python -m pip install --only-binary=:all: --no-deps opencv-python-headless==4.10.0.84
.venv/bin/python -m pip check
```

## Raspberry Pi OS Trixie (target)

Check availability and dependency footprint before installing:
```bash
apt-cache policy python3-opencv
apt-get -s install --no-install-recommends python3-opencv
```
The reported Pi 3B+ simulation proposed 71 new packages, zero upgrades and
zero removals, including GDAL, VTK, MPI, Qt5 OpenGL and database libraries.
Prefer the optional headless wheel instead of installing this package closure.
The ARM64 wheel is 29.3 MB compressed; installed size and runtime RSS are
different measurements. Runtime compatibility with system Python 3.13 and
NumPy 2.2.4 must be checked on the Pi.

From the project root, create a new platform-local environment (if absent):
```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -c 'import numpy; print(numpy.__version__)'
TMPDIR=/var/tmp .venv/bin/python -m pip install --only-binary=:all: --no-deps opencv-python-headless==4.10.0.84
.venv/bin/python -m pip check
.venv/bin/python -c 'import cv2, numpy; print(cv2.__version__, numpy.__version__)'
du -sh .venv
```

If venv creation reports missing ensurepip, install the distribution's
`python3-venv` package first. Use the existing system NumPy and native SDL
libraries; no global pip installation, source compilation, or Mac venv
copy. Use a disk-backed temporary directory if /tmp is RAM-backed, as can
occur on Trixie. If the compatible wheel is unavailable or import fails,
stop and report the error rather than enabling source builds or replacing
NumPy automatically. The Debian package remains a fallback, not installed.

## Isolated smoke test

From the project root, use `PYTHON=.venv/bin/python` on Mac or
Pi when using the headless wheel. For an apt-installed binding only, use
`PYTHON=python3` on Pi. Each command creates a fresh process:
```bash
for backend in absdiff mog2 knn; do
    "$PYTHON" examples/15-opencv/verify_opencv.py --backend "$backend" --size 80x60
done
```
Repeat with `--size 160x120` if useful. A 25% rectangular synthetic foreground
should be detected with a trained empty reference, then disappear when the
empty frame returns. OpenCV parallel regions are disabled with setNumThreads(0), OpenCL is disabled, and shadow labeling is disabled
for the adaptive models. Report peak RSS (not incremental current RSS),
import duration and per-iteration operator cost. These isolated operator numbers
do not establish real-world detection quality, integrated resource requirements
or 60 cm distance discrimination. Physical comparisons will use the same
camera/capture/rendering path and labeled near/far scenarios.

## Live comparison on Raspberry Pi

Use the Pi-local venv and the same physical camera position, room lighting,
gallery configuration and lightweight mirror profile for every run. Use
`opencv-absdiff` by default; `opencv-mog2` and `opencv-knn` are available for comparison. Stop/restore the desktop
using the verified [recovery timer procedure](../14-motion-integration/README.md#raspberry-pi-3b--dedicated-output-via-ssh)
before and after each run. Do not copy the Mac venv. If GNU time is available
at /usr/bin/time, use it to obtain total process CPU and peak RSS
(including startup/shutdown; not idle-only or mirror-only CPU).

```bash
DETECTOR=opencv-absdiff
set -o pipefail
env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 140s \
  /usr/bin/time -v .venv/bin/python -m art_mirror \
    --renderer sdl3 --motion --detector "$DETECTOR" --foreground-percent 63 \
    --camera 0 --camera-profile lightweight --rotation 90 --duration 120 \
  2>&1 | tee "$HOME/art-mirror-$DETECTOR-live.log"
```

If GNU time is unavailable, omit `/usr/bin/time -v`; the detector and
mirror session logs still work. Restart with a clear view before each run.
Wait until `Background reference ready` (about seven seconds). Test
movement at measured 120 cm, then at 60 cm and 40 cm; allow each scenario
about ten seconds and clear the scene between trials. Verify the same
artwork is restored after four seconds of qualifying inactivity and
repeat the approach; note lag, false switches, missed entries, mirror FPS
and stage times. Use a fresh 63% run before changing threshold (65% reproduces the earlier baseline). After
each test, restore the desktop and check camera LED turns off.

The OpenCV detector checks foreground on
every fresh scored gallery sample and uses independent OpenCV frame differences
for mirror maintenance. The adaptive MOG2/KNN models process each
fresh usable gallery analysis at learning rate 0.001, including
motion-positive observations, to permit slow adaptation. They do not
process mirror video. Both start with 64 training calls replaying eight
actual empty-scene samples; model thresholds/history are OpenCV defaults,
shadow labeling is disabled, and the native foreground mask is not
brightness-compensated. OpenCV selectors use 3×3 morphology and native connected components. An adaptive model can absorb a stationary or slow-moving
foreground, and lighting changes may produce different masks than a
fixed compensated reference. This is a deliberate first comparison policy,
not a validated final learning rate. Ordinary RGB region size is not
metric depth.

## Instrumented absdiff validation

Add `--motion-diagnostics` to the live command and use `DETECTOR=opencv-absdiff`.
Keep the same 120-second run and recovery timer. Start with an empty view
until calibration completes. Measure distances and note wall-clock times
of each stationary or moving interval (120 cm, 80 cm, 60 cm, 40 cm, frontal and
lateral approaches, stillness, retreat). Approach slowly without extra gestures,
then stay still for at least six seconds. Verify that after returning to gallery
it does not reopen while stationary; test deliberate movement and retreat/reentry. The log contains `Entry diagnostic:`
events and a final `Motion diagnostics summary:` JSON line.

- `confirmation_ms`: duration of the successful confirmation (T12.3:
  at least 1000 ms, with at most one negative sample). Older logs call
  this `uninterrupted_ms`. Interrupted attempts show the
  actual cancellation reason; a long gap takes precedence over a nonpositive
  observation on the same update.
- `first_candidate_to_confirm_ms` and `first_candidate_to_present_ms` start
  at the first accepted observation since the current usable gallery
  phase, potentially including unrelated earlier candidates. They are not
  measured time from a person's physical approach.
- `confirm_to_present_ms` includes processing after the confirming frame
  timestamp and camera changes; `decision_to_present_ms` starts after
  the state-machine decision. Neither measures optical latency.
- Summary groups process CPU and wall time by gallery, mirror, and the
  two profile switch phases (initial gallery includes calibration). Phase
  boundaries occur at the relevant logged first frames/presentation;
  final teardown after summary is excluded. RSS is process-wide peak,
  not per-mode memory.
- Analysis time covers the detector call for fresh observations (includes
  logging when it occurs), not capture conversion or rendering.
  Counts of observations and gaps exclude discarded/replayed samples.

When the short test succeeds, repeat with no person in view for 600 seconds
to measure the normal gallery workload. Use a **fresh recovery timer of at
least 15 minutes** and a timeout greater than the requested duration
(e.g. 630 seconds). Do not use the five-minute timer for this long test.
Verify no mirror entries and normal artwork changes. Then restore desktop.
For a 30-minute stability run, choose a timer longer than the total
execution plus cleanup (e.g. 35 minutes).

## References

- [OpenCV threading configuration](https://docs.opencv.org/4.9.0/db/de0/group__core__utils.html)
- [OpenCV 4.10 MOG2](https://docs.opencv.org/4.10.0/d7/d7b/classcv_1_1BackgroundSubtractorMOG2.html)
- [OpenCV background subtractor parameters](https://docs.opencv.org/4.10.0/d4/d7d/structcv_1_1gapi_1_1video_1_1BackgroundSubtractorParams.html)
- [Raspberry Pi OS Python virtual environments](https://www.raspberrypi.com/documentation/computers/os.html)
- [Raspberry Pi forum: virtual environment with system packages](https://forums.raspberrypi.com/viewtopic.php?t=358138)
- [Raspberry Pi forum: Trixie temporary storage and pip](https://forums.raspberrypi.com/viewtopic.php?t=394977) (anecdotal, different hardware)
- [OpenCV headless wheels 4.10.0.84](https://pypi.org/project/opencv-python-headless/4.10.0.84/)
- [Debian Trixie ARM64 Python bindings](https://packages.debian.org/trixie/arm64/python3-opencv)
- [Raspberry Pi forum: apt versus source build on Pi 3](https://forums.raspberrypi.com/viewtopic.php?t=382176) (older OS, anecdotal)
