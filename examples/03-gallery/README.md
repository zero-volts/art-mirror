# T03.7 — Gallery Execution and Validation

Integrated test of Catalog, Gallery, Application, SDLRenderer and the CLI. The example configuration uses synthetic fixtures and a two-second interval; it does not modify the main gallery configuration.

## macOS

Install the [dependencies](../../README.md#installation) and run from the project root:

```bash
PYTHONPATH=src .venv/bin/python -m art_mirror --help
PYTHONPATH=src .venv/bin/python -m art_mirror --windowed --config examples/03-gallery/config.json
```

To use the main configuration, omit `--config`. Press Esc or Ctrl+C to exit the application.

## Configurable Fit

The gallery configuration accepts `"fit": "cover"` (default), `"fit": "contain"` or `"fit": "auto"`. Cover fills the display and crops excess content; contain scales the full image to fit, with centered black margins. Auto uses `"auto_crop_limit_percent": 40` by default to select cover if the estimated cropped area is at most 40%, otherwise contain. The limit is configurable from 0 through 100; the choice is logged per new image. Change the JSON configuration and restart the application. Oversized textures are downscaled independently of fit, with the original files retained. Use contain for posters or images with text near the edges.

## Transfer to Raspberry Pi over SSH

From the project root on the development machine:

```bash
PI=USERNAME@PI_IP_ADDRESS
ssh "$PI" 'mkdir -p ~/art-mirror/examples/01-pysdl2 ~/art-mirror/examples/03-gallery ~/art-mirror/images'
scp -r src "$PI:~/art-mirror/"
scp -r examples/01-pysdl2/fixtures "$PI:~/art-mirror/examples/01-pysdl2/"
scp examples/03-gallery/config.json "$PI:~/art-mirror/examples/03-gallery/"
```

This transfer contains only the code and fixtures required for the test. To run the main gallery, also transfer `config.json` and the selected images to their corresponding locations (`~/art-mirror/config.json` and `~/art-mirror/images/`). Copy the main configuration only when replacing the existing configuration is intended. Do not transfer the development machine's virtual environment or local notes.

## Raspberry Pi with a Wayland Desktop

Run over SSH under the same user account as the graphical session:

```bash
cd ~/art-mirror
XDG_RUNTIME_DIR=/run/user/$(id -u) \
WAYLAND_DISPLAY=wayland-0 \
SDL_VIDEODRIVER=wayland \
PYTHONPATH=src \
timeout --signal=INT --kill-after=5s 20s \
python3 -m art_mirror --config examples/03-gallery/config.json
```

Verify portrait presentation, centered cropping, automatic image changes and return to the desktop. The timeout avoids relying on a local keyboard. Exit code 124 normally indicates that the time limit was reached, not a graphics failure.

## KMSDRM Without a Desktop

Optional direct HDMI execution test. Backend feasibility was verified by the T02 prototype; integrated physical rotation validation remains pending. Requires working SSH and DRM/KMS availability.

**This test temporarily interrupts the desktop. Save all graphical work before starting.** Do not change the boot target or stop SSH.

Check available backends, devices and services:

```bash
python3 -c 'import sdl2; print([sdl2.SDL_GetVideoDriver(i).decode() for i in range(sdl2.SDL_GetNumVideoDrivers())])'
ls -l /dev/dri/
id
systemctl is-active display-manager.service ssh.service
```

With the backend available, appropriate permissions and both services active, schedule automatic desktop recovery:

```bash
sudo systemd-run --unit=art-mirror-restore-desktop --on-active=3min --timer-property=AccuracySec=1s /usr/bin/systemctl start display-manager.service
systemctl list-timers --all art-mirror-restore-desktop.timer
```

**Do not continue until the timer is confirmed active with a scheduled next trigger.** Temporarily stop the desktop:

```bash
sudo systemctl stop display-manager.service
systemctl is-active display-manager.service ssh.service
```

The display manager should be inactive and SSH active. Run without sudo from the project root:

```bash
env -u DISPLAY -u WAYLAND_DISPLAY SDL_VIDEODRIVER=kmsdrm \
SDL_KMSDRM_DEVICE_INDEX=0 PYTHONPATH=src \
timeout --signal=INT --kill-after=5s 20s \
python3 -m art_mirror --config examples/03-gallery/config.json --rotation 90
```

Choose `--rotation 90` or `--rotation 270` based on physical mounting of a landscape output. If the output is already portrait, use `--rotation 0`. No resolution is forced; the renderer logs the detected resolution. Do not disable DRM master or run the application as root to resolve errors.

Explicitly restore the desktop even if the test fails:

```bash
sudo systemctl start display-manager.service
systemctl is-active display-manager.service
```

Only after verifying that the desktop is active and has been restored, cancel scheduled recovery:

```bash
sudo systemctl stop art-mirror-restore-desktop.timer
```

The timer reduces the risk of losing the desktop if the SSH session ends, but does not guarantee recovery in the event of a system failure.

## Automated Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
SDL_VIDEODRIVER=dummy PYTHONPATH=src .venv/bin/python examples/03-gallery/verify_dummy.py
```

The native test uses real SDL and temporary files, verifying valid images, exclusion of an invalid file, exit through Esc and geometry for 90° and 270° rotations using pixel samples. Sampling does not certify physical HDMI output or KMSDRM operation, and may depend on the backend and SDL version.

See [validation](../../docs/validation.md) for results and limitations.

The native dummy check also emulates a 2048×2048 texture limit while loading synthetic 1920×2644 JPEG and PNG files, including indexed transparency. It verifies the resulting texture dimensions, contain margins, transparency and unchanged input files.

The native dummy check also verifies auto fit at a 40% limit with generated PNGs at 25%, 43.75% and exactly 40% estimated crop, checking rendered pixels for the expected margins.
