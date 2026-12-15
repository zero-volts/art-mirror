# Architecture — V0.1

Local, single-process application optimized for image presentation on Raspberry Pi. Playback logic, composition and the graphical adapter are separated. Mirror mode belongs to the future architecture and has not yet been implemented.

Status, results and pending work: [tasks](tasks.md) and [validation](validation.md).

### Stack and Environments

- Python 3 (compatible with 3.9.6 on Mac and 3.13.5 on Pi); the core uses the standard library.
- PySDL2 0.9.17 + SDL2_image for JPEG/PNG decoding, textures, cropping, rendering and events. Verified native versions are recorded in validation.md.
- JSON configuration. Unit tests use unittest (standard library).
- On Mac, .venv with PySDL2 and pysdl2-dll; on Pi, system Python and APT packages. Do not transfer binaries or virtual environments. Set SDL_VIDEODRIVER in the environment to select the backend; do not make domain logic depend on the OS or device model.
- Development profile: a portrait window on Mac and Wayland fullscreen on Pi. Dedicated profile: KMSDRM; feasibility verified on Pi 3B+ with HDMI, but final Lite deployment is not yet verified.

### Architectural Style: Modular, Ports and Adapters

A single process, with one thread for SDL video and gallery orchestration. Do not introduce a DI container, event buses, microservices, a database, threads, OpenCV or dynamic plugins in V0.1. The Renderer port isolates the graphics implementation; the remaining modules do not require additional interfaces.

```mermaid
flowchart TD
  MAIN["__main__: composition"] --> APP["Application"]
  MAIN --> CFG["Config"]
  MAIN --> CAT["Catalog"]
  CFG --> APP
  CAT --> APP
  APP --> GAL["Gallery: pure selection"]
  APP --> PORT["Renderer: Protocol"]
  APP --> CLOCK["Injectable monotonic clock"]
  SDL["SDLRenderer"] -. implements .-> PORT
  FAKE["FakeRenderer (tests only)"] -. implements .-> PORT
  SDL --> GEO["Geometry: image fitting, texture bounds and rotation"]
  SDL --> LIB["SDL2 + SDL2_image"]
  LIB --> HDMI["Graphics output"]
  MAIN --> SDL
```

Dependency direction matters: app.py knows the contract, not PySDL2; the adapter depends on the contract and geometry. __main__.py is the composition root connecting implementations. Gallery has no knowledge of windows, decoded files, time or SDL. Timing and error handling belong to Application. Tests can import the core without installing SDL.

### Implemented Structure

```text
art-mirror/
├── config.json
├── images/
├── src/
│   └── art_mirror/
│       ├── __init__.py
│       ├── __main__.py
│       ├── app.py
│       ├── config.py
│       ├── catalog.py
│       ├── gallery.py
│       ├── geometry.py
│       ├── renderer.py
│       └── renderers/
│           ├── __init__.py
│           └── sdl_renderer.py
├── tests/
│   ├── test_config.py
│   ├── test_catalog.py
│   ├── test_gallery.py
│   ├── test_geometry.py
│   ├── test_app.py
│   ├── test_sdl_renderer.py
│   └── test_main.py
├── examples/
│   ├── 01-pysdl2/
│   ├── 02-sdl-renderer/
│   └── 03-gallery/
└── docs/
```

| Module | Responsibility |
|---|---|
| config.py | Immutable Config; JSON loading and validation, relative path resolution. Report clear errors before opening SDL if configuration is invalid. |
| catalog.py | discover_images(directory): sorted absolute paths of top-level regular JPEG/PNG files, without decoding. Case-insensitive extensions; no recursion or symlink following. |
| gallery.py | Gallery class with configurable random/sequential selection and non-repeating cycles, session-wide invalid image exclusion and explicit confirmation of the last presented image. Depends on injectable random.Random; no SDL or clock. |
| geometry.py | Centered cover/contain fitting, adaptive fit selection, bounded texture dimensions and logical/physical rotation through pure functions. |
| renderer.py | Renderer port, event type and domain-specific errors, without importing SDL. |
| renderers/sdl_renderer.py | Only concrete adapter; initialization, textures, images/black screen, event-driven redraw, exit and cleanup. Does not select images or intervals. |
| app.py | Coordinate the gallery and port, timing, errors, logging, events and cleanup. Injectable monotonic clock. |
| __main__.py | Parse CLI options, create configuration, catalog, gallery and SDLRenderer; start Application. |

