# T06 — Synthetic Streaming Texture Experiment

**Status:** local functional experiment; real webcam capture and Raspberry Pi performance remain pending.

This isolated example checks whether SDL can present successive frames through a reusable texture, mirror them horizontally in the logical portrait orientation, and retain correct aspect ratio under physical display rotation. It does not add any video functionality to the production gallery, activate a camera or require OpenCV.

## Run the native verification on macOS

From the repository root, with the existing PySDL2 virtual environment:

```bash
SDL_VIDEODRIVER=dummy PYTHONPATH=src \
.venv/bin/python examples/06-video-rendering/verify_streaming.py
```

The experiment creates asymmetric 160×120 RGBA frames with changing colored quadrants. For each combination of upload method and output rotation, it creates one texture with streaming access and updates it three times. The real SDL software renderer is used to check four color samples and a black margin per frame, before presenting. Logical rotation 0 uses a portrait window, while 90 and 270 use a landscape window. The production geometry helper calculates contain fitting.

- `SDL_UpdateTexture`: simple upload baseline.
- `SDL_LockTexture` + `SDL_UnlockTexture`: writable streaming texture access; respects the actual texture pitch.
- `SDL_RenderCopyExF` with `SDL_FLIP_HORIZONTAL`: combined mirroring and output rotation, without a separate flipped frame buffer in the application.

The test uses contain geometry to verify complete frame content and margins; the final mirror-mode fitting policy is not decided by this experiment. It does not open a physical window, measure frame rate or prove performance on the target.

## Next implementation proposal

Complete [camera discovery](../05-camera/README.md) before selecting actual camera settings.

1. **Capture**: start with an independent adapter experiment; measure actual negotiated format, dimensions, returned frames, CPU, RSS, and error behavior. Evaluate SDL3 camera capture first, as described in [ADR-0003](../../docs/adr/0003-mirror-sdl-version.md). OpenCV VideoCapture, raw V4L2 or GStreamer remain alternatives if SDL3 proves unsuitable. No production dependency is selected or installed by this experiment.
2. **Frame contract**: keep the capture library outside application logic and rendering interfaces. A frame should describe its dimensions, pixel format, row pitch and pixel data with clear ownership/lifetime; timestamps and freshness can be added as the capture requirements are validated. Select the actual transfer format after the capability and capture tests.
3. **Rendering**: reuse the fitting/rotation helpers; evaluate an SDL3 renderer alongside the existing SDL2 baseline in separate processes. If SDL3 is selected, use it for both capture and rendering. Reuse a streaming texture across compatible frames, recreate only when the format or dimensions change. Benchmark both upload approaches on the Pi without pixel readback overhead. Prefer the simplest measured implementation that meets the hardware budget.
4. **Preview and cleanup**: start with a standalone local preview (no gallery integration, no proximity detection). Check correct left/right reflection, logical orientation, aspect ratio, clean teardown, camera-disconnection behavior and frame rate. All frames remain in memory, and the camera is active only during explicit testing at this stage.

Avoid unbounded frame queues or unnecessary copies. If capture blocks or exhibits significant delay, evaluate a bounded/latest-frame mechanism after measuring the problem rather than introducing threads prematurely. Acceptance thresholds for frame rate and latency and the user-facing mirror fitting policy are still to be agreed.

## References

- [SDL streaming texture access](https://wiki.libsdl.org/SDL2/SDL_TextureAccess)
- [SDL texture updates](https://wiki.libsdl.org/SDL2/SDL_UpdateTexture)
- [SDL texture locking](https://wiki.libsdl.org/SDL2/SDL_LockTexture)
- [SDL subpixel rectangle rendering, rotation and flip](https://wiki.libsdl.org/SDL2/SDL_RenderCopyExF)
- [OpenCV VideoCapture API](https://docs.opencv.org/4.x/d8/dfe/classcv_1_1VideoCapture.html)

SDL recommends lock/unlock for frequently updated streaming textures. This example verifies both upload methods functionally; it is not a speed comparison.
