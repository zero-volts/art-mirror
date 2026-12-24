# Architecture — V0.1

Local, single-process application optimized for image presentation on Raspberry Pi. Playback logic, composition and the graphical adapter are separated. SDL3 provides manual mirror, simulated presence and real camera-driven gallery/mirror compositions, tested on Raspberry Pi 3B+. Core dedicated systemd service scenarios and digital mat appearance are owner-confirmed. Proximity accuracy, extended stability, full deployment acceptance, mat resource impact and minimum-hardware testing remain open.

Status, results and pending work: [tasks](tasks.md) and [validation](validation.md).

### Stack and Environments

- Python 3 (compatible with 3.9.6 on Mac and 3.13.5 on Pi); the core uses the standard library.
- PySDL2 0.9.17 + SDL2_image remains the gallery baseline. The opt-in SDL3Renderer uses ctypes with native SDL3/SDL3_image 3.2 APIs for the same port (T06.3, Raspberry Pi gallery benchmarks passed; remaining physical and recovery checks tracked separately). Verified native versions are recorded in validation.md.
- JSON configuration. Unit tests use unittest (standard library).
- On Mac, .venv with PySDL2 and pysdl2-dll for the SDL2 baseline and native Homebrew SDL3 libraries for SDL3; on Pi, system Python and APT packages. Do not transfer binaries or virtual environments. Set SDL_VIDEODRIVER in the environment to select the backend; do not make domain logic depend on the OS or device model.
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
  SDL["SDLRenderer (SDL2)"] -. implements .-> PORT
  SDL3["SDL3Renderer (SDL3)"] -. implements .-> PORT
  FAKE["FakeRenderer (tests only)"] -. implements .-> PORT
  SDL --> GEO["Geometry: image fitting, texture bounds and rotation"]
  SDL --> LIB["SDL2 + SDL2_image"]
  LIB --> HDMI["Graphics output"]
  SDL3 --> GEO
  SDL3 --> LIB3["SDL3 + SDL3_image"]
  LIB3 --> HDMI
  MAIN -->|selected adapter| SDL
  MAIN -->|selected adapter| SDL3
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
│       ├── capture.py
│       └── renderers/
│           ├── __init__.py
│           ├── sdl_renderer.py
│           ├── sdl3_renderer.py
│           ├── sdl3_native.py
│           └── image_errors.py
├── tests/
│   ├── test_config.py
│   ├── test_catalog.py
│   ├── test_gallery.py
│   ├── test_geometry.py
│   ├── test_app.py
│   ├── test_capture.py
│   ├── test_sdl_renderer.py
│   ├── test_sdl3_renderer.py
│   └── test_main.py
├── examples/
│   ├── 01-pysdl2/
│   ├── 02-sdl-renderer/
│   ├── 03-gallery/
│   ├── ...
│   └── 09-sdl3-gallery/
└── docs/
```

| Module | Responsibility |
|---|---|
| config.py | Immutable Config; JSON loading and validation, relative path resolution. Report clear errors before opening SDL if configuration is invalid. |
| catalog.py | discover_images(directory): sorted absolute paths of top-level regular JPEG/PNG files, without decoding. Case-insensitive extensions; no recursion or symlink following. |
| gallery.py | Gallery class with configurable random/sequential selection and non-repeating cycles, session-wide invalid image exclusion and explicit confirmation of the last presented image. Depends on injectable random.Random; no SDL or clock. |
| geometry.py | Centered cover/contain fitting, adaptive fit selection, bounded texture dimensions and logical/physical rotation through pure functions. |
| renderer.py | Still-image Renderer and VideoRenderer ports, event type and domain-specific errors, without importing SDL. |
| capture.py | Capture protocol, CaptureError, PixelFormat and validated immutable VideoFrame; no native dependencies. |
| renderers/sdl_renderer.py | SDL2 baseline adapter; initialization, textures, images/black screen, event-driven redraw, exit and cleanup. Does not select images or intervals. |
| renderers/sdl3_renderer.py | Opt-in SDL3 implementation of the still-image and video ports; no camera initialization. |
| captures/profiles.py | Rank native camera profiles without hardware dependencies. |
| captures/sdl3_capture.py | SDL3 camera lifecycle and owned RGBA32 frames. |
| captures/sdl3_camera_native.py | Minimal lazy SDL3 camera bindings. |
| sdl3_common.py | Shared native loading and ABI primitives. |
| mirror.py | Manual mirror session orchestration using Capture and VideoRenderer. |
| state_machine.py | Hardware-independent mode policy with normalized presence, video availability and monotonic confirmation timing. |
| renderers/sdl3_native.py | Lazy ctypes bindings for the SDL3/SDL3_image 3.2 graphics API. |
| renderers/image_errors.py | Shared conservative native image error classification. |
| app.py | Coordinate the gallery and port, timing, errors, logging, events and cleanup. GalleryPlayback shares selection/presentation/restoration and deadlines with the interactive session. Injectable monotonic clock. |
| interactive.py | Single-renderer session combining gallery playback, state controller, capture and injected observations/event pump. |
| __main__.py | Parse CLI options, create configuration, catalog, gallery and selected renderer; start Application. |

The V0.1 design is integrated into the code (T03.7/T03.8). Basic operation has been verified on Raspberry Pi 3B+; physical KMSDRM rotation and image presentation were verified, while broader T04 production acceptance remains pending. SDL3 is the second concrete implementation, added for mirror-mode evaluation.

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
- Unit tests mock SDL; native tests use dummy, Cocoa/Metal and Raspberry Pi 3B+. See [validation](validation.md) for results and limitations. Integrated KMSDRM benchmarks passed on Pi 3B+; Lite deployment and Zero 2 W remain pending.

### SDL3 Gallery Adapter (T06.3, evaluation)

- `SDL3Renderer` implements the unchanged Renderer protocol; it also accepts the optional digital mat configuration. The composition root chooses SDL2 by default or SDL3 via `--renderer sdl3`. Native libraries are loaded lazily by the selected adapter only. The original SDL3 migration did not change the core gallery contracts; the optional mat extends Config and Geometry without changing the Renderer protocol. No camera is initialized in standalone gallery mode.
- SDL3 has boolean success results for rendering and initialization and supports `SDL_RenderPresent` error reporting. Obtain the maximum square texture bound from renderer properties (`SDL.renderer.max_texture_size`, zero means no reported bound). Decode first, downscale proportionally if needed using `SDL_ScaleSurface`, preserve transparency and reuse existing geometry and conservative error classification. Keep one displayed artwork/video texture and one temporary candidate, plus a small optional edge-mat texture; do not preload artwork.
- Use `SDL_RenderTexture` / `SDL_RenderTextureRotated` with floating-point rectangles. Recalculate fit on redraw and enforce logical portrait orientation. Events use SDL3 event types and Escape scancode; device reset/loss terminates with diagnostics. Restore the cursor and release native resources after partial initialization and repeated shutdown.
- For fullscreen Wayland, query the primary display desktop bounds and request that logical size at window creation; synchronize before renderer creation. This addresses a reported initial small-image flash and avoids assuming logical bounds are physical pixels. The physical Pi/Wayland retest confirmed requested and actual 900×1600 and no small-image flash. Windowed mode retains 450×800.
- For fullscreen KMSDRM, preserve the original SDL-reported display dimensions by selecting an exact advertised mode before entering fullscreen; reject a mismatched mode or output instead of stretching the display. Verify mode/output before and after presentation. The workaround was verified in the standalone mirror and integrated Pi KMSDRM gallery runs. No permanent display settings change.
- The native libraries and event/structure ABI target SDL 3.2. The historical experimental preview remains independent. SDL3 now also implements the production capture contract and dedicated service; SDL2 remains the standalone gallery baseline. See [SDL3 gallery evaluation](../examples/09-sdl3-gallery/README.md).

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
- Implemented execution options, separate from product preferences: `--config PATH` (default: config.json in the working directory), `--windowed` for development at 450×800, `--renderer {sdl2,sdl3}` (default SDL2), `--rotation {0,90,270}` to specify required physical rotation. Fullscreen by default. Apply zero rotation for effective portrait output; if the backend reports landscape, require explicit rotation for portrait mode rather than assuming mounting direction or applying double rotation. Reject incompatible combinations with diagnostics instead of ignoring rotation requests. Do not force a 1080p HDMI mode.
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
| Capture | Retrieve the latest webcam frame and manage availability through a backend-independent port. | SDL3 camera API first; OpenCV/V4L2 are fallback candidates. |
| Proximity | Translate presence signals into a proximity estimate. | OpenCV, initially Haar Cascade. |
| Controller | Select GALLERY or MIRROR, with hysteresis and timing. | Pure Python logic, testable with unit tests. |
| Renderer | Draw images or video without aspect-ratio distortion; apply logical mirroring and rotation. | SDL2 for V0.1; SDL3 for both rendering and capture if the migration is validated. |
| Application | Coordinate the loop, events, diagnostics and resource cleanup. | Python. |

### Mirror Mode — Preliminary Technical Experiments

The gallery release remains independent of camera capture. The [T05 discovery procedure](../examples/05-camera/README.md) queries actual Linux device capabilities and performs a bounded capture-only test with discarded frames. The [T06 synthetic SDL experiment](../examples/06-video-rendering/README.md) verifies texture reuse and logical horizontal mirroring independently of capture.

The first candidate for the Capture port is SDL3, as defined in [ADR-0003](adr/0003-mirror-sdl-version.md). If SDL3 is adopted, both capture and rendering will use SDL3; the application must not load SDL2 and SDL3 together. The existing SDL2 renderer remains the baseline until the SDL3 camera and renderer have passed validation in independent experiments. OpenCV/V4L2 or other capture alternatives remain candidates if measurements justify them. A future frame contract should describe dimensions, pixel format, row pitch and ownership without exposing SDL or OpenCV objects in application logic. A streaming texture can be reused between frames, and SDL can combine horizontal reflection with output rotation. Separate camera mounting orientation, output rotation and logical reflection; apply each only once. The synthetic test uses contain geometry, not a final mirror presentation policy.

The initial preview will be independent of proximity detection and production gallery integration. Capture/render latency, achieved FPS, memory, CPU, disconnection recovery and privacy behavior still require target testing. The experiment does not settle the production capture library, frame format or renderer contract. The conditional SDL3 migration must preserve existing gallery behavior and be supported by comparable performance and compatibility evidence.

### Capture Port and Frame Contract (T06.1)

The SDL3 native runtime and standalone camera experiments passed on the tested Pi/C920, including direct KMSDRM capture/display at 640×480 YUY2 and 1280×720 MJPG, both at 15 FPS. HD 30 FPS exceeded the measured pipeline budget. The accelerated SDL3 gallery benchmarks and 30-minute normal-interval KMSDRM run passed; the user confirmed correct image presentation during the 30-minute run; SDL3 has subsequently been selected for the integrated mirror and dedicated service; SDL2 remains the standalone gallery baseline. The revised backend-independent contract was approved and implemented on 2026-12-16. The standalone native camera adapter is implemented separately (T06.5b); physical Pi/C920 acquisition and removal/fresh-process recovery passed, followed by integration in the manual and motion-driven mirror.

```python
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Protocol