The V0.1 design is integrated into the code (T03.7/T03.8). Basic operation has been verified on Raspberry Pi 3B+; physical KMSDRM rotation validation and T04 production tests remain pending. No second concrete implementation will be added until a specific need arises.

### Implemented Contract: Renderer

```python
from enum import Enum
from pathlib import Path
from typing import Protocol


class RendererEvent(Enum):
    NONE = "none"
    QUIT = "quit"


class InvalidImageError(Exception):
    """An unavailable, corrupt or unsupported image file."""


class RendererError(Exception):
    """A graphics backend or resource failure."""


class Renderer(Protocol):
    def initialize(self) -> None: ...
    def present_image(self, path: Path) -> None: ...
    def present_black(self) -> None: ...
    def wait_event(self, timeout_ms: int) -> RendererEvent: ...
    def shutdown(self) -> None: ...
```

- **initialize:** prepare resources according to technical options supplied to the adapter constructor. Do not repeat initialization in the loop. Raise RendererError on failure.
- **present_image:** success means SDL accepted the operation and presentation completed without a detected error; it does not confirm physical display output. Retain the previous texture while loading a new one; do not clear the artwork if an image file failure is identified.
- **Errors:** InvalidImageError allows Application to exclude a path and try another one; RendererError terminates execution with diagnostics and cleanup. To avoid confusing texture/resource failures with invalid images, separate loading/decoding from texture creation. Treat ambiguous SDL errors conservatively as backend failures; preserve the available cause, failed operation and path in the exception. SDLRenderer must capture the native SDL/SDL_image error immediately after failure, before releasing resources that could overwrite it. Keep the diagnosis undetermined when SDL does not provide a precise cause. Do not expose SDL_Texture, SDL_Rect, SDL-specific exceptions or surfaces as domain types.
- **present_black:** clear and present only black when no images are available, without a UI or visual message. Release the previous texture when applicable.
- **wait_event:** wait at most timeout_ms (a non-negative integer), process exposure/resizing and redraw only when necessary; Esc and window closure produce QUIT. Return NONE when the wait interval ends without an exit event. Application retains timer control.
- **shutdown:** idempotent, including after partial initialization; release the texture, renderer, window and owned subsystems, and restore the cursor. Application calls it from finally and logs any cleanup RendererError separately.
- Do not include capture, video frames or person detection in this initial contract. Video support will be designed separately.

### Implemented SDLRenderer Adapter (T03.6)

