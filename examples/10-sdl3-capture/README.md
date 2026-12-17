# SDL3 Capture Adapter Diagnostic

This diagnostic uses the production capture adapter, independently of the gallery and renderer. It loads SDL3 >= 3.2 and SDL3_image >= 3.2, but does not initialize video, create a window, store camera pixels or transmit them. Run it after simultaneous performance benchmarks have finished.

## Native synthetic test (Mac and Pi)

From the repository root:

```bash
PYTHONPATH=src python3 examples/10-sdl3-capture/verify_capture.py --self-test
```

Use the selected Python executable on Mac (e.g. `python3.13` or `.venv/bin/python`). The test uses real SDL conversion for synthetic YUY2 and an existing synthetic JPEG fixture. It checks owned RGBA32 bytes after releasing or overwriting the source. The JPEG fixture is larger than the selected profile budget; the synthetic test directly exercises conversion, not mode negotiation. No camera is opened.

## Camera capabilities

```bash
# Raspberry Pi, from SSH; the desktop need not be stopped.
SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src python3 examples/10-sdl3-capture/verify_capture.py --list
```

On macOS omit `SDL_CAMERA_DRIVER=v4l2` and use the chosen local Python executable in a normal terminal. The list reports each camera and its advertised modes, indicates eligible formats, and reports the preferred choice. Camera enumeration indices are session-local. If the Mac camera advertises only formats other than YUY2 or MJPG, the initial adapter will report no eligible profile; collect the actual modes before expanding the conversion support.

## Live acquisition, no preview

Run sequentially on Raspberry Pi after the gallery benchmark is complete:

```bash
for profile in auto lightweight; do
  SDL_CAMERA_DRIVER=v4l2 PYTHONPATH=src python3 examples/10-sdl3-capture/verify_capture.py \
    --camera 0 --profile "$profile" --duration 20
done
```

Use the actual camera index from the discovery output if not zero. With the previously tested C920, expect 1280x720 MJPG 15 FPS for auto and 640x480 YUY2 15 FPS for lightweight if the same capabilities are advertised. The adapter checks the effective specification after opening and permission approval, converts to RGBA32, copies an independently owned frame, then releases all borrowed/temporary surfaces. It does not fall back to another device or silently accept an unexpected negotiated mode.

No video window opens. The camera light may illuminate; wait for the requested duration in seconds. The diagnostic prints the first frame and progress about every five seconds. An interrupted run with acquired frames prints a partial summary, not a completed benchmark. Report frame count/rate, first-frame delay (measured after initialization), mean conversion/copy timings, owned payload per second, CPU percentage of one core and peak process RSS. These are acquisition + decode + copy measurements, not display FPS or optical latency. Compare them with previous capture-only and preview benchmarks as different workloads. A three-second no-frame timeout fails the diagnostic; initialization has a ten-second permission wait after opening. The measured copy timing includes checking/locking the normalized surface when necessary.

The Pi/C920 completed both 30-second profile runs at 15.00 delivery FPS: auto 446 frames, 74.26% one-core CPU, 48.45 MiB peak RSS, 8.806 ms mean copy; lightweight 447 frames, 25.78% CPU, 31.31 MiB peak RSS, 4.170 ms mean copy. Auto shutdown was reported; the lightweight output was truncated after the completed metrics. See [validation](../../docs/validation.md#physical-sdl3capture-acquisition-and-owned-copy-measurements-reported-2026-12-17) for details.

Physical removal and fresh-process recovery passed on the Pi/C920: the selected-camera disconnected diagnostic and cleanup were reported; after reconnecting the lightweight profile completed 30.002 s, 447 frames, 15.00 delivery FPS, 26.07% one-core CPU, 31.36 MiB peak RSS, 4.161 ms mean copy and explicit shutdown. Automatic reconnection during execution was not tested.

After normal tests, optionally verify interruption and removal in separate runs: stop with Ctrl+C (expected exit 130), or unplug the selected USB webcam during the run (expected nonzero exit and cleanup message). Reconnect and run again to verify recovery in a new process. Do not unplug hardware during the separate gallery benchmark. Report the actual result rather than assuming detection works on every driver.

Initial acceptance: native synthetic check succeeds, C920 selects the expected mode for both profiles, delivers owned frames consistently near the requested 15 FPS, no errors occur, and resources are released on shutdown/interruption/removal. Record deviations and resource costs in `docs/validation.md`; do not claim Zero 2 W or inexpensive webcam compatibility without actual testing.
