"""Detector observations shared by camera and future presence sources."""

from dataclasses import dataclass
from typing import Optional, Protocol

from .capture import VideoFrame
from .state_machine import Mode, Presence


# Camera entry confirmation and hysteresis share the same bounded miss budget.
CAMERA_ENTRY_ALLOWED_MISSES = 1


@dataclass(frozen=True)
class PresenceObservation:
    """Fresh evidence in the host monotonic clock domain, not a mode request."""

    presence: Presence
    observed_at_ns: int
    reason: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.presence, Presence):
            raise ValueError("Expected a Presence value")
        if type(self.observed_at_ns) is not int or self.observed_at_ns < 0:
            raise ValueError("Observation timestamp must be a nonnegative integer")

    @property
    def observed_at_seconds(self) -> float:
        return self.observed_at_ns / 1_000_000_000


class DetectorError(Exception):
    """A detector is unavailable or cannot process an observation."""


class FramePresenceDetector(Protocol):
    """Camera-based detection; neither owns capture nor requests mode changes."""

    def observe(self, frame: VideoFrame, *, mode: Mode) -> Optional[PresenceObservation]:
        """Return fresh evidence, or None when no new analysis was performed."""
        ...

    def reset(self) -> None:
        """Discard temporal evidence on camera restart; compatible scene calibration may persist."""
        ...