class PixelFormat(Enum):
    RGBA32 = "rgba32"

@dataclass(frozen=True)
class VideoFrame:
    width: int
    height: int
    pixel_format: PixelFormat
    pitch: int
    pixels: bytes = field(repr=False)
    received_at_ns: int

class CaptureError(Exception):
    pass

class Capture(Protocol):
    def initialize(self) -> None: ...
    def read_frame(self) -> Optional[VideoFrame]: ...
    def shutdown(self) -> None: ...
```

**Responsibilities and lifecycle**

- Initialization explicitly opens the chosen camera and negotiates a supported mode. Missing devices, denied permissions and recognized backend failures raise CaptureError. A failed or partial initialization can always be followed by shutdown. Reinitialization after shutdown is allowed; a second initialize while active is an error. Reading before initialization or after shutdown is an error.
- read_frame returns a complete owned frame, or None if no new frame is currently available. Do not wait for the next frame inside the method; acquisition and conversion of an available frame still have processing cost. A known device removal/permission failure is not ordinary frame unavailability. On SDL3, a null acquisition can also indicate errors and disconnect may produce blank frames; camera events and timeout policy must be coordinated and tested, not inferred from frame contents (black is valid scene content).
- shutdown is idempotent, releases only owned resources and is safe after partial initialization. Capture does not select artworks, crop, flip, scale for a display, detect proximity or write/transmit camera frames. The application will own activation/fallback policy. For the future proximity feature it may need camera frames while the gallery is displayed, so camera activity indication and privacy policy must be addressed in that integration task.
- Use the existing single-threaded SDL event ownership model initially. No independent competing SDL event consumer: the eventual application event routing must deliver camera removal/permission events to capture handling rather than let Renderer.wait_event discard them. The standalone adapter can be tested in a separate native process. No new event bus, worker thread or unbounded frame queue in this task.

**Frame format and ownership**

- Revised first common format: RGBA32 (successive R, G, B, A bytes per pixel, independent of host endianness). It matches the already measured preview normalization, unlike the earlier proposed RGB24. It describes the decoded frame buffer, not the camera's native encoding. A native YUY2/MJPG camera profile may be selected; MJPG must be decoded and YUY2 converted before creating a frame in this initial contract. Only RGBA32 is accepted initially; native YUY2 or other formats can be added if integrated measurements warrant them. No hardware or library types leak into the core.
- width and height must be positive integers (excluding bool); pitch must be an integer at least width * 4; pixels must be immutable owned bytes with length exactly pitch * height; received_at_ns must be a nonnegative integer sampled from the host monotonic clock at acquisition. Row padding is allowed; consumers must honor pitch and not interpret padding bytes as pixels. These invariants are checked at construction; programming errors raise ValueError rather than CaptureError. Pixel bytes are excluded from the frame representation to prevent accidental dumping in ordinary diagnostics. Already owned bytes are retained without an additional copy.
- Do not expose a native SDL pointer or keep a borrowed camera surface beyond the acquisition/normalization/copy operation. Always release the acquired camera surface with SDL_ReleaseCameraFrame, including conversion/copy failure; destroy only temporary owned conversion/decoded surfaces. The immutable Python buffer remains valid independently of the camera. Do not keep a frame history. The integrated loop should discard frames it no longer needs.
- At 640×480 RGBA32, a tightly packed frame is 1,228,800 bytes (~1.17 MiB); at 1280×720 it is 3,686,400 bytes (~3.52 MiB). At 15 FPS, the nominal payload copied once per frame is about 17.6 and 52.7 MiB/s, respectively, before padding and additional conversion/upload. This is arithmetic, not measured throughput, CPU use or total RSS. The standalone preview uploaded from native surfaces and did not measure the extra owned Python buffer copy. Measure that cost in the production adapter benchmark before introducing borrowed buffers, native YUV textures, or buffer pooling.
- received_at_ns identifies when the host acquired the frame, not when photons reached the camera; it cannot establish optical latency or absolute camera queue age. Prior relative delay metrics use camera timestamps separately for diagnostics.

**Capture settings**

- Revised proposed automatic profile: prefer 1280×720 / 15 FPS with MJPG when advertised, falling back to lower modes including 640×480 / 15 FPS with YUY2. Retain an explicitly selectable lightweight profile capped at 640×480 / 15 FPS for resource-constrained targets. Neither is a validated minimum for all cameras. Do not hard-code C920 indices, vendor IDs, or assume all UVC devices advertise those modes.
- Profile/device configuration belongs to the concrete adapter; discover actual advertised capabilities, report requested versus negotiated profile, and propose a bounded fallback to a practical supported mode rather than silently increasing load. Exact fallback ranking and camera selection configuration will be reviewed when designing the adapter. If no usable profile can be opened, report the cause and retain gallery availability. No production default or camera configuration was changed here.

**Implemented scope and acceptance tests (T06.1)**

- Added `src/art_mirror/capture.py` (Capture port, CaptureError, PixelFormat, validated immutable VideoFrame) and `tests/test_capture.py`.
- Fourteen frame validation/ownership tests and six fake Capture lifecycle examples passed. The complete 226-test suite passed on macOS Python 3.13.7 and 3.9.6 without SDL or a camera for the capture tests. The Protocol specifies behavior; these fake tests illustrate the contract and do not certify any real adapter.
- Do not modify Renderer or Application, select SDL3 as default, introduce camera CLI/config, implement device discovery/capture, detector or mirror integration in this contract-only step. A subsequent isolated SDL3Capture adapter will test actual negotiated mode, frame acquisition/release, copy/conversion, device-removal/permission handling, shutdown and performance on Mac/Pi. The inexpensive USB camera and physical Zero 2 W remain unverified.

References: [SDL_AcquireCameraFrame](https://wiki.libsdl.org/SDL3/SDL_AcquireCameraFrame), [SDL_ReleaseCameraFrame](https://wiki.libsdl.org/SDL3/SDL_ReleaseCameraFrame), [SDL_Surface and row pitch](https://wiki.libsdl.org/SDL3/SDL_Surface), [Raspberry Pi UVC capability discussion](https://forums.raspberrypi.com/viewtopic.php?t=365378). Device-specific performance evidence is in [validation](validation.md).

### Proposed SDL3 Capture Adapter (T06.5)

**Status:** HD-first automatic and lightweight profile selection approved on 2026-12-16 and implemented as pure logic (T06.5a). The standalone native adapter is implemented (T06.5b); physical Pi/C920 acquisition at HD/VGA and removal/fresh-process recovery passed. Mac/other-camera capture and final integration remain pending. This does not change production configuration or select SDL3 as the default runtime.

- Implement an isolated `SDL3Capture` implementing the existing Capture port. Keep camera settings and native format selection inside the capture adapter, independent of the gallery and Renderer. Reuse minimal SDL3 native loading/binding utilities without importing experimental scripts or initializing video. Own only the camera subsystem, not the entire SDL runtime.
- Select the first enumerated camera by default; allow an explicit enumeration index in the diagnostic. Treat the index and SDL instance ID as session-local, not persistent physical identities. Log the chosen device and driver; do not silently switch devices on failure.
- Discover advertised native specifications before opening a camera. Pass a selected advertised specification (including its colorspace and rational frame rate) to SDL_OpenCamera rather than requesting an arbitrary output that can introduce hidden conversions. Report the selected and SDL-reported effective format after permission is granted. Validate returned dimensions, encoding and frame rate against the selected profile limits; SDL_GetCameraFormat is the effective output specification, not independent proof of the hardware's native mode.

| Proposed profile | Maximum width × height | Target / default maximum FPS | Encoding preference at equivalent dimensions/rate |
|---|---|---|---|
| Auto (default) | 1280×720 | 15 | MJPG, then YUY2 at HD; YUY2, then MJPG at VGA |
| Lightweight | 640×480 | 15 | YUY2, then MJPG |

- Revised automatic selection: prefer HD at 15 FPS (MJPG, then YUY2), then VGA at 15 FPS (YUY2, then MJPG). Consider additional eligible native modes within the selected profile's limits, prioritizing the closest rate to 15 FPS, then pixel area, then encoding preference. Lower-rate HD is eligible if the higher-priority modes are unavailable. The lightweight profile excludes HD modes. Use stable tie-breaks independent of enumeration order. This ranking is implemented in `captures/profiles.py`. Compare rates as rational numbers, not rounded integers. Consider only formats with positive dimensions and specified positive rates within the selected profile limits; use an initial practical minimum of 320×180 and 10 FPS. Encoding preferences apply when equivalent modes exist. Start with the already tested YUY2 and MJPG conversion paths; other raw formats (e.g. NV12/BGRA on Mac) may be added to the supported set once conversion is verified. No implicit upscaling, FPS increase, untested-format conversion or camera model-specific rules.
- Compatibility decision for cameras exposing only 30 FPS: keep 15 FPS as the default ceiling and produce a clear unsupported-profile diagnostic if no eligible mode exists. Consider an explicitly enabled higher-rate option, measured separately (including native capture cost); dropping output frames alone does not establish that USB transfer or camera-driver cost is reduced. This initial policy is implemented; compatibility with the user's other cameras is not confirmed.
- For the initial standalone adapter, pump and route camera events in the owning thread, match removal/denial against the selected instance ID, and use a bounded permission wait. Do not infer loss from black frames; do not install a competing global event consumer when integrating with the gallery later. A null acquisition without an error or recognized removal remains a normal no-frame result; the diagnostic will have a bounded no-frame timeout. Later application-level recovery and event routing are separate.
- Normalize acquired surfaces to RGBA32, copy pitch × height bytes once into an owned VideoFrame and release the borrowed SDL surface in all paths. Clean up temporary decoded/converted surfaces and camera/subsystem ownership even after failures. No frame history, worker thread, OpenCV, recording, transmission, rendering or proximity detection in this task.

**Future user-configurable camera modes and interaction**

- Expose the currently connected camera's advertised capabilities separately from the ordered eligible modes; the UI may present supported resolutions and available rates/encodings rather than hard-coded choices. `rank_modes` retains eligible original mode values for selection; discovery of all native capabilities is a future adapter responsibility. Clearly distinguish unsupported/unvalidated modes from selectable ones.
- Provide automatic selection and an explicit manual mode selection in a later release. Validate a selected mode against current camera capabilities and supported processing limits before opening it. The user should be able to compare the live preview at different eligible resolutions using mouse or touchscreen controls while in mirror mode. Show effective settings and a clear failure with recovery to the previous working mode or gallery. Exact UI, input handling and persistence are deferred; do not depend on SDL UI inside capture negotiation.
- A selected camera mode must remain a camera setting, distinct from display resolution, fit and rotation. Do not introduce GUI dependencies or reconfigure active capture in this step.

**Implementation and acceptance plan**

1. **Implemented (T06.5a):** pure profile selection in `captures/profiles.py`: CameraMode, CameraProfile, rank_modes and select_mode. Nineteen unit tests cover HD/VGA preferences, rational rates, bounded fallback, invalid/unsupported modes, 30-FPS-only devices, deterministic ranking, immutable mode data and empty capabilities. Device enumeration/index errors belong to the native adapter step. No physical camera or SDL needed.
2. **Implemented (T06.5b):** `captures/sdl3_camera_native.py` binds SDL 3.2 camera/SDL_image calls and copies native discovery lists. `captures/sdl3_capture.py` implements SDL3Capture, opens the highest-ranked advertised mode, checks permission and effective dimensions/encoding/rate, and converts/copies/releases each frame. It latches recognized capture failures until shutdown. It owns a camera-subsystem reference, not global SDL teardown. Camera events are drained only in standalone ownership using SDL_PeepEvents restricted to camera-event types and matching the selected instance ID; integrated event routing remains mandatory before gallery use. Common ABI/loading helpers moved to `sdl3_common.py` and remain shared with the SDL3 renderer; no renderer behavior or application configuration change. Twenty-six mocked tests passed; native synthetic conversion and existing gallery pixel tests passed on Mac. Physical Pi/C920 validation passed.
3. Implemented [standalone diagnostic](../examples/10-sdl3-capture/README.md); physical Pi/C920 runs passed, live Mac runs pending: device enumeration, selected/effective profile, decoded frame count and FPS, conversion/copy timing, CPU and peak RSS; confirm release on interruption and camera disconnection. Compare with prior capture-only measurements as context, since those did not decode/copy frames. Validate the Mac's actual advertised formats and cheap UVC hardware independently; neither has been established by the C920 experiments.

References: [SDL_GetCameraSupportedFormats](https://wiki.libsdl.org/SDL3/SDL_GetCameraSupportedFormats), [SDL_OpenCamera](https://wiki.libsdl.org/SDL3/SDL_OpenCamera), [SDL_GetCameraFormat](https://wiki.libsdl.org/SDL3/SDL_GetCameraFormat), [SDL_GetCameraPermissionState](https://wiki.libsdl.org/SDL3/SDL_GetCameraPermissionState), [SDL camera events](https://wiki.libsdl.org/SDL3/SDL_EventType), [SDL_PeepEvents](https://wiki.libsdl.org/SDL3/SDL_PeepEvents), [SDL_PumpEvents](https://wiki.libsdl.org/SDL3/SDL_PumpEvents), [Raspberry Pi UVC webcam discussion](https://forums.raspberrypi.com/viewtopic.php?t=365378).

### Manual mirror composition (T06.6)

Implemented an opt-in mirror-only example with the production SDL3 adapters. The gallery CLI, default renderer and still-image Renderer contract remain unchanged. A separate VideoRenderer protocol exposes initialize, present_frame and shutdown. MirrorApplication depends on Capture and VideoRenderer; it presents each acquired frame once, discards its Python reference, sleeps briefly when no frame is available, fails after three seconds without a frame, and shuts capture down before the renderer even on partial initialization or failure. It does not schedule a separate worker or maintain a frame queue.

The SDL3Renderer presents immutable RGBA32 bytes through one reusable streaming texture at the original frame dimensions and row pitch. The synchronous SDL_UpdateTexture path is the same API family as the earlier measured preview; no additional Python-owned pixel copy, native-buffer pooling or lock-based upload optimization is introduced. A size change replaces the streaming texture; frames exceeding the renderer's reported texture limit fail clearly. The shared still-image draw path applies existing cover/contain geometry and display rotation, with horizontal reflection only for video. Redraw events retain that reflection; presenting artwork or black releases/replaces the video texture. KMSDRM preserves and verifies the detected physical mode as in the gallery.

SDL3Capture accepts an optional event-pump callback. In the mirror composition, SDL3Renderer.poll_events is the sole SDL_PollEvent consumer, routes camera-device events to capture.handle_camera_event, and stops on Escape/window close. The callback is used during permission waiting and acquisition; capture does not separately pump/peep events in this mode. Standalone capture retains its previous selective camera-event pump. Camera events include the device instance ID; selected-camera removal/denial triggers failure, not blank-frame interpretation. The active mirror exits on loss; automatic reconnect and switching back to gallery are deferred.

The bounded manual example reports frames submitted, CPU, first present delay, acquisition/copy time, render/upload time, host acquisition-to-present wall time and relative camera timestamp drift, obtained via a diagnostic-only timestamp callback without changing VideoFrame. This is not optical latency or a measurement of actual monitor refresh, and no Python queue does not eliminate camera-driver backlog. The first physical test uses lightweight then auto under matching KMSDRM conditions.

Native dummy/software mirror checks passed for 0/90/270 rotation and cover/contain, padded pitches, changed frame content, texture reuse and camera/Escape event dispatch. Nineteen new tests (290 total) passed on both Mac Python versions; existing native gallery and capture synthetic diagnostics also passed. Integrated physical Pi/C920 KMSDRM VGA and HD runs completed at approximately 15 FPS; the user reported good fluidity in both. Integrated removal, Mac live testing and broader device validation remain pending. See [example](../examples/11-sdl3-mirror/README.md). References: [SDL_CreateTexture](https://wiki.libsdl.org/SDL3/SDL_CreateTexture), [SDL_UpdateTexture](https://wiki.libsdl.org/SDL3/SDL_UpdateTexture), [SDL_RenderTextureRotated](https://wiki.libsdl.org/SDL3/SDL_RenderTextureRotated), [SDL_PollEvent](https://wiki.libsdl.org/SDL3/SDL_PollEvent), [Raspberry Pi KMSDRM/OpenGL discussion](https://forums.raspberrypi.com/viewtopic.php?t=350564).

## State Machine (T08/T09)

```mermaid
stateDiagram-v2
  [*] --> GALLERY
  GALLERY --> MIRROR: Sustained presence and available camera
  MIRROR --> GALLERY: Sustained absence
  MIRROR --> GALLERY: Camera failure
