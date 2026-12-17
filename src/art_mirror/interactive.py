"""Single-renderer gallery/mirror composition for simulated presence."""

import logging
import math
import time
from typing import Callable, Optional, Protocol

from .app import GalleryPlayback
from .capture import Capture, CaptureError
from .gallery import Gallery
from .renderer import Renderer, RendererError, VideoRenderer
from .state_machine import Mode, Presence, StateMachine

LOG = logging.getLogger(__name__)
GALLERY_POLL_SECONDS = 0.1
CAMERA_POLL_SECONDS = 0.005
FRAME_TIMEOUT_SECONDS = 3.0


class InteractiveQuit(Exception):
    """A quit request delivered by the event pump."""


class InteractiveRenderer(Renderer, VideoRenderer, Protocol):
    """One renderer that supports artwork and video presentation."""


class InteractiveApplication:
    """Run both modes with fresh simulated observations and on-demand video."""

    def __init__(
        self, gallery: Gallery, renderer: InteractiveRenderer, capture: Capture,
        interval_seconds: float, *,
        observe: Callable[[float], Presence],
        pump: Callable[[bool], None],
        state_machine: Optional[StateMachine] = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._renderer = renderer
        self._capture = capture
        self._observe = observe
        self._pump = pump
        self._state = state_machine if state_machine is not None else StateMachine()
        self._clock, self._sleep = clock, sleep
        self._playback = GalleryPlayback(gallery, renderer, interval_seconds, clock)
        self._camera_active = False
        self._camera_failed = False
        self._last_frame = 0.0

    def run(self, duration: float) -> int:
        """Return 0 on completion/quit, 130 on interrupt or 1 on renderer failure."""
        if not math.isfinite(duration) or duration <= 0:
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

    def _open_camera(self) -> None:
        # Claim cleanup responsibility before initialization can partially fail.
        self._camera_active = True
        self._capture.initialize()
        self._last_frame = self._clock()

    def _close_camera(self) -> None:
        if self._camera_active:
            self._camera_active = False
            self._capture.shutdown()
            LOG.info("Camera closed")

    def _run_session(self, duration: float) -> None:
        started = self._clock()
        end = started + duration
        deadline = self._playback.show_next()
        while self._clock() < end:
            previous = self._state.mode
            frame = None
            try:
                self._pump(self._camera_active)
                presence = self._observe(self._clock() - started)
                if (previous is Mode.GALLERY and presence is Presence.PRESENT
                        and not self._camera_active and not self._camera_failed):
                    self._open_camera()
                if self._camera_active:
                    frame = self._capture.read_frame()
                now = self._clock()
                presence = self._observe(now - started)
                if now >= end:
                    return
                if self._camera_active:
                    if frame is not None:
                        self._last_frame = now
                    elif now - self._last_frame >= FRAME_TIMEOUT_SECONDS:
                        raise CaptureError("No camera frame received for three seconds")
                if previous is Mode.GALLERY and presence is not Presence.PRESENT:
                    self._close_camera()
                    frame = None

                # Entry confirmation is evaluated only with newly acquired video;
                # an opened camera with no frames is not a usable mirror.
                if frame is not None or previous is Mode.MIRROR or not self._camera_active:
                    self._state.update(
                        presence, camera_available=self._camera_active, now=now
                    )
            except CaptureError as error:
                LOG.warning("Camera unavailable; continuing gallery: %s", error)
                self._camera_failed = True
                self._state.update(Presence.UNKNOWN, camera_available=False, now=self._clock())
                self._close_camera()
                frame = None

            mode = self._state.mode
            if mode is not previous:
                LOG.info("Mode changed: %s -> %s", previous.value, mode.value)
                if mode is Mode.GALLERY:
                    self._close_camera()
                    deadline = self._playback.restore()
                else:
                    deadline = None

            if mode is Mode.MIRROR and frame is not None:
                self._renderer.present_frame(frame)
            elif mode is Mode.GALLERY and deadline is not None and self._clock() >= deadline:
                deadline = self._playback.show_next()

            # Never retain a frame while waiting for another.
            del frame
            if self._camera_active:
                self._sleep(CAMERA_POLL_SECONDS)
            else:
                delay = min(GALLERY_POLL_SECONDS, max(0.0, end - self._clock()))
                if deadline is not None:
                    delay = min(delay, max(0.0, deadline - self._clock()))
                if delay > 0:
                    self._sleep(delay)