- Constructor `SDLRenderer(fullscreen=True, rotation=0, fit="cover", auto_crop_limit_percent=40)`; resizable 450×800 development window, fullscreen desktop on the device. Reuse driver selection verified in T02: SDL_CreateRenderer(window, -1, 0). SDL may select software rendering if acceleration is unavailable; log the actual backend/flag at INFO rather than assuming GPU acceleration. Select through SDL_VIDEODRIVER in the environment.
- Defer SDL imports until initialize; modules and tests can be imported using system Python. Use SDL_InitSubSystem(SDL_INIT_VIDEO) and IMG_Init with JPG/PNG (check both flags and clean up even if only one is initialized); a single SDL_image session within this process.
- Use IMG_Load to decode to a CPU surface. Before SDL_CreateTextureFromSurface, compare both dimensions against SDL_RendererInfo.max_texture_width/max_texture_height (zero means no reported bound). Downscale only when needed, using bounded_texture_size and SDL_BlitScaled; keep original files unchanged and log original/result dimensions. Indexed or color-key surfaces are converted to RGBA32 as necessary; copy alpha without blending into the new surface. Release temporary/decoded surfaces on success or failure. The renderer retains only the current texture and a new one during an image change. Destroy the previous texture only after drawing the new one; if drawing fails, destroy the new texture and propagate RendererError. Do not preload the collection.
- Any error during texture creation, geometry queries or drawing is propagated as RendererError. When IMG_Load fails, capture SDL_GetError immediately (IMG_GetError is an alias); recognize explicit format/corruption diagnostics and confirm file access errors. An unknown or generic message or a resource failure is a RendererError: stop execution rather than discard a potentially valid image. SDL_image does not provide a structured classification code; the diagnostic list must be verified across versions/platforms, especially with different PNG/JPEG decoders. Not all corruption is guaranteed to produce an unambiguous diagnosis.
- `_draw` queries effective texture and output dimensions; for cover, use cover_rect with logical_size and SDL_RenderCopy to the full destination for 0°. For contain, use the entire source texture and contain_rect for a centered destination, leaving black margins as needed. In auto mode, use adaptive_fit with the current texture dimensions, the logical output dimensions and the configured crop limit to select one of those two paths. Recompute on redraw/resize without reading the file again or changing Gallery; log the estimated crop, limit and selected fit only after successful initial presentation, not on redraw. The estimate uses the actual texture ratio after optional texture-limit downscaling, before integer crop rounding. It does not analyze image content. For 90/270, use SDL_RenderCopyExF with SDL_FRect, default center and no flip; rotate the destination without an additional rotation buffer. Texture-bound downscaling is separate from presentation fit. T03.7 validates orientation at initialization and recalculates it when drawing textures to avoid reapplying rotation if the output changes to portrait. Allow 90/270 only in landscape fullscreen; reject square output, landscape fullscreen without rotation and rotation requested for already-portrait output. The development window resizes freely without rotation. Clear to black before drawing, also useful for transparent PNGs. SDL_RenderPresent returns void in SDL2, so only preceding operations and return without a detected error can be verified.
- `wait_event` clears the SDL error before SDL_WaitEventTimeout to distinguish a normal timeout (0 with no message) from failure (0 with diagnostics). Esc, SDL_QUIT and window closure return QUIT; exposure, resizing/restoration and render target resets redraw only the existing texture (or black). A device reset is reported as RendererError, with no attempt to rebuild textures in V0.1. All these operations run on the main thread.
- Idempotent shutdown releases the texture, renderer, window, codecs and owned video subsystem; restores the previous cursor state in fullscreen, even if it was already hidden. Failure to restore it does not prevent remaining cleanup and is propagated. If initial INIT fails, do not use video or create a window.
- Unit tests mock SDL; native tests use dummy, Cocoa/Metal and Raspberry Pi 3B+. See [validation](validation.md) for results and limitations. Integrated dedicated mode and Zero 2 W remain pending.

### Implemented Configuration and CLI

```json
{
  "images_directory": "images",
  "interval_seconds": 600,
  "order": "random",
  "fit": "cover",
  "auto_crop_limit_percent": 40
}
```

- `Config` is an immutable dataclass, and `load_config(path)` is a function; there is no manager class or dependency on Catalog. `ConfigError` communicates invalid files/values. Additional fields are unused in V0.1; the directory's existence is not checked until Catalog runs.
- Resolve relative paths against the directory containing config.json, not the working directory. Allow absolute paths. If no interval is provided, use 600. If images_directory is omitted, use images next to the file; reject an empty string or a value of the wrong type. An explicitly specified missing or malformed configuration file must fail with diagnostics.
- order is an optional string, exactly random or sequential; default to random for backward compatibility. Unknown values raise ConfigError; the composition root passes the validated value to Gallery without making Gallery depend on Config.
- fit is an optional string, exactly cover, contain or auto; default to cover for backward compatibility. auto_crop_limit_percent is optional and defaults to 40; accept finite numeric values in the inclusive range 0–100, excluding booleans. Invalid values raise ConfigError before renderer initialization regardless of fit; the composition root passes both validated values to SDLRenderer. Catalog, Gallery, Application and the Renderer port do not need to know the selected fit.
- The interval is a positive, finite JSON number in seconds (accept 2.5; reject bool, strings, zero, negatives, NaN and infinity). No additional functionality or hot reloading.
- An empty directory or one without supported formats causes a black screen and diagnostic. If it is missing or inaccessible, treat the catalog as unavailable and report it. Do not confuse configuration errors with individual invalid files.
- Implemented execution options, separate from product preferences: `--config PATH` (default: config.json in the working directory), `--windowed` for development at 450×800, `--rotation {0,90,270}` to specify required physical rotation. Fullscreen by default. Apply zero rotation for effective portrait output; if the backend reports landscape, require explicit rotation for portrait mode rather than assuming mounting direction or applying double rotation. Reject incompatible combinations with diagnostics instead of ignoring rotation requests. Do not force a 1080p HDMI mode.
- Initial launch without installing the project as a package: `PYTHONPATH=src python3 -m art_mirror --config config.json --windowed`. On Pi, SDL_VIDEODRIVER selects Wayland/KMSDRM according to the session. Do not copy .venv from Mac.

