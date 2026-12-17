"""Coordinate gallery playback, renderer events and lifecycle."""

import logging
import math
import time
from typing import Callable, Optional

from .gallery import Gallery
from .renderer import InvalidImageError, Renderer, RendererError, RendererEvent


logger = logging.getLogger(__name__)
MAX_WAIT_SECONDS = 0.25


class Application:
    """Run one gallery session using a renderer and a validated interval."""

    def __init__(
        self,
        gallery: Gallery,
        renderer: Renderer,
        interval_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._renderer = renderer
        self._clock = clock
        self._playback = GalleryPlayback(gallery, renderer, interval_seconds, clock)

    def run(self) -> int:
        """Return 0 on quit, 1 on renderer failure, or 130 on Ctrl+C."""
        exit_code = 0
        try:
            self._renderer.initialize()
            logger.info("Renderer initialized")
            self._play_gallery()
        except RendererError as error:
            logger.error("Renderer failure: %s", error)
            exit_code = 1
        except KeyboardInterrupt:
            logger.info("Interrupted by user")
            exit_code = 130
        finally:
            try:
                self._renderer.shutdown()
            except RendererError as error:
                logger.error("Renderer shutdown failure: %s", error)
                if exit_code == 0:
                    exit_code = 1

        return exit_code

    def _play_gallery(self) -> None:
        deadline = self._show_next()
        while True:
            event = self._renderer.wait_event(self._wait_timeout_ms(deadline))
            if event == RendererEvent.QUIT:
                return

            if deadline is not None and self._clock() >= deadline:
                deadline = self._show_next()

    def _wait_timeout_ms(self, deadline: Optional[float]) -> int:
        wait_seconds = MAX_WAIT_SECONDS
        if deadline is not None:
            wait_seconds = min(wait_seconds, max(0.0, deadline - self._clock()))
        # Bound before conversion and round up to avoid fractional busy polling.
        return math.ceil(wait_seconds * 1000)

    def _show_next(self) -> Optional[float]:
        return self._playback.show_next()


class GalleryPlayback:
    """Share artwork presentation and timing between application sessions."""

    def __init__(self, gallery: Gallery, renderer: Renderer, interval_seconds: float,
                 clock: Callable[[], float]) -> None:
        self._gallery = gallery
        self._renderer = renderer
        self._interval_seconds = interval_seconds
        self._clock = clock

    def restore(self) -> Optional[float]:
        """Restore the last artwork without consuming another selection."""
        current = self._gallery.current
        if current is not None:
            try:
                self._renderer.present_image(current)
            except InvalidImageError as error:
                logger.warning("Restored image unavailable: %s | %s", current, error)
                self._gallery.mark_current_invalid()
            else:
                logger.info("Image restored: %s", current)
                return self._clock() + self._interval_seconds
        return self.show_next()

    def show_next(self) -> Optional[float]:
        """Try candidates until success, or disable changes if none remain."""
        while True:
            candidate = self._gallery.next_candidate()
            if candidate is None:
                if self._gallery.current is None:
                    self._renderer.present_black()
                    logger.warning("No valid images; displaying black")
                return None

            try:
                self._renderer.present_image(candidate)
            except InvalidImageError as error:
                logger.warning("Image skipped: %s | %s", candidate, error)
                self._gallery.mark_invalid(candidate)
            else:
                deadline = self._clock() + self._interval_seconds
                self._gallery.mark_presented(candidate)
                logger.info("Image presented: %s", candidate)
                return deadline
