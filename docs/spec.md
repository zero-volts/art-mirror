# Functional Specification — V0.1

**Status:** gallery implemented; integrated validation pending.

## Scope

Art Mirror is a local digital picture frame for an HDMI monitor. The V0.1 gallery is standalone and requires neither a camera nor an internet connection. Planned future functionality includes an electronic mirror mode with horizontally flipped live video and proximity activation.

Manual SDL3 mirror preview is available separately for validation. Automatic mirror activation, detection, gallery recovery and dedicated startup are requirements for future releases. Implementation and validation evidence is maintained separately in [validation.md](validation.md).

## Gallery Requirements

| Property | Requirement |
|---|---|
| Orientation | Portrait (vertical). |
| Source | Local images, with no remote server required. |
| Image changes | Automatic, with a configurable interval; default: 600 seconds (10 minutes). |
| Playback order | Configurable via `order`: `random` (default, reshuffled each cycle) or `sequential` (ascending case-insensitive filename order). Neither mode repeats a valid image until the entire collection has been traversed. |
| Transition | Direct change between artworks, without animation. |
| Presentation | Only the artwork: no title, artist, menus or visible controls during normal presentation. |
| Fit | Configurable via `fit`: `cover` (default, fills display with centered cropping), `contain` (preserves the complete image with centered black margins when necessary), or `auto` (selects cover or contain based on estimated crop). All preserve aspect ratio. |

### Playback Rules

- Support JPEG (.jpg, .jpeg) and PNG images; each valid file in the local collection is a playback item.
- Apply centered cover cropping by default; preserve the aspect ratio and do not add black bars in cover mode. In contain mode, scale and center the complete image within the display, with black margins as needed.
- `fit` is optional and defaults to `cover` for backward compatibility. Accept exactly `cover`, `contain` and `auto`; reject other values before initializing SDL.
- `auto_crop_limit_percent` defaults to 40 and accepts a finite number from 0 through 100, inclusive; reject non-numeric values, booleans, and out-of-range values before initializing SDL, even in manual modes. In auto mode, estimate the percentage of source texture area that cover would remove using the texture and logical output aspect ratios, before integer pixel rounding. Select cover if that percentage is at or below the limit, otherwise contain. Re-evaluate when the output changes, without reloading images; log the estimated crop, limit and selected fit once per new presentation.
- Valid images exceeding the maximum reported texture dimensions must be proportionally downscaled in memory before texture creation. Do not resize compatible images in this step, upscale to the texture limit, modify the original files or assume a fixed limit across hardware. Log the original and resulting dimensions.
- Discover images at startup. Restart to pick up directory or configuration changes; no hot reloading in the first release.
- Use a positive interval in seconds; reject invalid configuration with clear diagnostics. Allow values below 600 seconds for testing.
- `order` is optional and defaults to `random` for backward compatibility. Accept exactly the strings `random` and `sequential`; any other value is a configuration error. In sequential mode, break case-insensitive filename ties using lexicographic path order; sorting is alphabetical, not natural numeric order.
- With two or more valid images, also avoid repeating the previous cycle's last image as the next cycle's first image.
- With one valid image, keep it visible. If none are available, display black and log a diagnostic without consuming unnecessary resources; do not overlay messages on artwork.
- Esc exits during development; remote control and scheduling are not yet required.
- Loading diagnostics: console messages with timestamps, severity and available error details, without overlay text or persistent log files in V0.1. Log each confirmed presentation once per change. Persistent logging will be evaluated in a later release.

The effective resolution and HDMI orientation are verified on the device; no fixed resolution is assumed.

### Acceptance Criteria