### Implemented Catalog

- `discover_images(directory: Path) -> list[Path]` uses `os.scandir` to traverse only the directory entries and leverage their metadata; returns absolute paths sorted by name (not the final presentation order).
- Only regular files with .jpg/.jpeg/.png extensions (case-insensitive); does not read pixels or validate content, and does not traverse subdirectories. File symlinks are not followed, to avoid duplicate aliases and paths outside the collection. Revisit this policy if collections with symlinks are needed later.
- A readable empty directory or one without supported extensions returns []; a missing directory, non-directory or access/traversal error raises `CatalogError` with message and cause. The composition root logs CatalogError and creates an empty Gallery so Application displays black; Application does not depend on Catalog.
- Paths are candidates even if their contents are corrupt; only Renderer can confirm whether an image decodes. Gallery determines order and exclusion after failed attempts. Catalog does not depend on Config, SDL, randomness or application logging.
- T03.2 verified this logic with temporary directories and real fixtures on Mac, integrated with `load_config` without importing SDL.

### Implemented Selection (Gallery) and Timing

Gallery contract (T03.3, implemented without SDL or a clock):

| Operation | Result |
|---|---|
| Gallery(paths, *, rng=None) | Accepts an iterable of paths; deduplicates by Path equality while preserving initial order, without modifying the input collection. Uses its own RNG or injected random.Random. |
| next_candidate() | Returns a pending path without marking it as presented; returns the same path until confirmed. Returns None when all candidates have failed, the collection is empty, or only the current artwork remains. |
| mark_presented(path) | Confirms only the pending path and updates current. |
| mark_invalid(path) | Excludes only the pending path for the rest of the session and preserves current. Invalidating/confirming a different path or doing so with no pending path raises ValueError. |
| current | Last confirmed image, or None. If next_candidate() and current are both None, Application must display black; if current exists, keep the artwork without reloading. |

Internally, an ordered dictionary stores unique available paths (direct removal of invalid paths); a remaining list is shuffled each cycle in random mode or reversed from ascending order to use pop() in sequential mode. There is also a pending path and the current artwork. In random mode, if the next item equals current and alternatives remain, swap it with another randomly selected position. In sequential mode, first and last are automatically distinct when several valid images remain. This rule also applies after a failure at the beginning of a cycle, avoiding accidental repetition of the previous artwork. Memory contains paths, not pixels; Gallery has no image I/O, config, timer, graphical state or logging logic. Application connects Renderer outcomes to mark_presented/mark_invalid from T03.5 onward.

