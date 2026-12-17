# Roadmap and Implementation Status

V0.1: local gallery implemented and basic operation verified on Raspberry Pi 3B+. Full production validation, integrated KMSDRM and Zero 2 W testing remain pending.

See the [specification](spec.md), [architecture](architecture.md) and [validation record](validation.md).

## Phase 0 — Environment and Design

- [x] **T00 — Diagnostics:** macOS and Raspberry Pi OS environments, memory, ARM64 architecture, SDL2 availability and Wayland session.
- [x] **T01 — Design:** requirements and acceptance criteria; ports and adapters architecture; technology selection ([ADR-0001](adr/0001-rendering.md), [ADR-0002](adr/0002-gallery-renderer.md)).

## Phase 1 — Gallery

| ID | Task | Status | Criteria |
|---|---|---|---|
| T02 | Isolated SDL2 prototype: JPEG/PNG, cover fit, graphics backend and preliminary measurements. | Complete | Technical feasibility on Mac and Pi 3B+; not product certification. |
| T03.1 | JSON configuration, defaults, validation and relative paths. | Complete | AC-G03, AC-G10 |
| T03.2 | Non-recursive local catalog, extensions and access errors. | Complete | AC-G01, AC-G04–06 |
| T03.3 | Cycle-based selection, presentation confirmation and invalid image exclusion. | Complete | AC-G04–06, AC-G08–09 |
| T03.4 | Cover geometry, dimensions and rotation. | Complete | AC-G02 |
| T03.5 | Renderer contract, timing, events, recovery and cleanup. | Complete | AC-G01, AC-G03–10 |
| T03.6 | SDLRenderer adapter; textures, native errors, events and resource cleanup. | Complete | AC-G01–02, AC-G05–07 |
| T03.7 | CLI, composition, logging, 0/90/270 orientation and dedicated execution. | Implemented; physical validation pending | AC-G01–02, AC-G07, NFR-05 |
| T03.8 | Random/sequential order, configuration and presentation logging. | Complete; basic operation verified on Pi | AC-G05, AC-G08–09, AC-G11 |
| T04 | V0.1 production validation. | In progress | AC-G01–14, NFR-01, NFR-05 |
| T04.1 | Large image handling and renderer texture limits. | Implemented; reported oversized JPEG verified on Pi Wayland; broader physical tests pending | AC-G13, NFR-01, NFR-05 |
| T04.2 | Configurable cover/contain fitting. | Implemented; native dummy and unit tests passed; contain confirmed on physical Pi Wayland; rotated KMSDRM pending | AC-G12 |
| T04.3 | Adaptive image fitting with a configurable crop limit (40% by default). | Implemented; unit and native dummy tests passed; adaptive fitting confirmed on physical Pi Wayland; rotated KMSDRM pending | AC-G14 |
| T04.4 | Integrated gallery benchmark: accelerated changes, normal interval, CPU/RSS and system memory/swap. | Pi 3B+ Wayland accelerated (68 changes), 30-minute normal (59 changes), and KMSDRM accelerated (69 changes) benchmarks passed; portrait output and desktop restoration confirmed; 30-minute SDL3 KMSDRM normal benchmark (59 changes) passed; broader verification pending | AC-G03, AC-G07–09, NFR-01, NFR-05 |

**Pending validation (T03.7/T04):**

- [x] Integrated gallery execution and physical portrait HDMI orientation under KMSDRM with cover fit and rotation 90°.
- [x] Desktop restoration after the accelerated KMSDRM benchmark.
- [ ] Additional recovery scenarios and termination via local Esc/remote interruption.
- [ ] Visual verification of cover/contain/auto fit and ordering, including invalid images and empty collections.
- [x] At least 50 accelerated image changes on Pi 3B+ with Wayland (68 observed).
- [x] A 30-minute Wayland session at the current normal interval (30 seconds, 59 changes).
- [x] Initial accelerated Wayland/KMSDRM comparison of available RAM, RSS, peak memory, swap and process CPU.
- [x] Normal-interval SDL3 KMSDRM benchmark (30 minutes, 59 changes).
- [ ] Additional dedicated-profile verification, including physical SDL3 desktop restoration.
- [ ] High-resolution image tests and memory stability.
- [ ] Physical Zero 2 W testing when available.

Exit criterion: stable gallery independent of the camera.

## Phase 2 — Mirror Mode

