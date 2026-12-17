# T05 — USB Camera Discovery

**Status:** procedure prepared; physical camera validation pending.

Discover a USB webcam's actual capabilities before choosing a capture library, pixel format or resolution. Run these commands on Raspberry Pi after any gallery benchmark finishes. They are independent of the application and do not require changes to its configuration.

## 1. Identify the camera

Connect the webcam and inspect the devices:

```bash
lsusb
v4l2-ctl --list-devices
ls -l /dev/v4l/by-id/ /dev/v4l/by-path/
id
```

`v4l2-ctl` was available during the environment diagnosis; if it is missing, check `apt-cache policy v4l-utils` before installing anything. The USB list may also require `usbutils`. One physical camera may expose several V4L2 devices, including metadata-only devices. Raspberry Pi also exposes internal codec and ISP video nodes. Do not assume the webcam is `/dev/video0`.

Use the webcam's capture node or its corresponding persistent link when available. Replace the following example with the actual node:

```bash
CAM=/dev/video0
v4l2-ctl -d "$CAM" --info
v4l2-ctl -d "$CAM" --list-formats-ext
v4l2-ctl -d "$CAM" --get-fmt-video --get-parm
```

Look specifically for **Device Caps** containing Video Capture (rather than metadata or codec-only capabilities), the driver and USB bus information, and the advertised format/resolution/frame-rate combinations. UVC cameras commonly use the `uvcvideo` driver. Missing persistent links are not necessarily errors; choose the verified capture node. Device numbering can change after reconnecting.

## 2. Bounded capture-only test

Choose a combination actually advertised by the device. The example below requests 640×480 MJPG at 15 FPS, only if that combination is available. YUYV is another candidate. Drivers may adjust the requested settings; inspect the returned format and interval rather than assuming the requested values were honored.

```bash
timeout --signal=INT --kill-after=3s 30s \
  v4l2-ctl -d "$CAM" \
  --set-fmt-video=width=640,height=480,pixelformat=MJPG \
  --set-parm=15 --get-fmt-video --get-parm \
  --stream-mmap=4 --stream-count=120 --stream-to=/dev/null
echo "Exit status: $?"
```

This temporarily negotiates capture settings and streams up to 120 frames, discarding all frame data into `/dev/null`. It does not save or transmit footage. Camera activation is expected during this step. Check the actual output, reported FPS and exit code; 124 indicates timeout, not a successful completed capture. Do not use sudo to bypass an access error; inspect device ownership and group membership first. No gallery instance should be running during this performance test. Close other camera users.

If supported, repeat with YUYV or other advertised resolutions and rates by changing the requested combination. The recommendations below are exploratory, not acceptance targets.

| Candidate | Purpose |
|---|---|
| 640×480, 15 FPS | Initial low-resource baseline. |
| 640×480, up to 30 FPS | Compare smoothness and capture throughput. |
| 1280×720, 15–30 FPS | Explore higher detail only after establishing the baseline. |

YUYV is uncompressed and MJPG is compressed. The latter can reduce USB traffic but needs decoding before display. Actual performance depends on the camera, USB path, driver, decoder and processing workload. A capture-only test does not measure decode, rendering, end-to-end latency or proximity detection.

## Low-cost webcam compatibility

Use the current webcam to establish a baseline, but do not treat its best resolution, frame rate or advanced controls as requirements. Repeat the same discovery and bounded stream tests with a representative inexpensive USB webcam, preferably with genuine 1280×720 capture, when available. Prefer standard UVC devices and inspect advertised versus actual settings; do not assume MJPG, YUYV or 30 FPS at every resolution. Test the most constrained supported practical profile as well as HD when supported. Avoid relying on vendor software or autofocus. Restricting a higher-end camera to lower capture profiles helps measure resource use but cannot simulate all driver, sensor, lens or streaming behavior of another camera.

## Acceptance evidence

- USB model, driver, verified capture device and access under the application user.
- Supported pixel formats, resolutions and frame intervals.
- At least one successful bounded stream with negotiated settings and reported FPS.
- Clean return to the shell with no saved images or video.

Record results in [validation](../../docs/validation.md). A capture node or advertised format by itself does not prove successful frame capture.

## References

- [Debian trixie v4l2-ctl manual](https://manpages.debian.org/trixie/v4l-utils/v4l2-ctl.1.en.html)
- [Linux V4L2 capability query](https://docs.kernel.org/userspace-api/media/v4l/vidioc-querycap.html)
- [Linux V4L2 device naming and opening](https://docs.kernel.org/userspace-api/media/v4l/open.html)
- [Raspberry Pi forum: querying USB camera formats on Pi 3](https://forums.raspberrypi.com/viewtopic.php?t=344349) (device-specific example, not proof of support for this webcam)