- Catalog discovers paths once per startup; Gallery shuffles a copy with random.Random or traverses case-insensitive alphabetical order (depending on order) and selects candidates without replacement. It retains available paths, remaining paths in the cycle and the last presented path. A candidate is marked as presented only when Renderer confirms success; failed candidates are removed for the rest of the session. At the end of a cycle, shuffle the available paths (random) or restart from the first valid path in ascending order (sequential); avoid repeating the last presented path if alternatives exist.
- When only the current artwork remains, keep it without reloading or resetting textures every 600 s. If no valid path exists, present black once, log diagnostics and continue processing exit events. If an image fails, try another while preserving the previous artwork; never retry invalid images indefinitely.
- Application immediately starts by showing a valid image. Set deadline = monotonic() + interval_seconds *after* successful presentation. Do not change before the deadline. After a change involving failed attempts, use the interval of the artwork actually presented, not the attempted image.
- The loop waits for events with a bounded timeout (maximum 250 ms, shorter near the deadline), using SDL_WaitEventTimeout in the adapter. If there is no change because only one image or black remains, wait for events without decoding, rescaling or redrawing in every iteration. Do not use sleep(600), busy loops or continuous 60 FPS rendering. Use a controllable clock and fake renderer in tests to avoid real waits.
- `Application(gallery, renderer, interval_seconds, *, clock=time.monotonic)` receives the interval already validated by Config and explicit dependencies. It does not load config, discover files or select the backend. Composition has lived in __main__.py since T03.7, using argparse and one-time basic logging setup, without importing native SDL until initialize. ConfigError returns 1 and stops before building the renderer; argparse returns 2 for invalid usage. Application's exit code is propagated (0/1/130); KeyboardInterrupt during composition returns 130.
- `run() -> int` returns 0 on QUIT, 1 on RendererError (including cleanup failure following normal exit), and 130 on KeyboardInterrupt for development over SSH. In every case it invokes shutdown from finally, even if initialize fails; other programming errors propagate after cleanup is attempted.
- `_show_next()` returns the next deadline after success or None when no changes are possible; if current exists, keep the image; if none exists, present black once. `_wait_timeout_ms()` bounds the value before converting to milliseconds and rounds up to avoid fractional-millisecond polling. QUIT takes priority over an image change whose deadline has already elapsed.
- FakeRenderer and the injected clock enable tests without graphics. SDLRenderer performs native waiting and event mapping.

### Diagnostics and Logging (FR-07/AC-G05 Extension)

- Use only standard-library `logging`; module loggers (`logging.getLogger(__name__)`). Do not create a LoggerManager or external dependency.
- Configure a console handler (stderr, INFO by default) once in `__main__.py`, with timestamp, level, module and message. Modules do not configure their own handlers. Logs are visible over SSH; do not write persistent files in V0.1 or overlay text on artwork.
- **SDLRenderer:** if opening or decoding fails, communicate the SDL/SDL_image cause through `InvalidImageError` when an image file failure is identified; include operation, path and available native message. For backend or resource failures, raise `RendererError` with context. If the cause is ambiguous, do not falsely attribute it to a corrupt file.
- **Application:** handle image exceptions, emit one WARNING per discarded path (full path, operation and available cause), invoke `gallery.mark_invalid(path)`, preserve the current image and continue. Backend failures are reported as ERROR with their cause and terminate cleanly; do not discard artwork because of a graphics system failure. Log startup, the absence of valid images and every confirmed presentation (INFO with full path) once per change, not on exposure or each wait iteration. The backend logs initialization, physical resolution and rotation; composition logs an unavailable catalog and the number of paths/interval/order.
- **Gallery:** keeps its contract independent of logging and the filesystem. It does not attempt to read images or know the technical cause of failure; do not change mark_invalid or duplicate warnings in Gallery.
- Illustrative example, not observed output: `2026-12-15 12:00:00 WARNING art_mirror.app: Image skipped: /home/user/images/picture.jpg | IMG_Load: Unsupported image format`.
- T03.5 uses FakeRenderer throwing InvalidImageError with a known cause and `unittest.assertLogs` to verify WARNING with path and cause, without repeating it after exclusion; it verifies continued playback and a distinct ERROR for graphics failures. T03.6 verified native errors with corrupt/missing files on Mac dummy; repeating on Pi remains pending. T03.7 configures console output at CLI startup with timestamp, level, module and message.
- T14 may evaluate optional file output (e.g., rotation and limited retention), the systemd journal and storage limits, subject to approval. Do not create log files or persistent configuration now.

### Implemented Geometry: Cover and Physical Orientation

