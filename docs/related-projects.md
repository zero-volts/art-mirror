# Related Projects and Feature Research

Research snapshot: 2026-12-17. This is a set of references and candidate
experiments, not proof of market novelty, a dependency selection, or a new
release commitment. External features are based on published descriptions;
none of these projects has been installed or benchmarked for this review.

## Scope and positioning

Art Mirror combines an always-available local art gallery with a camera-based
video reflection when someone approaches. It uses a normal HDMI display
rather than requiring a two-way mirror. Its design target is Raspberry Pi
Zero 2 W; the current physical test device is a Pi 3B+ with a Logitech C920.
SDL3 handles capture and presentation, and OpenCV handles local detection.
The target hardware, reliability and distance acceptance still require
validation. Camera frames are not stored or transmitted.

## Smart mirrors

| Reference | Relevant features | Lessons for Art Mirror |
|---|---|---|
| [MagicMirror²](https://github.com/MagicMirrorOrg/MagicMirror), [Raspberry Pi construction guide](https://www.raspberrypi.com/tutorials/how-to-build-a-super-slim-smart-mirror/) | Optical two-way mirror, modular information display | Optional widgets and independent providers; do not replace direct SDL rendering with Electron. |
| [MMM-Remote-Control](https://github.com/Jopyth/MMM-Remote-Control) | Browser-based management, control API, mobile access | Shared validated actions, local settings and optional pairing UX; no public unauthenticated administration. |
| [Shinao/SmartMirror](https://github.com/Shinao/SmartMirror) | Python/OpenCV gesture detection; Node.js UI; lighting calibration | Explicit gesture activation and tuning; evaluate current algorithms rather than adopt the old OpenCV implementation. |
| [Evan Cohen's Smart Mirror](https://docs.smart-mirror.io/) | Voice interaction and webcam-assisted smart mirror | Evaluate voice commands after local control is established. |

## Digital frames and constrained hardware

| Reference | Relevant features | Lessons for Art Mirror |
|---|---|---|
| [raspi-photo-frame](https://github.com/seizu-dev/raspi-photo-frame) | Author targets Zero 2 W with SDL2/KMSDRM, Immich, touch and PIR | Closely related low-resource gallery deployment; inspect mode configuration, caching and touch architecture. This does not establish Art Mirror's Zero 2 W performance. |
| [picframe3](https://github.com/sapnho/Digital-Picture-Frame-Pi-2026) | Direct DRM/KMS graphics, local web UI, MQTT/Home Assistant and service deployment | Dedicated startup, recovery, integrations and local management; a distinct graphics implementation, not a reason to migrate SDL3. |
| [picture-frame](https://github.com/MateEke/picture-frame) | Web management, uploads, Immich, MQTT and motion-related display control | Useful product UX and optional content providers. |
| [Openframe](https://openframeproject.github.io/) | Open digital-art display platform, web app, API and format plugins | Content distribution, multiple devices, extensible artwork formats. Verify service status before considering any dependency. |
| [cam_overlay](https://github.com/meekys/cam_overlay) | V4L2 camera presentation with image overlay and GPU-oriented processing | Reference for video overlay and potential low-level profiling, only if SDL3 performance requires further investigation. |

The [Raspberry Pi forum discussion about mirrored video](https://forums.raspberrypi.com/viewtopic.php?t=228880)
also illustrates the difference between horizontal and vertical camera
flipping. It is historical guidance, not a recommendation to adopt the old
raspivid stack.

## Interactive art and camera mirrors

These precedents demonstrate that motion-triggered art-to-camera interaction
and transformed reflections are not new concepts in themselves.

- [myParticipation=myMagritte (2008)](https://www.03051971.com/lightbox/r1.html):
  viewer motion incorporates live video into a painting; the painting returns
  about five seconds after movement ceases. Particularly close conceptual
  precedent, although not a general-purpose Raspberry Pi gallery.
- [Mirror Mirror, Impossible Arts](https://www.impossible.org.uk/installation/mirror-mirror/):
  a picture frame embeds a camera and reacts to someone stopping in front of it.
- [False Mirror](https://kelseyleuenberger.com/false-mirror):
  interactive installation switches from an ambient artwork to several
  reactions, including live video, when a visitor raises a phone.
- [Infinite Reflections](https://studioexpanse.com/infinite-reflections):
  Pi-based video infinity mirrors with a local website and downloadable art;
  Panoptes switches from ambient animation to imagery derived from the viewer's
  eyes, using additional desktop processing. Not a low-resource reference.
- [NeoPixel LED Mirror](https://magazine.raspberrypi.com/articles/neopixel-led-mirror):
  a Raspberry Pi camera-based pixelated reflection on an LED grid.
- [D.I.G.I.T.](https://www.designboom.com/technology/d-i-g-i-t-digital-mirror-display-by-teehanlax-labs-11-24-2013/):
  Raspberry Pi and Arduino installation turns viewer motion into a segmented
  symbolic silhouette.
- [Digital Mirror](https://github.com/tejj003/Digital-Mirror):
  a browser-based generative portrait that reacts to camera input.

## Candidate ideas for later evaluation

All ideas require an explicit scope decision, separate acceptance criteria
and a hardware-appropriate benchmark. Effort is a preliminary estimate.

| Candidate | Relative effort | Priority and constraints |
|---|---|---|
| Configurable digital mat | Low | User-selected future feature (FR-16). Gallery-only color and margins with existing fit modes and no-mat compatibility. |
| Ambient-adaptive display brightness | Low–medium | User-selected future feature (FR-17). Evaluate monitor backlight control, manual override and optional ambient sensor; distinct from camera illumination. |
| Guided proximity calibration | Low–medium | High practical value. Wizard for empty scene, far and near trials; numeric foreground scores and recommended threshold if observations separate reliably. No video sent to phone; no claim of true metric distance. Save per camera/installation and allow reset. |
| Local mobile administration and artwork management | Medium | Existing FR-12. Upload/delete/select authorized artwork, preview settings, camera profile selection, diagnostics, optional QR onboarding. Shared validated controls; no arbitrary shell. |
| Scheduled collections and display hours | Low–medium | Useful for gallery-first use. Time-of-day playlists and optional quiet hours; preserve offline playback. |
| Home Assistant/MQTT bridge | Medium | Evaluate before a dedicated Alexa integration. Expose state and a small set of authorized actions; no camera frames, no mandatory broker. |
| Adaptive camera quality and lighting | Medium | Existing FR-11/T18 complement. Compare light/exposure and mode profiles, then evaluate optional quality fallback based on measured frame rate and processing time. Keep user-selected modes available. |
| Art reflection mode | Medium | Optional third presentation mode: posterization, edges, monochrome, pixel art or palette mapping derived from the currently selected artwork. Try low-cost OpenCV processing first; retain the normal mirror and clean gallery. Do not reproduce a specific artwork or store camera frames. |
| Shared collections / multiple frames | Medium–high | Extension to FR-13. Owner-operated content service with local cache; offline fallback, bounded downloads, optional synchronization. |
| Intentional gestures and interactive artwork | Medium–high | FR-14. Start with a deliberate gesture invoking one approved action; only process gestures when needed. More advanced effects require measured FPS and accuracy. |
| AI-generated live portraits or cloud inference | High | Not a baseline feature. Avoid mandatory network, cloud camera upload, identity recognition or heavy inference on Zero 2 W; only reconsider an optional experiment if evidence and privacy requirements justify it. |

A possible product distinction is the combination of a conventional display,
gallery-first behavior, optional art-aware reflection, on-device calibration,
offline operation and low-resource deployment. The underlying ideas have
precedents; this review does not establish that the combination is unique.

## Next steps

The existing T12–T15 stability and dedicated-device tasks remain the priority.
Use the references above when evaluating the optional FR-10–17/T19–26
backlog. Treat additional candidates as research proposals, not approved
requirements. Favor calibration and local management before optional artistic
effects, remote services or voice control. Avoid architectural migration or
new dependencies without target-device evidence.
