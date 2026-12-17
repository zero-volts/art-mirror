# ADR-0003 — Consistent SDL Version for Mirror Mode

**Status:** accepted architectural direction (2026-12-15); SDL3 migration conditional on validation.

## Context

V0.1 uses SDL2 and PySDL2 for the gallery ([ADR-0002](0002-gallery-renderer.md)). Mirror mode introduces camera capture and continuous video rendering. SDL3 provides a camera API while SDL2 does not; SDL3 is therefore a candidate for both responsibilities. The target remains Raspberry Pi 3B+ with Zero 2 W as the minimum hardware design profile.

The camera library and renderer should be independently replaceable at the application boundary. The user prefers a single SDL major version in any deployed application rather than using SDL3 for capture and SDL2 for rendering.

## Decision

- Introduce a small, backend-independent Capture port and frame contract separately from the Renderer port. Capture retrieves frames; rendering is responsible for fitting, rotation and horizontal reflection. Neither port exposes SDL or OpenCV-specific types.
- Evaluate SDL3 as the first capture implementation. If SDL3 is selected for production, use SDL3 for both capture and rendering. Do not deploy a mixed SDL2/SDL3 runtime or load both major versions into the same application process.
- Keep the current SDL2 gallery unchanged as the verified functional and performance baseline while evaluating SDL3 in independent experiments. The experiments may coexist in the repository, but run separately.
- If SDL3 fails the requirements, retain the SDL2 renderer and evaluate a separate capture backend such as OpenCV or V4L2. OpenCV remains an optional future candidate for proximity detection, independent of the capture backend.
- Select Python bindings or a minimal native API bridge only after validating the available SDL3 runtime and the required API behavior; no additional production dependency has been approved.

## Verification before migration

0. Validate native SDL3 and SDL3_image loading and the selected Python access method on macOS ARM64 and Raspberry Pi OS ARM64. Use the actual Pi SDL3 version as the API compatibility floor; keep the existing SDL2 environment intact. Verify Mac capture permissions and graphics behavior independently.
1. Identify the actual USB camera, formats and resolutions using V4L2.
2. Validate SDL3 camera enumeration, frame acquisition/release, negotiated settings, error handling and resource usage in a standalone process.
3. Validate an SDL3 renderer against the existing gallery acceptance criteria, including JPEG/PNG, fit modes, texture limits, logical/physical rotation, events, cleanup and both Wayland and KMSDRM output.
4. Compare the SDL3 gallery against the SDL2 baseline under equivalent conditions (collection, graphics environment, fit, interval, resolution and measurement duration). Evaluate CPU, resident memory, system memory, swap and playback stability. Keep Zero 2 W support unverified until physical testing is possible.
5. Verify live mirrored preview and measure achieved FPS, latency, camera disconnection and cleanup. Set video acceptance thresholds with the product owner.
6. Select the SDL3 composition for production only after reviewing the evidence. If migration is accepted, record the outcome and supersede the V0.1 graphics decision where applicable; retain ADR-0002 as historical context.

No application-level video functionality or dependency installation is implied by this architectural decision.

## References

- [SDL3 Camera API](https://wiki.libsdl.org/SDL3/CategoryCamera)
- [SDL2 API categories](https://wiki.libsdl.org/SDL2/APIByCategory)
- [Debian trixie SDL3 arm64 package](https://packages.debian.org/trixie/arm64/libs/libsdl3-0)