`geometry.py` contains pure functions independent of SDL, renderer, configuration and files. They use two small NamedTuple types so x, y, width and height are accessible by name and can be compared as tuples in tests.

| Function | Result |
|---|---|
| cover_rect(width, height, target_width, target_height) | SourceRect in integer pixels; centered source crop with an aspect ratio approximating the destination, maximizing area without intermediate surfaces. |
| cover_crop_percent(width, height, target_width, target_height) | Estimated source area percentage lost with cover: 100 × abs(a − b) / max(a, b), where a = width × target_height and b = height × target_width. |
| adaptive_fit(width, height, target_width, target_height, crop_limit_percent=40) | Return cover if the estimated crop is within the inclusive limit, otherwise contain; also return the percentage for diagnostics. |
| fit_size(width, height, max_width, max_height) | Proportionally fit the complete image within positive bounds, including upscaling for presentation. |
| bounded_texture_size(width, height, max_width, max_height) | Downscale only when necessary to stay within reported texture limits (zero means unspecified). |
| contain_rect(width, height, output_width, output_height, rotation=0) | Center the complete image inside the logical output, accounting for rotation. |
| logical_size(output_width, output_height, rotation=0) | Content dimensions before rotation. 0 preserves W×H; 90/270 swap H×W. |
| destination_rect(output_width, output_height, rotation=0) | DestinationRect centered in the physical area before rotation, using floating-point x/y offsets (allows half-pixel offsets when width and height have different parity). |

- Positive integer dimensions (excluding bool); only 0, 90 and 270 degree rotations. The portrait orientation requirement belongs to the adapter/composition, not these pure functions.
- Cover uses cross multiplication and integer division as in the accepted spike. Round down and clamp to a minimum of 1 pixel, with the center displaced by at most half a pixel through quantization. Source cropping preserves the aspect ratio at pixel-level precision; extreme ratios may inevitably introduce discrete error as dimensions approach 1 pixel. Do not deliberately stretch images or create a large scaling buffer.
- T02 confirmed Wayland 900×1600 and KMSDRM 1600×900. With a 1600×900 image, both profiles use a logical 900×1600 area and SourceRect(547,0,506,900). Wayland (0°) uses DestinationRect(0,0,900,1600). KMSDRM (90° or 270°) uses DestinationRect(350,-350,900,1600); the pre-rotation origin and height are intentional. Rotating around the rectangle's center makes it fill 1600×900.
- T03.7 uses SDL_RenderCopyExF (SDL2 since 2.0.10), source SDL_Rect, destination SDL_FRect and the default center; clockwise angle 90/270 according to mounting. Subpixel destination precision prevents losing a half pixel with odd dimensions. Pass a source texture without an additional full rotation buffer when possible. Unit tests verify rotated geometric corners and mocked native calls; the real SDL dummy test samples pixels before presentation and confirms opposite rotations and non-black samples, **not actual KMSDRM/HDMI output**. Visually test AC-G01/02 in T03.6/T03.7 and choose rotation direction when physical mounting is known. If the OS already provides portrait output, do not rotate twice.

### Resources

- Retain only the current texture plus the new one during a change; free decoding/scaling surfaces as soon as no longer needed and release the previous texture after success. Large images still decode to a full CPU surface, and conversion/scaling can require temporary additional memory; texture-limit downscaling therefore does not bound total decode memory. Never preload the collection. An original 6000×4000 photo at 4 bytes per pixel may occupy ~91.6 MiB before accounting for copies and backend-specific overhead; measure large-image cases before setting limits or normalization.
- Minimum hardware target: Zero 2 W (512 MB), pending physical validation. KMSDRM has been tested on Pi 3B+ with the desktop stopped; OS Lite, system memory, final permissions and extended stability remain pending. Validate NFR-01/NFR-05 with evidence in T04/T13 rather than extrapolating RSS.

### Testing and Traceability