- [ ] T05 — Identify UVC camera and V4L2 formats, and verify a representative inexpensive HD webcam when available. [Diagnostic procedure prepared](../examples/05-camera/README.md); Logitech C920 enumerated via uvcvideo; capture and metadata nodes distinguished; V4L2/SDL3 advertised YUYV and MJPG profiles matched (217 combinations); six capture-only profiles acquired successfully on the Pi (720p MJPG 30 FPS delivered 27.26 FPS); inexpensive device validation pending.
- [ ] T06 — Capture video, flip it horizontally and display it without distortion. [SDL2 synthetic rendering experiment passed](../examples/06-video-rendering/README.md); live-video implementation and physical validation pending.
  - [ ] T06.0 — Validate SDL3 and SDL3_image on macOS ARM64 and Raspberry Pi OS ARM64, including Python access and version compatibility. Native loading and JPEG/PNG rendering passed on both Mac and Pi (SDL 3.2.10 target); visible Cocoa and Wayland/OpenGL confirmed. Camera, SDL3 KMSDRM and renderer acceleration/performance checks remain pending in subsequent tasks.
  - [x] T06.1 — Implement and test the [Capture port and VideoFrame contract](architecture.md#capture-port-and-frame-contract-t061). Approved RGBA32, immutable owned bytes with explicit pitch, monotonic acquisition timestamp and documented capture lifecycle; 20 new unit tests, all 226 passed under both Mac Python versions. Real capture and its performance are not established by the fake lifecycle tests.
  - [x] T06.2 — Evaluate SDL3 camera capture independently; measure negotiated formats and frame delivery. [Discovery and bounded capture probe](../examples/07-sdl3-environment/README.md#sdl3-camera-discovery-and-capture-only-diagnostic) passed on the Pi/C920: 217 modes discovered and six profiles acquired successfully; five delivered approximately nominal rates, while 720p MJPG 30 FPS delivered 27.26 FPS. Capture-only feasibility, not full video performance; see [measurements](validation.md#t062--physical-sdl3-capture-only-benchmark-2026-12-15).
  - [ ] T06.2a — Evaluate the complete camera-to-display pipeline in a [standalone SDL3 mirror preview](../examples/08-sdl3-mirror/README.md) before production renderer migration. Native macOS synthetic YUY2/JPEG and 21 simulated tests passed. Physical Pi/C920 cover preview and desktop recovery confirmed; initial user-observed delay about two seconds. Three fullscreen 15 FPS modes delivered 8.62–10.94 presentation FPS; draw/present wall time 77.29–90.60 ms dominated measured stages. Split timing and controlled graphics comparison passed: 450×800 windowed reached 15.01 FPS (visually mirror-like), while 900×1600 fullscreen OpenGL/ES 2 delivered 10.91/10.54 FPS with 81.08/83.91 ms presentation calls. Direct SDL3 KMSDRM reached 15.10 FPS at 640×480 YUY2 and looked fluid; output unexpectedly changed from 1600×900 to 1280×960 with slight distortion. Native-mode preservation retest passed in SDL: original/requested/final mode 1600×900 at 59.97 Hz, 15.04 presentation FPS, 1.92 ms presentation call, 5.0 ms maximum relative capture-delay change, peak RSS 98.61 MiB. Direct HD comparison completed: 720p MJPG 15 FPS delivered 15.08 presentation FPS (63.21% one-core CPU, 113.41 MiB peak RSS); 720p MJPG 30 FPS delivered 22.13 presentation FPS (93.14%, relative delay change +274.7 ms). Both retained original SDL mode. Low-resource VGA/15 and HD/15 profiles are proposed for review; user confirmed that vertical distortion disappeared and no major visual quality difference was apparent in the short VGA/HD comparison. Longer quality/stability testing, desktop restoration for corrected/HD runs, and Mac live camera testing remain pending.
  - [ ] T06.3 — Evaluate an SDL3 renderer against gallery acceptance criteria and the SDL2 performance baseline (Wayland and KMSDRM). Adapter implemented with unchanged Renderer port and opt-in CLI selection; SDL2 remains default. 201 hardware-independent tests passed on Mac Python 3.13.7 and 3.9.6; native dummy/software pixel checks passed on both and integrated dummy gallery exited cleanly after SIGINT. Cocoa window creation in the managed execution environment aborted during native AppKit registration. User saw the integrated Pi Wayland gallery start with a brief small-image flash; Wayland fullscreen now requests the detected desktop bounds rather than the development size. Five additional tests passed (206 total on both Mac Python versions). Physical Pi/Wayland startup retest passed: requested and actual 900×1600, reported texture limit 2048×2048, first image presented and user confirmed the startup flash disappeared. SDL3 accelerated Wayland benchmark passed: 68 changes, zero repeats/invalid/errors, clean SIGINT exit, 8.080% CPU (one core), 147.19 MiB sampled peak RSS, no increase in pre-existing 18.63 MiB system swap. SDL3 accelerated KMSDRM benchmark passed: 68 changes, zero repeats/invalid/errors, 10.340% one-core CPU, 146.48 MiB sampled peak RSS, zero system swap, clean SIGINT exit. SDL3 normal-interval KMSDRM benchmark passed: 30 minutes at 30-second intervals, 59 changes, zero repeats/invalid/errors, SIGINT exit 130, 3.899% one-core CPU, 146.24 MiB sampled peak RSS, 556.29 MiB minimum available system RAM and zero swap. User confirmed that all images displayed correctly during the 30-minute SDL3 KMSDRM run. Desktop restoration for the SDL3 runs, specific oversized-image verification, longer-term memory trend analysis and full Mac/Pi parity remain pending. See [evaluation procedure](../examples/09-sdl3-gallery/README.md).
  - [ ] T06.4 — Select the runtime based on evidence; if SDL3 is selected, use it for both capture and rendering, without mixing major versions ([ADR-0003](adr/0003-mirror-sdl-version.md)). Validate live mirrored preview.
  - [ ] T06.5 — Design and implement an isolated SDL3Capture adapter for the approved contract. Follow the [capability-based device/profile negotiation, frame ownership and camera-event routing design](architecture.md#proposed-sdl3-capture-adapter-t065) (HD-first profile selection approved and implemented), then test actual camera acquisition, failure cleanup, and the added owned-buffer cost. No gallery or proximity integration in this step.
    - [x] T06.5a — Pure camera mode selection and ranking: HD-first auto, VGA-limited lightweight, native rational rates and bounded fallback. Nineteen new unit tests; 245 total passed on both Mac Python versions.
    - [x] T06.5b — Native camera discovery, SDL3Capture lifecycle, owned frames, event/failure handling, and [standalone diagnostic](../examples/10-sdl3-capture/README.md) implemented. Twenty-six new tests; 271 total passed on both Mac Python versions. Native synthetic YUY2/MJPG copy and gallery regression checks passed on Mac. Pi/C920 selected and effective modes matched for both profiles (HD MJPG 15 and VGA YUY2 15); both manually interrupted and reported shutdown. Completed 30-second acquisition with owned RGBA32 frames: auto 446 frames / 15.00 delivery FPS / 74.26% one-core CPU / 48.45 MiB peak RSS / 8.806 ms mean copy; lightweight 447 frames / 15.00 delivery FPS / 25.78% CPU / 31.31 MiB RSS / 4.170 ms mean copy. Auto shutdown confirmed; physical lightweight unplug detected and cleanup reported, followed by successful reconnect in a new process (447 frames, 15.00 delivery FPS, 26.07% CPU, 31.36 MiB peak RSS, 4.161 ms mean copy and confirmed shutdown). Standalone Pi/C920 acceptance passed. Mac/cheap webcam hardware validation and automatic recovery during integrated operation remain pending.
    - [ ] T06.6 — Manual mirror-only composition implemented using SDL3Capture and SDL3Renderer, separate VideoRenderer port, reusable streaming texture, centralized SDL event routing, bounded session. Nineteen additional unit tests (290 total) and native mirror pixel checks passed on both Mac Python versions; gallery/capture regressions passed. [Physical Pi/C920 lightweight KMSDRM run](../examples/11-sdl3-mirror/README.md) passed: 447 frames in 30 s, 14.90 mean FPS, 30.445% one-core CPU, 99.86 MiB peak RSS, 5.35 ms mean render, +5.354 ms maximum relative delay drift, matching 1600×900 mode and reported shutdown. Matching auto HD KMSDRM run also passed: 447 frames in 30.058 s, 14.87 mean FPS, 90.506% one-core CPU, 116.70 MiB peak RSS, 9.76 ms mean render, 17.404 ms maximum relative delay change, matching mode and reported shutdown. User confirmed good visual fluidity for both, little perceived image-quality difference and grain in both; lighting/crop causes not established. Separate reflection/proportions/restoration, integrated removal and Mac live validation pending; no proximity or gallery transitions.
- [ ] T07 — Measure resolution, FPS and behavior on disconnection/exit.

## Phase 3 — Proximity and Interaction

- [ ] T08 — Test state machine, hysteresis and timing.
- [ ] T09 — Implement the state controller.
- [ ] T10 — Implement a lightweight presence/proximity detector and calibrate it on Raspberry Pi.
- [ ] T11 — Integrate gallery, detection and mirror mode; validate transitions and failure recovery.

## Phase 4 — Dedicated Device

- [ ] T12 — Measure CPU, memory, temperature, FPS and latency; optimize based on results.
- [ ] T13 — Validate Raspberry Pi OS Lite deployment, permissions and dedicated mode.
- [ ] T14 — Automatic startup, runtime user, logging policy and recovery.
- [ ] T15 — Reboot and extended operation tests.

## Phase 5 — Physical Integration and Evolution

- [ ] T16 — Frame, camera placement, ventilation and mounting.
- [ ] T17 — Evaluate a ToF sensor, local management and authorized image sources.
- [ ] T18 — Design interactive mirror settings for mouse/touch, enumerate camera capabilities and allow manual eligible-resolution selection and live preview comparison; validate mode changes and recovery. Future scope, not part of initial capture integration.

## Definition of Done

Implementation, relevant tests and documentation are up to date; evidence and limitations are recorded. Completing a component does not imply full release acceptance or compatibility with untested hardware.