| ID | Scenario | Expected Result |
|---|---|---|
| AC-G01 | Start with at least one valid image in the local directory. | An artwork fills the portrait display, with no interface elements or internet connection. |
| AC-G02 | Display an image with a different aspect ratio from the screen. | The image retains its proportions and fills the entire display with no added black bars; excess content is cropped centrally. |
| AC-G03 | Start with at least two valid images using the default configuration. | Each artwork stays visible for 600 seconds and changes automatically without animation. The interval is configurable; tests use a controlled clock and/or a short interval. |
| AC-G08 | Start with N distinct valid images and complete N presentations. | Each image appears exactly once per cycle. Random mode shuffles each cycle; sequential mode repeats alphabetical filename order. Invalid files are discarded. |
| AC-G11 | Configure sequential mode with distinct filenames, including uppercase letters; start two cycles. | Present valid files in ascending case-insensitive filename order, consistently between cycles. Skip invalid files, avoid reloading a sole image and reject unknown order values before initializing SDL. |
| AC-G09 | Complete two cycles with N ≥ 2. | The first image of the new cycle differs from the last image of the previous cycle. |
| AC-G10 | Configure a shorter interval (for example, 2 seconds). | The duration changes to the requested value at startup rather than remaining fixed at 600 seconds. |
| AC-G04 | Start with one valid image. | It remains visible without interruptions or a blank screen. |
| AC-G05 | An unreadable file exists among valid images. | Skip it and log the file path, failed operation, available cause and continuation with another image. Emit one warning per discarded file in the session; the gallery keeps showing valid images. |
| AC-G06 | No valid images are available. | Display black and a terminal or log diagnostic; no crash or hang. |
| AC-G07 | Exit the application during development. | Esc terminates the application and releases graphics resources. |
| AC-G12 | Select contain with an image whose aspect ratio differs from the portrait display, including rotated output. | The entire image remains visible and centered, without distortion; black margins fill unused space. Omitting fit preserves cover behavior; invalid fit values fail before SDL initialization. |
| AC-G13 | Present a valid JPEG/PNG exceeding the renderer's reported texture dimensions. | Downscale proportionally before creating the texture, log both sizes, preserve the original file and continue playback; images within limits are not resized by this step. Genuine backend/resource failures remain distinct from invalid files. |
| AC-G14 | Select auto fitting and present images whose aspect ratios yield crop percentages below, at and above the limit, including logical portrait rotation. | Select cover at or below the configured limit (default 40%) and contain above it. The decision depends on aspect ratio rather than image resolution; log each new presentation decision. Re-evaluate on output changes without reloading or changing playback order. Invalid limits fail before SDL initialization. |

Results and limitations are documented in [validation.md](validation.md).

## Constraints

- Current physical development hardware: Raspberry Pi 3B+, 1 GB RAM, HDMI monitor.
- Minimum design target: Raspberry Pi Zero 2 W (512 MB, quad-core Cortex-A53 at 1 GHz). Reuse the same code on more capable models. Zero 2 W compatibility awaits physical testing.
- Do not assume support for the original Pi Zero (different 32-bit ARM architecture), 4K displays or identical video/detection performance across models.
- Software development takes place on macOS; execution targets Raspberry Pi OS. Hardware tests are validated on the target device.
- Initial target environment: 64-bit Raspberry Pi OS with desktop. The dedicated profile will be validated separately.
- Mirror mode should accommodate inexpensive, standard USB webcams, preferably with native 1280×720 (HD) capture, without depending on advanced features or a particular vendor. The current webcam is a development device, not a minimum hardware requirement. Actual supported formats, frame rates and image quality vary by model; lower-resolution capture profiles must be considered when needed. Validate representative low-cost hardware before claiming compatibility.
- Automatic capture should prefer native HD at 15 FPS when eligible, then fall back to lower supported modes; retain a lightweight option for constrained hardware. The profile limit is a starting policy, not a certification of every device.
- Mirror mode uses horizontally flipped live video, not an optical mirror.
- Core functionality should not require an internet connection.
- Camera frames are processed locally; they are neither recorded nor transmitted in the MVP.

## Functional Requirements and Traceability

FR-01, FR-02 and the gallery-related portions of FR-07/FR-08 apply to V0.1; FR-03–06 and FR-09 apply to later releases.

