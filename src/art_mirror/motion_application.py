"""Gallery and mirror orchestration using real, fresh detector observations."""

import logging
import math
import time
from typing import Callable, Optional

from .app import GalleryPlayback
from .capture import Capture, CaptureError
from .detection import DetectorError, FramePresenceDetector
from .gallery import Gallery
from .interactive import (InteractiveQuit, InteractiveRenderer, CAMERA_POLL_SECONDS,
                          FRAME_TIMEOUT_SECONDS, GALLERY_POLL_SECONDS)
from .renderer import RendererError
from .state_machine import Mode, Presence, StateMachine

LOG = logging.getLogger(__name__)
DETECTOR_TIMEOUT_SECONDS = 3.0


class MotionApplication:
    """Keep one capture session at a time; switch modes without recreating the display."""

    def __init__(
        self, gallery: Gallery, renderer: InteractiveRenderer,
        capture_factory: Callable[[Mode], Capture], detector: Optional[FramePresenceDetector],
        interval_seconds: float, *,
        pump: Callable[[Optional[Capture]], None],
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._renderer = renderer
        self._capture_factory = capture_factory
        self._detector = detector
        self._pump = pump
        self._clock, self._sleep = clock, sleep
        self._playback = GalleryPlayback(gallery, renderer, interval_seconds, clock)
        self._state = StateMachine(presence_seconds=0.5, absence_seconds=4.0)
        self._capture: Optional[Capture] = None
        self._displayed_mode = Mode.GALLERY
        self._last_frame = self._last_evidence = 0.0
        self._last_observation_at = 0.0
        self._switch_started = 0.0
        self._mirror_started = 0.0
        self._mirror_frames = 0

    def run(self, duration: Optional[float] = None) -> int:
        """Run until quit or optional diagnostic duration; clean up camera first."""
        if duration is not None and (not math.isfinite(duration) or duration <= 0):
            raise ValueError("Duration must be positive and finite")
        result = 0
        try:
            self._renderer.initialize()
            self._run_session(duration)
        except InteractiveQuit:
            LOG.info("Quit requested")
        except KeyboardInterrupt:
            LOG.info("Interrupted by user")
            result = 130
        except RendererError as error:
            LOG.error("Renderer failure: %s", error)
            result = 1
        finally:
            try:
                self._close_camera()
            finally:
                try:
                    self._renderer.shutdown()
                except RendererError as error:
                    LOG.error("Renderer shutdown failure: %s", error)
                    if result == 0:
                        result = 1
        return result

    def _close_camera(self) -> None:
        if self._capture is not None:
            capture, self._capture = self._capture, None
            capture.shutdown()
            LOG.info("Camera closed")
        if self._detector is not None:
            self._detector.reset()

    def _switch_camera(self, mode: Mode) -> None:
        self._switch_started = self._clock()
        self._close_camera()
        LOG.info("Opening camera for %s", mode.value)
        # Assign before initialize so a partial failure still owns cleanup.
        self._capture = self._capture_factory(mode)
        self._capture.initialize()
        self._last_frame = self._last_evidence = self._clock()
        self._awaiting_first_frame = True
        LOG.info("Camera active (%s); local processing only", mode.value)

    def _fallback(self, error) -> None:
        LOG.warning("Motion/mirror unavailable; continuing gallery until restart: %s", error)
        self._state.update(Presence.UNKNOWN, camera_available=False, now=max(self._clock(), self._last_observation_at))
        self._close_camera()

    def _restore_gallery(self):
        elapsed = self._clock() - self._mirror_started
        LOG.info("Mirror session: frames=%d elapsed=%.2f s mean_fps=%.2f",
                 self._mirror_frames, elapsed, self._mirror_frames / max(elapsed, 0.001))
        deadline = self._playback.restore()
        self._displayed_mode = Mode.GALLERY
        LOG.info("Mode changed: mirror -> gallery")
        return deadline

    def _run_session(self, duration: Optional[float]) -> None:
        end = math.inf if duration is None else self._clock() + duration
        deadline = self._playback.show_next()
        if self._detector is not None:
            try:
                self._switch_camera(Mode.GALLERY)
            except (CaptureError, DetectorError) as error:
                self._fallback(error)

        while self._clock() < end:
            frame = None
            try:
                self._pump(self._capture)
                if self._capture is not None:
                    frame = self._capture.read_frame()
                    now = self._clock()
                    if now >= end:
                        return
                    if frame is not None:
                        self._last_frame = now
                        if self._awaiting_first_frame:
                            LOG.info("First camera frame (%s): %dx%d | switch_to_frame_ms=%.1f",
                                     self._state.mode.value, frame.width, frame.height,
                                     (now - self._switch_started) * 1000)
                            self._awaiting_first_frame = False
                        observation = self._detector.observe(frame, mode=self._state.mode)
                        if observation is not None:
                            if observation.presence is not Presence.UNKNOWN:
                                self._last_evidence = now
                            previous = self._state.mode
                            self._last_observation_at = observation.observed_at_seconds
                            mode = self._state.update(
                                observation.presence, camera_available=True,
                                now=observation.observed_at_seconds,
                            )
                            if mode is not previous:
                                # Never present the low-rate frame that triggered entry.
                                frame = None
                                if mode is Mode.GALLERY:
                                    deadline = self._restore_gallery()
                                else:
                                    LOG.info("Entry confirmed; switching to mirror capture")
                                self._switch_camera(mode)
                    if now - self._last_frame >= FRAME_TIMEOUT_SECONDS:
                        raise CaptureError("No camera frame received for three seconds")
                    if now - self._last_evidence >= DETECTOR_TIMEOUT_SECONDS:
                        raise DetectorError("No usable motion observation for three seconds")
            except (CaptureError, DetectorError) as error:
                self._fallback(error)
                frame = None
                if self._displayed_mode is Mode.MIRROR:
                    deadline = self._restore_gallery()

            if self._state.mode is Mode.MIRROR and frame is not None:
                self._renderer.present_frame(frame)
                if self._displayed_mode is Mode.GALLERY:
                    self._displayed_mode = Mode.MIRROR
                    deadline = None
                    self._mirror_started = self._clock()
                    self._mirror_frames = 0
                    LOG.info("Mode changed: gallery -> mirror | switch_to_first_present_ms=%.1f",
                             (self._mirror_started - self._switch_started) * 1000)
                self._mirror_frames += 1
            elif self._state.mode is Mode.GALLERY and deadline is not None and self._clock() >= deadline:
                deadline = self._playback.show_next()

            del frame
            delay = CAMERA_POLL_SECONDS if self._capture is not None else GALLERY_POLL_SECONDS
            if self._state.mode is Mode.GALLERY and deadline is not None:
                delay = min(delay, max(0.0, deadline - self._clock()))
            delay = min(delay, max(0.0, end - self._clock()))
            if delay > 0:
                self._sleep(delay)
