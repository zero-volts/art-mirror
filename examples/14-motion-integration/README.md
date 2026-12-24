# T11 — Camera-driven gallery and mirror validation

This procedure exercises the current OpenCV detector with the actual CLI. See [OpenCV validation](../15-opencv/README.md#instrumented-absdiff-validation) for detailed timing diagnostics.
It does not use keyboard or synthetic presence. No camera images are saved.
The normal gallery remains the default when `--motion` is omitted.

## Preferred stability test — boot to console (T12/T13)

For dedicated-device testing with the existing Raspberry Pi OS installation,
first verify that SSH starts on boot (`systemctl is-enabled ssh.service` and
`systemctl is-active ssh.service`). Set `sudo systemctl set-default multi-user.target`
and reboot. This preserves the installed desktop but starts in console mode.
To reverse the persistent change, set `graphical.target` as the default and
reboot. See the [Raspberry Pi boot configuration guide](https://www.raspberrypi.com/documentation/computers/configuration.html#boot-to-console-or-desktop).

After reconnecting by SSH, collect the baseline:

```bash
systemctl get-default
systemctl is-active display-manager.service graphical.target ssh.service
systemctl list-timers --all | grep -Ei 'art-mirror|restore' || true
free -h
ls -l /dev/dri/
```

Expect multi-user.target, inactive display manager and graphical target, active
SSH and available DRM devices. No desktop recovery timer should be scheduled.
If the display manager is active or a recovery timer is pending, do not
start this controlled comparison until the conflict has been resolved.
Do not start the desktop during the experiment.

From the Pi project root, with the platform-local venv and current code:

```bash
START=$(date '+%Y-%m-%d %H:%M:%S')
LOG="$HOME/art-mirror-stability-$(date +%Y%m%d-%H%M%S)"
set -o pipefail
env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 140s \
  .venv/bin/python -m art_mirror --renderer sdl3 --motion --detector opencv-absdiff \
    --foreground-percent 65 --motion-diagnostics \
    --camera 0 --camera-profile lightweight --rotation 90 --duration 120 \
  2>&1 | tee "$LOG.log"
echo "Run exit status: $?"
sudo journalctl -k -b --since "$START" --no-pager > "$LOG-kernel.log"
sudo journalctl -b -u display-manager.service --since "$START" --no-pager > "$LOG-display-manager.log"
systemctl is-active display-manager.service graphical.target ssh.service
free -h
```

Use the known 1600x900 output and rotation 90; adjust only if physical
orientation has changed. Leave the camera view empty until calibration is
ready. Exercise repeated measured near/far approaches, stillness and
retreat/reentry. Record visual presentation, error messages, exit status,
final motion summary, and whether the camera LED goes out. A clean first
run permits a longer 30-minute test; it does not prove the cause of the
previous pageflip errors or replace extended validation. On failure,
preserve the logs and note whether SSH still responds. Remain in console
mode after the test.

## T12.2 — 30-minute console-boot stability run

Use the console-boot baseline above. Keep the display manager inactive and
do not schedule desktop recovery. Check that the Pi-local interpreter
exists and that no other Art Mirror process owns the display. Run from
`~/art-mirror` on the Pi (Bash); keep the same gallery configuration,
camera placement and lighting as T12.1. The following block creates a
timestamped report directory in the home directory, outside the repository.

```bash
cd ~/art-mirror
START=$(date '+%Y-%m-%d %H:%M:%S')
REPORT="$HOME/art-mirror-t12-2-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$REPORT"

{
  systemctl get-default
  systemctl is-active display-manager.service graphical.target ssh.service
  systemctl list-timers --all
  free -h
} > "$REPORT/baseline.log"

env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 1820s \
  .venv/bin/python -m art_mirror --renderer sdl3 --motion \
    --detector opencv-absdiff --foreground-percent 65 --motion-diagnostics \
    --camera 0 --camera-profile lightweight --rotation 90 --duration 1800 \
  > "$REPORT/application.log" 2>&1 &
RUNNER=$!

printf 'timestamp,pid,rss_kib,cpu_lifetime_percent,temp_millic,available_kib,swap_used_kib\n' > "$REPORT/resources.csv"
while kill -0 "$RUNNER" 2>/dev/null; do
  # timeout launches one direct Python child; sample that child, not timeout.
  SAMPLE=$(ps --ppid "$RUNNER" -o pid=,rss=,pcpu= | awk 'NR==1 {print $1 "," $2 "," $3}')
  if [ -n "$SAMPLE" ]; then
    TEMP=$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo NA)
    MEM=$(awk '/^MemAvailable:/ {a=$2} /^SwapTotal:/ {t=$2} /^SwapFree:/ {f=$2} END {print a "," t-f}' /proc/meminfo)
    printf '%s,%s,%s,%s\n' "$(date -Iseconds)" "$SAMPLE" "$TEMP" "$MEM" >> "$REPORT/resources.csv"
  fi
  sleep 10
done

wait "$RUNNER"
STATUS=$?
echo "Run exit status: $STATUS" | tee "$REPORT/exit-status.log"
sudo journalctl -k -b --since "$START" --no-pager > "$REPORT/kernel.log"
sudo journalctl -b -u display-manager.service --since "$START" --no-pager > "$REPORT/display-manager.log"
systemctl is-active display-manager.service graphical.target ssh.service > "$REPORT/end-services.log"
free -h > "$REPORT/end-memory.log"
echo "$REPORT"
tail -n 15 "$REPORT/application.log"
```

CPU in the CSV is the cumulative process average reported by ps, not a
ten-second delta; use the final motion summary for per-mode CPU. RSS is
current process memory, in KiB; temperature is the thermal zone reading
in millidegrees Celsius. A missing sample or unavailable sensor must
not be interpreted as zero. The first sample may be delayed by startup.
The timeout is a safety ceiling of 1820 seconds; normal application
completion is expected at 1800 seconds with exit 0. Use another SSH
session for `tail -f` on the application log if desired.

Leave the camera view empty until calibration completes. Allow natural
gallery operation for most of the run, and exercise repeated approaches,
mirror motion, stillness and retreat at roughly five-minute intervals.
Record perceived fluency and any black screen or unexpected activation.
Do not unplug the camera in this run (separate recovery test).
Compare RSS at similar modes after warm-up and near the end; one peak
alone cannot establish a leak. Preserve all report files. Acceptance
requires clean termination, no unexpected native rendering errors or
hangs, successful visual transitions, released camera, stable resources
and inactive display manager throughout. If the previous pageflip issue
does not recur, this supports but does not establish the desktop-conflict
hypothesis.

## T12.3 — Entry responsiveness validation

Keep the same Pi console-boot environment, camera position, lighting,
gallery config and lightweight capture profile as T12.2. Verify the
display manager is inactive and no other application owns the display.
Deploy only the changed detection/state/diagnostic modules if keeping
the pre-mat baseline. Do not enable the systemd service for this test.

From the Pi project root:

```bash
cd ~/art-mirror
systemctl get-default
systemctl is-active display-manager.service graphical.target ssh.service
LOG="$HOME/art-mirror-t12-3-$(date +%Y%m%d-%H%M%S).log"
set -o pipefail
env -u DISPLAY -u WAYLAND_DISPLAY \
  SDL_VIDEODRIVER=kmsdrm SDL_KMSDRM_DEVICE_INDEX=0 SDL_RENDER_DRIVER=opengl \
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src \
  timeout --signal=INT --kill-after=5s 380s \
  .venv/bin/python -m art_mirror --renderer sdl3 --motion \
    --detector opencv-absdiff --foreground-percent 65 --motion-diagnostics \
    --camera 0 --camera-profile lightweight --rotation 90 --duration 360 \
  2>&1 | tee "$LOG"
echo "Run exit status: $?"
```

Wait for "Background reference ready" with an empty view. Confirm the
new "Motion entry policy: confirmation=1.0 s allowed_misses=1" log.
Use a tape measure from the screen, and note the wall-clock time,
distance, observed activation/no activation and perceived delay for
each trial. Repeat five times per scenario, across additional identical
runs if necessary:

| Scenario | Expected behavior |
|---|---|
| Move at 120 cm and 100 cm | Gallery remains active |
| Approach directly from beyond 100 cm to 60 cm, then briefly stop | Mirror activates |
| Approach laterally to 60 cm | Mirror activates |
| Approach to 30–40 cm | Mirror activates |
| Hold still for at least six seconds after activation | Gallery returns without immediate reactivation |
| Remain close and deliberately move a hand/upper body, then stop | Mirror reactivates after confirmation |
| Retreat beyond the activation zone and reapproach | Mirror can reactivate |
| Change room lighting with no person in view (separate run) | No false activation |

Between independent approach trials, allow the mirror to close and move
away until the scene has cleared. Keep the previous artwork restoration
and resource measurements comparable. The new policy aims to reduce
interruptions while retaining the approximate near/far cutoff; neither
coverage nor motion is an actual distance measurement.

Collect the complete log and the timestamped observations. Compare
entry interruptions and tolerated samples, reactivation-candidate
events, confirmation_ms, confirm_to_present_ms and false positives
against the T12.2 log. Do not treat first_candidate_to_confirm_ms as
physical latency: it may include unrelated earlier activity. Four
seconds of mirror inactivity still initiates exit. Confirm sustained
15 FPS in lightweight mode, clean termination and no native errors.
Only proceed to the two-hour run after physical responsiveness is
acceptable.

## Raspberry Pi 3B+ — dedicated output via SSH

Use this alternative only if the Pi boots with the graphical desktop.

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
Measure perceived fluidity separately; one second (T12.3) is confirmation time, not end-to-end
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
threshold was 65% during the recorded T12.2/T12.3 baseline runs. The owner
initially selected 60%, then increased the provisional default to 63%
(58% hold) after reporting excessive range; explicit
65% commands above reproduce historical comparisons. Compare measured
120, 100, 80, 60 and 40 cm scenarios with `--foreground-percent N` if
recalibrating. Keep camera position and lighting fixed; use a fresh
recovery timer for every run only when using the desktop-enabled alternative. The gate measures connected image area,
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