| Requirements | Planned Tests |
|---|---|
| AC-G01, AC-G02 | Unit geometry tests and visual JPEG/PNG fullscreen portrait tests, including Wayland and KMSDRM rotation. |
| AC-G03, AC-G10 | Fake clock before and after deadline; default 600-second and configurable interval. |
| AC-G04, AC-G08, AC-G09, AC-G11 | Single image with no reloads, complete cycles and repeat-free cycle boundaries, injected RNG. |
| AC-G05, AC-G06 | Simulated and real invalid files; assertLogs checks path, operation, cause and one warning per exclusion; empty catalog, distinct renderer failure and ability to exit. |
| AC-G07 | Simulated QUIT, physical Esc during development and cleanup on success/error/KeyboardInterrupt. |
| AC-G12 | Config validation, complete-source contain geometry and centering at 0/90/270; native dummy pixel checks for black margins; visual Pi validation. |
| AC-G13 | Texture size calculations, simulated SDL bounds, failure cleanup, native oversized JPEG/PNG and indexed transparency checks, and physical Pi presentation without altering source files. |
| AC-G14 | Auto fit crop estimate independent of resolution, boundary/invalid configuration tests, log once per presentation, selection after resize and logical rotation, native dummy pixel readback and pending physical verification. |
| NFR-01, NFR-05 | Stable/peak RSS, available RAM, swap and CPU during idle/change; tests with at least 50 changes and 30 minutes at the real interval (extend duration if needed to detect leaks). Record compatibility per device. |

Run unit tests without a graphical environment using `PYTHONPATH=src python3 -m unittest discover -s tests -v`. Keep subsequent graphics tests separate from unit tests. T02 provides technical feasibility evidence, not a substitute for product testing.

## Future Architecture (Later Releases)

```mermaid
flowchart TD
  CAM[USB Webcam] --> CAP[Frame Capture]
  CAP --> DET[Proximity Detector]
  DET --> STATE[Mode Controller]
  IMG[Images Directory] --> GAL[Gallery]
  GAL --> OUT[Renderer]
  CAP --> OUT
  STATE --> OUT
  CONF[Configuration] --> STATE
  OUT --> HDMI[HDMI Monitor]
```

## Proposed Responsibilities

| Component | Responsibility | Implementation Candidate |
|---|---|---|
| Configuration | Intervals, thresholds, device and visual parameters. | Python + JSON; new parameters per release. |
| Gallery | Discover images, select the next image and request presentation. | Standard Python; independent of renderer. |
| Capture | Retrieve the latest webcam frame and manage availability. | OpenCV + V4L2. |
| Proximity | Translate presence signals into a proximity estimate. | OpenCV, initially Haar Cascade. |
| Controller | Select GALLERY or MIRROR, with hysteresis and timing. | Pure Python logic, testable with unit tests. |
| Renderer | Draw images or video without aspect-ratio distortion. | PySDL2/SDL2 for V0.1; video to be decided. |
| Application | Coordinate the loop, events, diagnostics and resource cleanup. | Python. |

## Preliminary State Machine

```mermaid
stateDiagram-v2
  [*] --> GALLERY
  GALLERY --> MIRROR: Proximity confirmed
  MIRROR --> GALLERY: Sustained absence or camera failure
```

Switching logic will not depend directly on OpenCV. It should accept signals and time as inputs, allowing tests without a camera, monitor or real waits.

## Development and Target Runtime

- Mac: develop and version source code, run unit tests and, where compatible, local graphics experiments.
- Raspberry Pi OS: target environment for physical tests and continuous execution. V4L2, HDMI, KMS/DRM and performance are device-specific.
- Avoid platform dependencies in the state controller and gallery logic. Graphics and camera adapters may differ on Mac and Linux without changing the logic.
- Separate Python dependencies and environments for each platform; transfer code, configuration and images, not binaries or virtual environments.
- Manual deployment through SCP/rsync or version-controlled source; automation later.

## Development Versus Dedicated Deployment

- T02 verified desktop fullscreen and direct KMSDRM output with reversible desktop recovery; portrait orientation and total memory savings without the desktop must be verified in the product.
- Alternative if direct output fails: a minimal dedicated graphical session without a full desktop.
- Final deployment validation, permissions, stability and automatic startup are later tasks.
- Automatic startup through systemd will be a separate task, with rollback.
- Keep detection resolution below capture resolution; measure before deciding whether threads or a different backend are needed.

