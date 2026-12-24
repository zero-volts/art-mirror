# T14 — Dedicated systemd service

Core service startup, reboot, unexpected-exit recovery and camera-absent
startup/restart were owner-confirmed on Raspberry Pi 3B+. Detailed journal
evidence, restart-limit and rollback validation remain open. See the
[validation record](../../docs/validation.md). Install or update only when
no benchmark or other Art Mirror process is active. The provisional foreground
entry threshold is 63% (58% hold); lateral detection and response latency
remain deferred development issues. Do not run two Art Mirror
processes on the same display or start a desktop while the service is running.

## Design

The template uses one existing, non-root Linux account per device. For example,
`art-mirror@your_user_name.service` runs as `your_user_name` from
`/home/your_user_name/art-mirror` with the Pi-local virtual environment. This initial
layout assumes a normal username and a home directory under /home; adapt
the unit for other installations. Only one instance should be enabled per Pi.
No shell wrapper, new Python dependency, root application process, network
service, desktop session, or mandatory camera device dependency is required.

- Start at multi-user.target; skip startup if the default target is not
  console mode or a display manager is already active. This is a startup
  guard, not a runtime lock against somebody starting another renderer.
- Use the known SDL3 KMSDRM/OpenGL and lightweight capture configuration;
  rotation 90, camera 0 and DRM index 0 are device-specific initial choices.
- Use inherited supplementary groups of the runtime account for DRM and V4L2.
  The account must have the required device permissions without sudo.
- Use the existing config.json for gallery settings. Runtime CLI options
  are in the service and can be customized with a systemd drop-in later.
- SIGINT requests the existing Python cleanup path. Exit 130 is accepted as
  a clean stop; the service does not restart after a deliberate stop or
  a normal exit. A nonzero failure restarts after five seconds, with at most
  five starts in a 60-second window. After hitting the limit, investigate
  the logs before resetting the failed state.
- Standard output and error go to journald. Persistence across reboot and
  retention depend on host journal configuration; no global logging policy
  is changed. No camera frames are saved.
- Camera failures continue to use the existing gallery-only fallback.
  Automatic camera reconnection and health/watchdog detection for a process
  that remains alive but freezes are not implemented by this unit.

## 1. Prerequisites — on the Pi, after the benchmark

Transfer the repository using the usual workflow, preserving the Pi-local
`.venv` and local images/configuration. Do not copy the Mac virtual environment.
Log in as the intended runtime user (not root), then:

```bash
cd ~/art-mirror
id
systemctl get-default
systemctl is-active display-manager.service
systemctl is-active ssh.service
systemctl list-timers --all | grep -Ei 'art-mirror|restore' || true
ls -l /dev/dri/ /dev/video*
.venv/bin/python -c 'import cv2, numpy; print(cv2.__version__, numpy.__version__)'
pgrep -af 'python.*-m art_mirror' || true
```

Require console default, inactive desktop, active SSH, no pending desktop
recovery timer, working Pi interpreter, no existing application process.
Check the account has access to the relevant DRM and camera nodes; if
permissions fail, inspect ownership and group membership (normally video
and render), rather than running the application as root. The camera may
be absent for gallery-only testing. Use the established manual console
test before installing if the display or camera configuration has changed.

## 2. Install but do not enable at boot yet

```bash
UNIT="art-mirror@$(id -un).service"
sudo install -m 0644 deploy/systemd/art-mirror@.service /etc/systemd/system/art-mirror@.service
sudo systemctl daemon-reload
sudo systemd-analyze verify "$UNIT"
```

Resolve any verification errors before starting. This modifies the Pi's
service configuration but does not start or enable the service.

## 3. Manual service test

```bash
sudo systemctl start "$UNIT"
systemctl status "$UNIT" --no-pager
sudo journalctl -u "$UNIT" -b -n 50 --no-pager
```

Observe the gallery, leave the scene empty for calibration, approach and
retreat, and confirm the mirror is fluid and returns to the artwork.
If startup is skipped, check the boot target and display manager first.
If the process reports a native error, inspect the journal and kernel log.

Check graceful shutdown and restart:

```bash
sudo systemctl stop "$UNIT"
systemctl is-active "$UNIT"
sudo journalctl -u "$UNIT" -b -n 30 --no-pager
sudo systemctl start "$UNIT"
sudo systemctl restart "$UNIT"
systemctl show "$UNIT" -p MainPID -p NRestarts -p ActiveState
```

Observe the camera LED and console after stop. Only one process should own
the display. A restart starts with a new gallery session and calibration.

## 4. Enable at boot — only after manual tests pass

```bash
sudo systemctl enable "$UNIT"
systemctl is-enabled "$UNIT"
sudo reboot
```

After reconnecting via SSH, set UNIT again and inspect the new boot:

```bash
UNIT="art-mirror@$(id -un).service"
systemctl is-active "$UNIT"
systemctl is-active display-manager.service
sudo journalctl -u "$UNIT" -b --no-pager
```

Verify artwork appears without SSH login (observe before connecting).
Verify mirror switching and the camera-absent fallback in separate runs.

## 5. Failure recovery — separate controlled test

After a clean stop/start and with no important operation in progress,
test an unexpected nonzero termination using
`sudo systemctl kill --kill-whom=main --signal=SIGKILL "$UNIT"`.
Check the journal, MainPID, NRestarts and visible output after at least
five seconds. This is intentionally abrupt; unlike normal stop, it does
not exercise Python cleanup. Do not repeat in a loop or during a benchmark.
If recovery fails, stop the unit, diagnose and use `sudo systemctl reset-failed
"$UNIT"` before trying again.

## 6. Rollback

```bash
sudo systemctl disable --now "$UNIT"
```

The application can now run manually. To remove the template after disabling
all instances:

```bash
sudo rm /etc/systemd/system/art-mirror@.service
sudo systemctl daemon-reload
```

If needed, start the desktop only after the service stops. To restore
persistent desktop boot, set graphical.target as the default and reboot.
SSH configuration is not changed by this service.

## Acceptance checklist

- [ ] Native unit verification passes.
- [ ] Non-root service starts and displays gallery, with no desktop or
      interactive SSH environment dependency.
- [ ] Mirror activation, return and graceful stop release camera and display.
- [ ] Startup with missing camera continues gallery without restart loop.
- [ ] Unexpected process failure restarts and returns visible output;
      repeated failure is rate-limited.
- [ ] Service starts on reboot before SSH login; disable/rollback works.
- [ ] Journal and resource usage remain acceptable during extended operation.

References:
- [systemd.service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html)
- [systemd.unit](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html)
- [Raspberry Pi forum: service output](https://forums.raspberrypi.com/viewtopic.php?t=397743)
- [Raspberry Pi forum: video startup](https://forums.raspberrypi.com/viewtopic.php?t=373681)