```

- Keep two presentation modes, GALLERY and MIRROR. Confirmation timers are internal state, not additional presentation modes.
- The hardware-independent controller accepts normalized presence/absence/unknown observations, camera video availability and monotonic time. It has no SDL, OpenCV, GPIO, sensor selection, image loading or sleeping dependency.
- A continuous positive presence interval of 1 second initially permits entry. A continuous absence interval (proposed initial 4 seconds) permits exit. Opposite observations cancel pending confirmation; unknown/stale observations must not complete a confirmation interval. Configurable timings and entry/exit distance thresholds are distinct concerns; thresholds belong to the detection layer.
- Camera failure always takes precedence over presence, immediately requesting gallery mode. Without an available camera, do not enter mirror mode. T11 defines session-level detector-loss and camera failure recovery below.
- The application controller (T11) owns the gallery interval and renderer operations: suspend/reset the timer on mirror entry, retain the current artwork and collection progress, restore the artwork on return and restart a full interval after presentation. Gallery selection remains independent of the state machine. The state machine must not load or retain gallery image pixels.
- T08/T09 implementation: [state_machine.py](../src/art_mirror/state_machine.py) exposes Mode, Presence and StateMachine. The read-only mode property and update(presence, camera_available=..., now=...) return the requested mode. Supply nonnegative, nondecreasing monotonic seconds; update once per fresh observation (never replay a cached observation as fresh), or immediately when camera video fails. Availability means usable live video, not just device discovery.
- Constructor parameters presence_seconds (1.0), absence_seconds (4.0), and max_observation_gap_seconds (0.5) accept positive finite numbers. T12.3 adds optional entry_allowed_misses (nonnegative integer, default 0); it applies only to gallery entry, never UNKNOWN or camera failure, and never confirms on a negative observation. The latter is a provisional sampling policy: a gap exceeding the limit resets confirmation, even if the next observation matches. Initially aim for observations about every 250 ms when calibrating the detector; measure and adjust later. UNKNOWN resets confirmation without switching modes by itself. T11 handles prolonged detector unavailability at the composition boundary.
- Timing and mode are instance-local; no background tasks, real clock calls, sleeps, sensor I/O or additional dependencies. Tests supply explicit simulated timestamps. JSON configuration for confirmation timings is deferred; T11a wires the state machine into a separate simulated-presence composition without changing the gallery or standalone mirror CLI.
- Twenty-five deterministic tests passed as part of the 315-test application suite on both Mac Python versions. See [validation](validation.md).

### Presence Sources and Camera Availability

Presence detection and live video capture have different responsibilities. SDL3Capture provides video frames and camera lifecycle; a future detector translates observations into a normalized presence signal. A camera-based detector may reuse that capture source, while a physical sensor may supply the signal independently. Neither detector type renders video or controls gallery playback. The composition/application layer connects them and handles availability.

Candidate detection adapters for evaluation (not selected or implemented):

| Candidate | What to validate |
|---|---|
| Camera-based motion/proximity | Qualifying motion in the approximate 60 cm activation zone; lighting variation, calibration, false activations and frame-rate impact. Stationary-person detection is not required for T10. |
| Time-of-flight (ToF) distance | Useful distance range and field of view, enclosure placement, surface/ambient-light sensitivity and ability to distinguish a person from other objects. |
| Ultrasonic distance | Activation zone, near limits, reflections, stationary detection and false triggers from nearby objects. |
| Passive infrared (PIR) motion | Whether motion-only observations can support stable presence detection or require a complementary source. |
| mmWave presence radar | Stationary-person detection, zone configuration, false triggers, module cost and integration effort. |

Evaluate additional sources on target hardware; compare power/resource cost, latency, stationary presence, false activations, privacy and usability. Do not require a physical sensor for the camera-first MVP. If no detector is available, do not activate mirror automatically; if no video camera is available, remain in gallery regardless of detection. Automatic detector priority/failover and reconnection are future integration decisions, not part of T08/T09.

## Integrated Simulated-Presence Session (T11a)

The [interactive diagnostic](../examples/12-interactive/README.md) composes one SDL3Renderer, SDL3Capture, Gallery, GalleryPlayback and StateMachine. InteractiveApplication depends on the still/video renderer ports, Capture, injected fresh observations, a shared event-pump callback and injectable clock/sleep. It does not import SDL or a detector library. GalleryPlayback reuses the existing gallery presentation/error policy in both Application and InteractiveApplication.

- Begin with artwork and no camera. Simulated presence (M/G or an elapsed-time schedule) opens capture on demand; confirmation starts only on fresh usable frames. During confirmation gallery timing continues. Actual boot-to-mirror latency includes camera startup. While absent in mirror mode, the camera remains active until absence confirmation finishes.
- On mirror entry discard the gallery deadline without altering its current path, remaining collection or order. The SDL3 renderer replaces the artwork texture with a reusable video texture. On return close the camera, reload only the previous artwork and restart a full interval after presentation. If that file is now invalid, discard it and follow normal invalid-image recovery. No image collection or old video frames are cached.
- Camera removal/permission/acquisition errors and a three-second no-frame timeout request gallery immediately after failure detection. For this diagnostic, latch the failure for the session to avoid repeated open attempts; restart to retry. Normal successful transitions may reopen capture. An actual startup camera check is deferred until first simulated presence. Real reconnect/long detector-loss policies remain open.
- SDL3Renderer.poll_events remains the sole native event consumer; its optional simulation callback routes M/G keys without directing mode changes. The capture adapter's injected event pump uses the same consumer during open/read, and selected camera events are routed only while capture is active. Esc/close and Ctrl+C release capture before renderer. The simulated gallery loop polls at most every 100 ms, capture-active loop sleeps 5 ms between reads. Final detection cadence and combined resource usage require measurements.
- Constructor timing defaults are unchanged; the example can override only the artwork interval and select a profile, with lightweight as its diagnostic default. It uses the existing gallery fit for both modes. No default CLI or SDL2 behavior changes.

Seventeen new tests cover application transitions and simulated key dispatch; native SDL3 dummy integration exercised normal and synthetic failure transitions with real artwork fixtures and synthetic RGBA32 video. All 332 unit tests passed on both Mac Python versions. Physical camera/display testing, performance and automatic proximity detection remain pending.

## Camera-first motion and proximity detection

The initial pure Python and NumPy motion and foreground prototypes established
the low-resolution capture and timing policy. They were superseded by the
OpenCV detector and removed after the 65% threshold was selected. See
[validation](validation.md) for historical measurements. A future sensor may
provide equivalent presence observations without changing the application.

### T10.3 — Detector contract and camera motion adapter

`detection.py` defines the small hardware-independent `PresenceObservation` value (PRESENT/ABSENT/UNKNOWN plus host monotonic observation timestamp in integer nanoseconds, with seconds conversion) and `FramePresenceDetector` protocol (`observe(frame, mode=...)` returning an optional fresh observation, and `reset()`). A future non-camera sensor can emit the same normalized observation without implementing the frame-specific interface. Capture and rendering remain outside the detector. The detector reports evidence; the application owns current mode, timing, camera availability and transitions.

Use the actual owned frame host acquisition timestamp. Duplicate/out-of-order or rate-limited inputs produce None (no fresh evidence), never cached presence. First usable sample, changes of mode/source geometry, or a gap over 500 ms reseed the single luminance baseline and return UNKNOWN. Source dimensions smaller than the analysis grid yield UNKNOWN rather than absence. Cadence remains fixed with missed slots skipped. Capture restart/failure calls reset; lack of new frames and persistent detector loss are composition policies. DetectorError indicates unavailable backend/failed processing; do not treat it as absence. No SDL imports, capture ownership, renderer calls, threads, frame retention beyond low-resolution calibration samples, a reference and the previous analysis image. Camera-first motion is not person or metric depth detection. False distant activations remain known from calibration; validate real usage and decide whether additional cues or a range sensor are warranted.

### T11 — Real camera integration (experimental)

`motion_application.py` composes the same GalleryPlayback, InteractiveRenderer, Capture and FramePresenceDetector ports with an independent StateMachine (T12.3: 1 s entry, one tolerated negative sample, 4 s absence, 500 ms maximum observation gap). The CLI opts in using `--renderer sdl3 --motion`; existing standalone gallery and simulated-presence sessions are unchanged. The optional motion backend requires OpenCV and NumPy.

- Start artwork playback first. Open one capture via an injected factory. In gallery, prefer native 320×240 YUY2 at 5 FPS; `select_detection_mode` also considers advertised MJPG and bounded modes from 160×120 to 640×480 at 5–15 FPS, choosing minimum pixel throughput after the preferred measured mode. HD is excluded from idle capture. This fallback may increase idle cost or lower detection quality; cameras without an eligible mode remain gallery-only.
- Only fresh detector observations enter the state machine, with their original monotonic timestamps. None is not absence. On confirmed entry, close the low capture, reset the detector and open the configured mirror profile (auto HD-first policy or lightweight). Preserve the artwork until a new live frame is presented; do not display the detection frame. A single display and sequential camera handles are used; no threads or Python frame queues. Profile changes currently re-enumerate the configured camera index; persistent device identity and automatic hotplug retry are deferred.
- In mirror mode, analyze the same frames that are rendered using the wider maintenance ROI at up to 4 Hz. On confirmed absence, restore the original artwork with a full new interval before reopening low capture. The detector resets temporal evidence across capture sessions while retaining its compatible calibrated reference and entry latch.
- Any CaptureError or DetectorError, or three seconds without frames or without usable (non-UNKNOWN) observations (up to 12 seconds for initial background calibration), disables the camera and detector for the remainder of the process. If video was presented, restore the artwork immediately; if mirror startup failed before video was presented, retain the original gallery deadline. Missing OpenCV or NumPy starts gallery-only without opening the camera. Restart is the explicit retry mechanism. Renderer failure remains fatal. Shutdown closes camera before renderer.
- Log the selected native profile, camera activity (continuous in normal operation except switches), first-frame and first-presentation switch durations, transitions and completed mirror session frame counts/mean FPS. These timings are host measurements, not optical latency or a guarantee of activation within the entry confirmation duration including profile change. Camera LED is hardware-dependent. No frame persistence/transmission. The optional bounded duration is checked in the loop, not a hard native-call timeout.

Pi 3B+ physical profile switching and lightweight video with concurrent detection passed (15 FPS). The initial 65% threshold was selected after physical trials around 65 cm; the current provisional threshold is 63% (58% hold). Console-boot 30-minute operation passed without logged pageflip errors, but generalized distance accuracy, lateral response and longer-term native stability remain open. HD with concurrent detection, matched mat resource measurements and cheap UVC/Zero 2 W support remain pending. Use the [T11 validation procedure](../examples/14-motion-integration/README.md).

### T11.1b.3 — Opt-in live diagnostics

`--motion-diagnostics` observes actual state-machine confirmation starts
and resets rather than duplicating the transition policy. Observations can
carry a diagnostic reason (calibration, motion baseline/negative/positive,
foreground rejected/accepted/latched, unsupported geometry), without changing
their presence meaning. Log candidate start, interruption reason, tolerated
entry samples, confirmation span, first candidate since gallery phase to confirmation and
first presentation, and decision-to-presentation time. These are host
monotonic timestamps, not physical approach/optical latency. The first
candidate may be unrelated earlier movement; a rejected candidate is not
a person detection. Actual interruption reasons come from state-machine
resets and distinguish long gaps from other evidence. Count fresh samples,
skipped capture frames, reason distribution, analysis wall time and gaps
within phases. Accumulate wall/process CPU time separately for gallery,
mirror and two sequential capture-switch phases; startup gallery includes
initial artwork/open/calibration. Process-wide peak RSS is not per-phase
memory; cleanup after summary is excluded. Bounded counters retain no
camera pixels or per-frame history. No diagnostics output unless opted in.
Diagnostics do not modify timing/capture/gate policies.

### T11.1b.4 — Independent OpenCV detection path

OpenCV is the only image-analysis implementation. The default with
`--motion` is `opencv-absdiff`; standalone gallery is unchanged. OpenCV
failure leaves gallery active without an alternate detector.

- Standalone OpenCV detector implements the existing observation/reset port.
  It reads pitched RGBA through a NumPy view, downsizes with INTER_AREA and
  converts to grayscale with cvtColor. Gallery uses 80×60, mirror 160×120,
  at four analyses per second. NumPy is used for array views and medians.
- Fixed background calibration keeps five seconds of warmup and eight
  samples; reference is the median empty scene. OpenCV subtract, absdiff and
  compare produce raw and signed brightness-corrected masks (threshold 20).
  Foreground compensation estimates brightness from the image perimeter,
  not the central subject. A 3×3 morphological closing and eight-connected
  component statistics measure largest area. The provisional 63% threshold
  remains configurable; proximity accuracy is not accepted.
- Fresh gallery observations measure foreground independently of adjacent
  frame motion. T12.3 replaces the 500 ms strict confirmation with a
  one-second candidate that starts at the configured threshold (63% provisional default) and
  continues five percentage points below it (58%, clamped to at least
  75% of the configured threshold). The detector and controller share the
  single-miss budget via the detection contract. A second negative sample,
  UNKNOWN, or stale observation resets the attempt; confirmation always
  requires a positive observation. No tolerance applies to mirror exit.
- After entering mirror, the detector disarms; it rearms after 500 ms below
  75% of the entry limit (47.25% at default). While disarmed, at least 8%
  changed pixels in the central ROI plus foreground at the full threshold
  can initiate a candidate. Subsequent nearby samples need not repeat the
  movement; stationary foreground alone cannot initiate reentry. Motion
  remains a proxy, not gesture or person recognition. Log rearming, new
  reactivation candidates, measured motion, active threshold and misses.
  Mirror maintenance still uses median brightness-corrected OpenCV frame
  difference at 5%; the four-second timeout is unchanged.
- The reference and rearm latch survive camera profile changes, while
  temporal evidence does not. Reject duplicate timestamps, reset evidence on
  gaps over 500 ms, and reject changed calibrated gallery geometry. MOG2/KNN
  retain experimental native adaptive masks at learning rate 0.001, updated
  only on fresh gallery samples. No changes to SDL3 capture/rendering.
- Neither connected area nor frame difference identifies a person or
  measures distance. Foreground contamination, shadows and illumination
  changes can still produce false positives. Validate slow frontal entry,
  measured 120/80/60/40 cm response, stillness/rearm, resources and stability
  on Pi 3B+ before acceptance; Zero 2 W compatibility is unverified.

## Future Extension Boundaries (FR-10–17; not implemented)

These are possible design directions for the [future feature backlog](spec.md#future-feature-backlog--proposals-for-evaluation), not selected dependencies or new mandatory layers. Keep the current SDL3/Capture/FramePresenceDetector/StateMachine design and local-gallery fallback. Assess CPU, RSS, thermal load, frame cadence and startup/shutdown impact on Pi 3B+ and the unverified Zero 2 W target before adopting each optional module.

- **Mirror overlays (FR-10):** keep data acquisition independent from rendering. SDL should composite small cached text/icon textures over mirror video only; draw after video reflection so text is not mirrored. Update clocks and provider data at appropriate slow intervals, not by making network calls in the frame loop. A lightweight font/text library is a candidate, not an approved dependency.
- **Illumination (FR-11):** evaluate light quality before integrating hardware. Use a bounded illumination control port with a safe off/default state, manual level and optional ambient-light feedback. Select a suitable independently rated driver/power design; do not power illumination directly from GPIO. Verify power, heat, flicker and camera auto-exposure on the target. Coordinate transitions with foreground reference calibration and detection so changing the light does not create false entries or feedback oscillation.
- **Local web management (FR-12):** candidate small Python HTTP app with server-rendered HTML/CSS and minimal JavaScript, running separately from SDL ownership (potentially a separate supervised local process). Flask or another lightweight framework can be evaluated against simple needs and footprint; no SPA runtime or database is required initially. A limited application control interface validates settings and queues actions; it must not let request threads access the renderer or camera directly. Persist validated config atomically, allow only scoped restart through the process supervisor, and use authentication/authorization, CSRF protection and appropriate LAN transport security. Keep the service disabled unless configured; no public exposure.
- **Owner-operated server client (FR-13):** use a bounded optional client for manifests/assets, structured read-only data and explicitly permitted actions. Schedule network/file work outside the render loop, with timeouts/backoff, storage limits, validation, atomic publication and cache fallback. Distinguish downloadable artwork from executable software; software updates need trusted release verification, controlled install/rollback and a supervisor. A server action is a named, typed, authorized API operation, never arbitrary shell input. Favor outbound connectivity instead of opening an internet-reachable device management port.
- **Gesture adapter (FR-14):** consume existing mirror frames, throttle analysis separately from display/proximity, and emit normalized intentional action requests. Compare cheap OpenCV approaches with lightweight hand tracking only after measuring accuracy and cost. A gesture must not bypass the mode controller, trigger repeated actions, or alter low-rate gallery processing.
- **Alexa adapter (FR-15):** optional integration or home automation bridge can translate approved voice requests into the same application actions. Alexa Smart Home Skill integrations typically use a device cloud pathway and account linking; evaluate custom skills/bridge alternatives and actual regional availability later. No voice credentials, cloud SDK or always-on voice process in the core application. Keep camera data local.

- **Digital mat (FR-16; implemented, Pi visual acceptance owner-confirmed; resource validation pending):** immutable MatConfig and pure inset geometry extend gallery presentation, not image decoding or catalog logic. SDL3 clears to the configured RGB color and always contains the entire artwork in the centered logical inset using existing rotation and contain geometry, independently of the configured fit. Extra space shares the mat color. Gallery redraw uses the same rules; the mirror and black fallback bypass the mat, and unframed artwork retains the configured fit. The optional adaptive color mode reads at most 64 perimeter pixels from the already decoded, texture-bounded SDL surface (5% inset, 16 samples per side, duplicate coordinates removed); sufficiently opaque samples contribute to the mean RGB, dimmed to 75%. Configured solid color is the fallback for color-key surfaces, read failures or no usable samples. The selected RGB is committed only after successful presentation and reused on redraw; mirror and black fallback never sample. The separate `adaptive_edges` mode uses 16 direct samples per edge (shared corners deduplicated), smooths interior edge samples with a three-point filter, then projects the surrounding logical background onto its nearest artwork edge and interpolates between samples; corner extensions use shared corner colors. The interior blends the four edge profiles for transparency. One reusable 64x64 RGBA32 streaming texture (16 KiB pixel payload, bounded by the renderer limit) covers the logical screen and rotates with the artwork. The pure `mat_edges` module has no SDL or OpenCV dependency. Cache edge profiles per presented artwork and upload only when colors or layout change; failed presentation retains the previous committed edge profiles and redraw regenerates their texture if needed. Release the background texture on mirror entry, solid fallback, black presentation or shutdown. No full-image copy, source modification, background thread or new dependency. SDL2 rejects an enabled mat at the CLI boundary.
- **Display brightness (FR-17):** evaluate a small optional monitor-brightness capability separate from SDL rendering and the FR-11 illumination driver. Prefer supported physical backlight control, handle unsupported control or sensor failure without disrupting rendering, and throttle ambient readings/adjustments. If software dimming is selected, treat it as a rendering option rather than a backlight or power-saving guarantee; avoid unnecessary gallery redraws. Sensor type and monitor control interface remain open until tested on the Pi.

A shared control/action boundary is suggested only when the second input source justifies it: UI, web, gestures, server and voice all request the same validated application operations. Keep state transitions, permissions and validation centralized, while the render loop remains the sole owner of SDL. Define restart/recovery and explicit opt-in capabilities before integrating optional services. Any remote or automatic action must be bounded and authenticated when applicable; no generic command execution.

Feasibility references (not verified project support):
- Alexa Smart Home Skills: https://developer.amazon.com/en-US/alexa/devices/connected-devices/development-resources/smart-home-skills
- Alexa account linking: https://developer.amazon.com/docs/alexaplus/account-linking/account-linking-for-sh-and-other
- Raspberry Pi forum, lightweight web server discussion on Zero 2 W: https://forums.raspberrypi.com/viewtopic.php?t=375556 (anecdotal, not Art Mirror benchmark)
- Raspberry Pi forum, PWM and camera illumination artifacts: https://forums.raspberrypi.com/viewtopic.php?t=326939 (anecdotal, different hardware)

## Development and Target Runtime

- Mac: develop and version source code, run unit tests and, where compatible, local graphics experiments.
- Raspberry Pi OS: target environment for physical tests and continuous execution. V4L2, HDMI, KMS/DRM and performance are device-specific.
- Avoid platform dependencies in the state controller and gallery logic. Graphics and camera adapters may differ on Mac and Linux without changing the logic.
- Separate Python dependencies and environments for each platform; transfer code, configuration and images, not binaries or virtual environments.
- Manual deployment through SCP/rsync or version-controlled source; automation later.

## Development Versus Dedicated Deployment

- T02 verified desktop fullscreen and direct KMSDRM output with reversible desktop recovery; portrait orientation and total memory savings without the desktop must be verified in the product.
- Alternative if direct output fails: a minimal dedicated graphical session without a full desktop.
- Core automatic startup and recovery are owner-confirmed; full service acceptance and long-term stability remain open.
- T14 uses a candidate [systemd template](../deploy/systemd/README.md)
  with a non-root runtime user, Pi-local venv, console startup guard, explicit
  KMSDRM/V4L2 environment and gallery fallback on camera failure. The service
  supervises process exit with bounded retries; SIGINT follows the existing
  cleanup path. Output goes to journald without changing system-wide retention.
  Hardware access, reboot and core service recovery have been tested by the owner on Pi 3B+; detailed journal, restart-limit and rollback checks remain open.
  A live process with a frozen display requires separate health monitoring.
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
