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

**Pending validation (T03.7/T04):**

- [ ] Integrated gallery execution, HDMI orientation and direct KMSDRM rotation.
- [ ] Desktop recovery and termination via local Esc/remote interruption.
- [ ] Visual verification of cover/contain/auto fit and ordering, including invalid images and empty collections.
- [ ] At least 50 accelerated image changes and a session of 30 minutes or longer at the normal interval.
- [ ] Compare available RAM, RSS, peak memory, swap and CPU with/without the desktop under equivalent conditions.
- [ ] High-resolution image tests and memory stability.
- [ ] Physical Zero 2 W testing when available.

Exit criterion: stable gallery independent of the camera.

## Phase 2 — Mirror Mode

- [ ] T05 — Identify UVC camera and V4L2 formats.
- [ ] T06 — Capture video, flip it horizontally and display it without distortion.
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

## Definition of Done

Implementation, relevant tests and documentation are up to date; evidence and limitations are recorded. Completing a component does not imply full release acceptance or compatibility with untested hardware.
