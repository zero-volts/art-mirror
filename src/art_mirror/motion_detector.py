"""Mode-dependent motion detection using the optional NumPy spatial backend."""

from dataclasses import replace
import math
from typing import Optional

from .capture import VideoFrame
from .detection import DetectorError, PresenceObservation
from .state_machine import Mode, Presence

NANOSECONDS = 1_000_000_000


def _number(value, name, minimum, maximum):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not minimum <= value <= maximum or not math.isfinite(value)):
        raise ValueError(f"{name} must be a finite number from {minimum} to {maximum}")
    return float(value)


class MotionDetector:
    """Produce presence observations without owning capture, timing confirmation or rendering.

    The accepted entry threshold is provisional. The application passes the
    current presentation mode and independently decides when to transition.
    """

    def __init__(self, *, entry_motion_percent: float = 18,
                 maintenance_motion_percent: float = 5,
                 pixel_threshold: int = 20, analysis_fps: float = 4,
                 max_observation_gap_seconds: float = 0.5,
                 compensate_brightness: bool = True) -> None:
        entry = _number(entry_motion_percent, "Entry motion percent", 0.01, 100)
        maintenance = _number(maintenance_motion_percent, "Maintenance motion percent", 0.01, 100)
        fps = _number(analysis_fps, "Analysis FPS", 1, 60)
        gap = _number(max_observation_gap_seconds, "Maximum observation gap", 0.001, 60)
        if 1 / fps > gap:
            raise ValueError("Analysis period must not exceed the maximum observation gap")
        if type(pixel_threshold) is not int or not 1 <= pixel_threshold <= 255:
            raise ValueError("Pixel threshold must be an integer from 1 to 255")
        if type(compensate_brightness) is not bool:
            raise ValueError("Brightness compensation must be a bool")

        try:
            from .motion_spatial import ENTRY, MAINTENANCE, compare_regions, sample_region
        except ImportError as error:
            raise DetectorError("NumPy spatial motion backend unavailable") from error

        self._profiles = {
            Mode.GALLERY: replace(ENTRY, changed_percent=entry),
            Mode.MIRROR: replace(MAINTENANCE, changed_percent=maintenance),
        }
        self._sample_region = sample_region
        self._compare_regions = compare_regions
        self._period_ns = round(NANOSECONDS / fps)
        self._max_gap_ns = round(NANOSECONDS * gap)
        self._pixel_threshold = pixel_threshold
        self._compensate = compensate_brightness
        self.reset()

    def reset(self) -> None:
        self._last_frame_ns = None
        self._last_sample_ns = None
        self._next_sample_ns = None
        self._context = None
        self._previous = None

    def observe(self, frame: VideoFrame, *, mode: Mode) -> Optional[PresenceObservation]:
        if not isinstance(mode, Mode):
            raise ValueError("Expected a presentation Mode")
        now = frame.received_at_ns
        if self._last_frame_ns is not None and now <= self._last_frame_ns:
            # Duplicate or out-of-order input cannot count as fresh evidence.
            return None
        self._last_frame_ns = now
        context = (mode, frame.width, frame.height, frame.pixel_format)
        if context != self._context:
            # Never compare different geometry or Entry against Maintenance.
            self._context = context
            self._previous = None
            self._last_sample_ns = None
            self._next_sample_ns = now

        if now < self._next_sample_ns:
            return None

        # Fixed cadence: skip overdue slots rather than replaying a frame.
        missed = (now - self._next_sample_ns) // self._period_ns
        self._next_sample_ns += (missed + 1) * self._period_ns
        if self._last_sample_ns is not None and now - self._last_sample_ns > self._max_gap_ns:
            self._previous = None
        self._last_sample_ns = now
        profile = self._profiles[mode]
        if frame.width < profile.grid_width or frame.height < profile.grid_height:
            self._previous = None
            return PresenceObservation(Presence.UNKNOWN, now)

        try:
            current = self._sample_region(frame, profile)
            if self._previous is None:
                result = Presence.UNKNOWN
            else:
                motion = self._compare_regions(self._previous, current, profile,
                                               threshold=self._pixel_threshold)
                selected = motion.compensated if self._compensate else motion.raw
                result = Presence.PRESENT if selected.positive else Presence.ABSENT
        except (ValueError, RuntimeError) as error:
            # Invalid backend output must not poison the next comparison.
            self._previous = None
            raise DetectorError("Motion analysis failed") from error
        self._previous = current
        return PresenceObservation(result, now)