| ID | Requirement | Proposed Acceptance Criterion |
|---|---|---|
| FR-01 | Local JPEG/PNG image gallery. | Display only the artwork in fullscreen portrait mode, without text or visible UI during normal presentation. Use configurable cover, contain or auto fit without distortion. See AC-G01, AC-G02, AC-G04, AC-G12 and AC-G14. |
| FR-02 | Automatic playback with configurable random (default) or sequential order, without repeats within a cycle; configurable interval defaulting to 600 s and direct transitions. | Show each artwork once per cycle, start a new cycle at the end and allow playback order and duration to be configured. See AC-G03, AC-G08, AC-G09, AC-G10 and AC-G11. |
| FR-03 | Live webcam view. | Motion is visible on screen, and raising the right hand appears on the right side of the screen, as in a mirror. |
| FR-04 | Proximity detection. | A person facing the camera and approaching the calibrated threshold activates mirror mode; a clearly distant person does not. |
| FR-05 | Return to gallery. | Return to the gallery when the proximity condition is absent for a configurable interval (suggested: 4 s). |
| FR-06 | Stable mode switching. | Movement around the threshold does not cause rapid switching; use different entry/exit thresholds and temporal confirmation. |
| FR-07 | Basic failure handling. | In the first release, invalid files do not stop the gallery; log the path and available cause. See AC-G05, AC-G06 and AC-G13. In the camera release, the gallery continues if the camera is unavailable. |
| FR-08 | Exit during development. | Pressing Esc closes the application and releases the display and, in later releases, the camera if active. See AC-G07. |
| FR-09 | Dedicated device startup (later phase). | Once configured and rebooted, the device starts the application without intervention or a conventional desktop; a recovery procedure is available. |

## Non-Functional Requirements and Pending Validation

| ID | Requirement | Validation |
|---|---|---|
| NFR-01 | Suitable performance on limited hardware. | Validate the gallery first on Pi 3B+ and, when available, Zero 2 W. Measure RAM (RSS and available memory), CPU load while idle and changing images, transition times and swap. Do not preload the entire collection or depend on a full desktop in the lightweight profile. Video processing, FPS and latency will be measured separately in later phases. |
| NFR-05 | Portability across compatible ARM Raspberry Pi models, from Zero 2 W to more capable devices. | The same code and functional gallery requirements must work across verified OS/backend combinations, without model-specific business logic. Favor lightweight environments and repository-packaged dependencies; allow configuration and graphical output to be adapted. Record versions, memory and evidence for each combination. Zero 2 W is a target, not verified compatibility. |
| NFR-02 | Privacy. | Verify that the MVP contains no camera recording or transmission functionality. Indicate when the camera is active. |
| NFR-03 | Maintainability. | Test hardware-independent logic, separate responsibilities and document important decisions. |
| NFR-04 | Recovery. | Allow the application to be stopped/restarted and the desktop restored during development. |

## Out of MVP Scope

- Identity recognition, video recording and surveillance.
- Generative AI, advanced filters and gesture recognition.
- Web dashboard, server-based image synchronization or museum APIs.
- Physical distance sensor (a future alternative if camera-based detection is insufficiently accurate).
- Final enclosure design, physical finish and publication.

## Pending Decisions

### First Release — Gallery

- Native resolution and physical orientation of the monitor; verify under KMSDRM.
- Continuous operation versus scheduled shutdown: not required yet; defer the decision.

### Later Releases — Not Blocking the Gallery

- USB camera models, supported formats, actual resolutions and frame rates; validate a representative inexpensive UVC/HD webcam when available and determine the minimum acceptable video profile.
- Distance thresholds for entering mirror mode and returning to the gallery.
- Device location and lighting.
- Future interactive mirror settings: allow the user to inspect supported camera resolutions, select an eligible mode manually and compare live previews using a mouse or touchscreen. Automatic selection remains available. Design the settings UI, mode change/recovery behavior, and persistence in a later release; no touch hardware or UI is required by the current gallery or isolated capture adapter.

Requirement changes are recorded in the revision history and reflected in related architecture, tasks and tests.

## Revision History

| Revision | Change |
|---|---|
| 1 | V0.1 scope: local portrait gallery, cover fit, configurable interval, non-repeating cycles and basic failure handling. |
| 2 | Zero 2 W minimum design profile and portability/performance requirements. |
| 3 | Console diagnostics for loading, error cause and file path; no persistent logs. |
| 4 | Configurable random/sequential order, AC-G11 and logging of each confirmed presentation. |
| 5 | Configurable cover/contain fit (AC-G12) and hardware-aware proportional texture-limit downscaling (AC-G13). |
| 6 | Adaptive image fitting (AC-G14): optional auto mode and configurable estimated cover crop limit, default 40%. |
| 7 | Future mirror-mode compatibility with inexpensive standard USB webcams, preferably HD, with capability-based capture profiles and representative hardware validation. |
| 8 | HD-first automatic camera mode selection with lightweight fallback/profile; future manual resolution selection and mouse/touch mirror settings. |