## Limitations and Assumptions

- Face width in an image only estimates distance; it depends on the lens, orientation and person. It is not a centimeter measurement. Calibrate it; if insufficient, evaluate a ToF sensor.
- A 4:3 webcam on a wider monitor may show side bars. Do not distort the image.
- Renderer and detection must not write camera frames to disk.
- Video FPS and latency have not been measured; resource usage evidence is available for the gallery spike, not the final product.
- Keep the proposed structure modular; do not create layers or interfaces without a demonstrable reason.

## References

- Raspberry Pi OS: https://www.raspberrypi.com/documentation/computers/os.html
- Zero 2 W (official specifications): https://www.raspberrypi.com/products/raspberry-pi-zero-2-w/
- Zero 2 W and Pygame/KMSDRM (Bookworm-specific experiences, not guaranteed): https://forums.raspberrypi.com/viewtopic.php?t=352136&start=25 and https://forums.raspberrypi.com/viewtopic.php?t=367519
- Pygame packaged for Debian ARM64: https://packages.debian.org/search?arch=arm64&keywords=python3-pygame
- UVC camera support (Raspberry Pi forum): https://forums.raspberrypi.com/viewtopic.php?t=306014
- OpenCV performance experience on Pi 3 (forum; not a benchmark of this project): https://forums.raspberrypi.com/viewtopic.php?t=339992
- SDL2 backends: https://wiki.libsdl.org/SDL2/FAQUsingSDL
- Pygame without X11 experiences (forum; results depend on versions): https://forums.raspberrypi.com/viewtopic.php?t=352136

- Pygame (images, formats and scaling): https://www.pygame.org/docs/ref/image.html, https://www.pygame.org/docs/ref/transform.html
- Pygame (display and resolution): https://www.pygame.org/docs/ref/display.html
- Historical example of fullscreen presentation on Raspberry Pi (forum, not a recipe for current versions): https://forums.raspberrypi.com/viewtopic.php?t=121796

- PySDL2: https://pysdl2.readthedocs.io/en/latest/modules/sdl2.html
- T02 spike: [procedure and criteria](../examples/01-pysdl2/README.md).
- SDL_RenderCopyExF (floating-point rotation): https://wiki.libsdl.org/SDL2/SDL_RenderCopyExF
- Raspberry Pi forum, KMS/SDL2 rotation (different experience; does not replace Pi 3B+ testing): https://forums.raspberrypi.com/viewtopic.php?t=381884

- SDL_image: https://wiki.libsdl.org/SDL2_image/IMG_Load, https://wiki.libsdl.org/SDL2_image/IMG_Init, https://wiki.libsdl.org/SDL2_image/IMG_Quit
- SDL2: https://wiki.libsdl.org/SDL2/SDL_CreateRenderer, https://wiki.libsdl.org/SDL2/SDL_WaitEventTimeout, https://wiki.libsdl.org/SDL2/SDL_RenderPresent, https://wiki.libsdl.org/SDL2/SDL_ShowCursor
- Raspberry Pi forum (KMSDRM on Bookworm Lite discussion): https://forums.raspberrypi.com/viewtopic.php?t=383423

- Raspberry Pi forum, SDL2 application rotation under KMSDRM (Pi 5, different context, not a test of this project): https://forums.raspberrypi.com/viewtopic.php?t=360561
- SDL2 pixel readback (example diagnostics only, slow and not used in production): https://wiki.libsdl.org/SDL2/SDL_RenderReadPixels
- T03.7 execution and verification guide: [gallery example](../examples/03-gallery/README.md).

- SDL2 texture capabilities and scaling (T04.1): https://wiki.libsdl.org/SDL2/SDL_RendererInfo, https://wiki.libsdl.org/SDL2/SDL_BlitScaled, https://wiki.libsdl.org/SDL2/SDL_SetSurfaceBlendMode
