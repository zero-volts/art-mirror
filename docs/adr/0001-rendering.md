# ADR-0001 — Desktop Graphics Initially, Dedicated Mode Later

**Status:** accepted (2026-12-15). The graphics profile decision does not yet certify final deployment.  
**Context:** Pi 3B+ with 1 GB RAM, an existing 64-bit Raspberry Pi OS desktop installation and an HDMI monitor. The minimum design target is Zero 2 W (512 MB). The goal is a lightweight dedicated device without a full desktop.

## Alternatives

1. SDL2 (via PySDL2 in the spike) on the installed desktop: easier development and debugging, but the desktop consumes resources.
2. PySDL2 via SDL2/KMSDRM directly from the console: avoids the desktop; requires checking backend availability, session/VT and DRM device permissions.
3. A minimal dedicated graphical session: an alternative if direct output is not viable, requiring somewhat more infrastructure than KMSDRM.

## Decision

Keep the existing desktop during development and use SDL2 with the environment's native backend: Cocoa on Mac, Wayland on Pi. For dedicated deployment, prioritize direct KMSDRM output and Raspberry Pi OS Lite, with a minimal graphical session as a fallback if necessary. The direct output test and desktop recovery support this decision. Select the backend through environment configuration rather than business logic or Raspberry Pi model-specific branches.

The prototype verified KMSDRM on the installed OS, **not a Lite installation**. OS reinstallation and changes to the boot target are outside this validation. Output rotation, permissions, system memory, stability and automatic startup must be validated in later tasks.

## Preliminary Evidence (2026-12-15)

The same prototype ran on Pi 3B+ with Wayland/OpenGL (900×1600) and KMSDRM/OpenGL (1600×900), both accelerated. The KMSDRM process recorded 98.1 MiB RSS, a peak of 108.7 MiB, an average loading time of 125.50 ms and weighted idle CPU of approximately 1.65% of one core. The backend change showed favorable results without the desktop, but direct output loses the portrait orientation configured in Wayland. HDMI display and successful desktop restoration were confirmed. The timing of the available RAM/swap measurement (624 MiB, identical to preflight) remains unclear, and direct output rotation still needs to be validated. Full dedicated deployment and Zero 2 W support cannot yet be claimed.

## Consequences and Verification

- Allows independent validation of graphics profiles using current hardware.
- KMSDRM is verified on this 64-bit Pi 3B+; its availability across all builds, operating systems and models is not guaranteed.
- Measure system-wide memory, timings and stability of final deployment in T04/T13; do not attribute RAM savings to KMSDRM without comparative evidence.
- Document desktop recovery before modifying startup.

## References

- https://wiki.libsdl.org/SDL2/FAQUsingSDL
- https://forums.raspberrypi.com/viewtopic.php?t=352136
- https://forums.raspberrypi.com/viewtopic.php?t=352136&start=25 (Zero 2 W, Bookworm Lite execution report)
- https://forums.raspberrypi.com/viewtopic.php?t=367519 (KMSDRM backend limitations and requirements)
