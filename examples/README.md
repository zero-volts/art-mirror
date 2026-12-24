# Examples and Diagnostics

| Resource | Purpose |
|---|---|
| [00-diagnose-environment.sh](00-diagnose-environment.sh) | Read-only diagnostics for Raspberry Pi OS, hardware and graphics environment. |
| [01-pysdl2](01-pysdl2/README.md) | SDL2 performance and compatibility prototype, including synthetic JPEG/PNG patterns. |
| [02-sdl-renderer](02-sdl-renderer/README.md) | Isolated native test of the production adapter. |
| [03-gallery](03-gallery/README.md) | Test configuration, integrated execution, rotation and CLI verification. |
| [04-gallery-benchmark](04-gallery-benchmark/README.md) | Linux process CPU, memory, swap and playback stability measurements for the integrated gallery. |
| [05-camera](05-camera/README.md) | USB webcam discovery, V4L2 capabilities and bounded capture-only testing. |
| [06-video-rendering](06-video-rendering/README.md) | Native synthetic-frame experiment for streaming textures, horizontal reflection and rotation. |
| [07-sdl3-environment](07-sdl3-environment/README.md) | Isolated native SDL3 and SDL3_image rendering smoke test, camera discovery and bounded capture-only diagnostic. |
| [08-sdl3-mirror](08-sdl3-mirror/README.md) | SDL3 live mirrored preview, synthetic frame checks, native format conversion and end-to-end application throughput measurements. |
| [09-sdl3-gallery](09-sdl3-gallery/README.md) | Native SDL3 gallery adapter checks, digital mat preview and comparable SDL2/SDL3 benchmarks. |
| [10-sdl3-capture](10-sdl3-capture/README.md) | Isolated production capture adapter: automatic mode negotiation, native conversion, owned-frame acquisition and resource measurements. |
| [11-sdl3-mirror](11-sdl3-mirror/README.md) | Manual mirror using production capture and renderer adapters; native pixel checks and physical camera/display benchmark. |
| [12-interactive](12-interactive/README.md) | Integrated gallery/mirror transitions with simulated keyboard or timed presence, camera fallback and native synthetic checks. |
| [14-motion-integration](14-motion-integration/README.md) | Physical validation procedure for the opt-in real motion application, sequential capture profiles and failure recovery. |
| [15-opencv](15-opencv/README.md) | OpenCV environment, isolated synthetic foreground operators and process-memory measurements. |

The other prototypes are not part of the production entry point (`python -m art_mirror`). See [validation](../docs/validation.md) for results and limitations.
