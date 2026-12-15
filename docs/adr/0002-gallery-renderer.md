# ADR-0002 — Graphics Technology Selection for V0.1

**Status:** accepted (2026-12-15). Technology selection for V0.1; detailed design and implementation are reviewed separately.  
**Context:** the product requires a portrait digital frame that displays local images with cover fit, direct transitions and automatic playback. Development takes place on Mac and execution targets Pi 3B+ (1 GB); the minimum design target is Zero 2 W (512 MB). Video mode belongs to a later release. The final deployment may avoid a conventional desktop (ADR-0001).

## Alternatives

| Alternative | Advantages | Trade-offs |
|---|---|---|
| Python + PySDL2 + SDL_image | Close access to the SDL API through ctypes, textures and Python logic for rapid development. | Explicit SDL resource management and native library versions; measure resource usage and confirm backend availability. |
| Python + Pygame | Image loading, surfaces, scaling, fullscreen and events; allows testing in both environments and isolation of pure logic. | Validate installation compatibility and resource consumption on Pi; KMSDRM backend availability is not guaranteed. |
| Python + Tkinter | Suitable for desktop windows and controls. | Less suited to live presentation and dedicated mode; JPEG support/rescaling would need to be addressed. |
| C/C++ + SDL2 + SDL_image | Textures, source cropping and destination scaling; control of memory and the event loop, with acceleration depending on the renderer. SDL_image loads JPEG/PNG. Suitable for future video presentation. | Requires explicit resource management, build/packaging and backend tests; SDL2 does not capture video itself. Not benchmarked on the device. |
| C + LVGL 9 | Linux DRM/KMS and fbdev drivers, SDL simulation, images, widgets and LV_IMAGE_ALIGN_COVER in v9.4; configurable buffers and caches. | Requires JPEG/PNG decoder, filesystem and image memory configuration; a partial buffer alone does not limit decoder memory. Video would require frame/invalidation integration and copy measurements; not benchmarked. |
| HTML/JS in a browser | Simple user interfaces and animation. | Depends on a web runtime; unnecessary for a gallery without controls; resource consumption would need to be measured if considered. |

## Decision

Use **Python 3 + PySDL2 + SDL2_image** in V0.1 production code. The selection prioritizes productivity, portability and SDL resource control based on T02 evidence. The spike demonstrated JPEG/PNG loading, stable short-term memory and accelerated Wayland and KMSDRM output on Pi 3B+, using the same code as on Mac.

Keep the core separate from SDL through a Protocol-based Renderer port and an SDLRenderer adapter. Do not implement alternative adapters, C/IPC or additional bridges without supporting evidence. Historical alternatives are retained as decision context. If new video, resource or compatibility requirements justify a technology change, record a successor ADR.

Use versions compatible with both tested interpreters (Mac 3.9.6 and Pi 3.13.5); PySDL2 0.9.17 works with both. On Mac, install dependencies inside .venv; on Pi, use SDL2/SDL_image and python3-sdl2 from APT. Actual versions are recorded in validation.md. Do not install OpenCV or camera dependencies for V0.1.

## Preliminary Evidence (2026-12-15)

On Pi 3B+ with Debian 13 arm64, the Wayland desktop and accelerated OpenGL renderer, 58 JPEG/PNG presentations ran in 120.58 s at 900×1600; average loading/presentation time was 89.61 ms, stable RSS from the second presentation was 98.4 MiB, peak RSS was 109.2 MiB and weighted idle CPU was approximately 0.083% of one core. Correct visual presentation was confirmed. This supports retaining Python + PySDL2 and does not currently justify testing C or other renderers. See validation.md for limitations. The first KMSDRM/OpenGL run was also completed (1600×900, 98.1 MiB RSS, 108.7 MiB peak); display and successful restoration were confirmed. System-wide memory (624 MiB available, capture time unspecified) and portrait orientation without the desktop still need verification. Pending validation does not invalidate the technology selection. Zero 2 W and video performance are not guaranteed.

## Consequences and Verification

- Portable logic that can be tested on Mac without a camera or display.
- JPEG/PNG loading and availability verified by the spike in both environments; repeat integration tests against production code.
- Verify memory, image change timings, orientation and Esc handling on Pi 3B+ and Zero 2 W when available; minimum hardware compatibility can be validated only by testing the device and its configuration.
- If this accepted decision changes, create a successor ADR and mark this one as superseded; do not rewrite the historical decision.

## References

- https://www.pygame.org/docs/ref/image.html
- https://www.pygame.org/docs/ref/display.html
- https://www.pygame.org/docs/ref/transform.html
- https://forums.raspberrypi.com/viewtopic.php?t=121796
- https://forums.raspberrypi.com/viewtopic.php?t=352136
- https://forums.raspberrypi.com/viewtopic.php?t=352136&start=25
- https://forums.raspberrypi.com/viewtopic.php?t=367519
- https://packages.debian.org/search?arch=arm64&keywords=python3-pygame

- https://wiki.libsdl.org/SDL2/SDL_RenderCopy
- https://wiki.libsdl.org/SDL2_image/IMG_LoadTexture
- https://github.com/lvgl/lv_port_linux
- https://lvgl.io/docs/open/integration/embedded_linux/drivers/drm
- https://lvgl.io/docs/open/9.4/details/widgets/image
- https://lvgl.io/docs/open/libs/image_support/libjpeg_turbo
- https://lvgl.io/docs/open/libs/image_support/lodepng
- https://forums.raspberrypi.com/viewtopic.php?t=373579 (LVGL/DRM experience; does not certify compatibility)

- https://pysdl2.readthedocs.io/en/latest/modules/sdl2.html
- https://pysdl2.readthedocs.io/en/latest/install.html
- https://pypi.org/project/pysdl2-dll/2.32.0/
- [T02 spike](../../examples/01-pysdl2/README.md)
