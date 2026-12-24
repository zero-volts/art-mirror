"""Hardware-independent presentation mode transitions."""

import math
from enum import Enum
from typing import Optional


class Mode(Enum):
    GALLERY = "gallery"
    MIRROR = "mirror"


class Presence(Enum):
    PRESENT = "present"
    ABSENT = "absent"
    UNKNOWN = "unknown"


def _finite_number(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} must be a finite number") from error
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


def _positive_seconds(value: float, name: str) -> float:
    result = _finite_number(value, name)
    if result <= 0:
        raise ValueError(f"{name} must be positive")
    return result


class StateMachine:
    """Confirm mode transitions from fresh observations and monotonic time.

    Call update once per fresh detector observation, or immediately on camera
    failure. Replaying a cached observation as fresh is not supported. A gap
    longer than the configured maximum breaks a pending confirmation.
    An optional gallery-only miss budget tolerates isolated ABSENT samples;
    a positive sample is always required to confirm entry.
    UNKNOWN cancels confirmation without asserting absence or presence;
    sustained detector-loss recovery is an integration-level policy.
    """

    def __init__(
        self,
        *,
        presence_seconds: float = 1.0,
        absence_seconds: float = 4.0,
        max_observation_gap_seconds: float = 0.5,
        entry_allowed_misses: int = 0,
    ) -> None:
        self._presence_seconds = _positive_seconds(presence_seconds, "presence_seconds")
        self._absence_seconds = _positive_seconds(absence_seconds, "absence_seconds")
        self._max_gap = _positive_seconds(
            max_observation_gap_seconds, "max_observation_gap_seconds"
        )
        if type(entry_allowed_misses) is not int or entry_allowed_misses < 0:
            raise ValueError("entry_allowed_misses must be a nonnegative integer")
        self._entry_allowed_misses = entry_allowed_misses
        self._entry_misses = 0
        self._mode = Mode.GALLERY
        self._confirmation_started: Optional[float] = None
        self._last_update: Optional[float] = None
        self._last_confirmation_reset_reason: Optional[str] = None

    @property
    def mode(self) -> Mode:
        """The currently requested presentation mode."""
        return self._mode

    @property
    def confirmation_started_at(self) -> Optional[float]:
        """Read-only start of the current confirmation."""
        return self._confirmation_started

    @property
    def last_confirmation_reset_reason(self) -> Optional[str]:
        """Reason an existing confirmation was interrupted by the last update."""
        return self._last_confirmation_reset_reason

    def update(self, presence: Presence, *, camera_available: bool, now: float) -> Mode:
        """Apply a fresh observation and return the requested mode.

        now is a nonnegative monotonic timestamp in seconds supplied by the
        caller. camera_available means live video is usable, not merely that
        a device was enumerated.
        """
        now = _finite_number(now, "now")
        if now < 0 or (self._last_update is not None and now < self._last_update):
            raise ValueError("now must be nonnegative and nondecreasing")
        if not isinstance(presence, Presence):
            raise ValueError("presence must be a Presence observation")
        if not isinstance(camera_available, bool):
            raise ValueError("camera_available must be a bool")

        self._last_confirmation_reset_reason = None
        # A stale confirmation cannot be completed by a single later sample.
        if self._last_update is not None and now > self._last_update + self._max_gap:
            if self._confirmation_started is not None:
                self._last_confirmation_reset_reason = "observation_gap"
            self._confirmation_started = None
            self._entry_misses = 0
        self._last_update = now

        # Video failure overrides both detection and confirmation timing.
        if not camera_available:
            if self._confirmation_started is not None:
                self._last_confirmation_reset_reason = "camera_unavailable"
            self._mode = Mode.GALLERY
            self._confirmation_started = None
            self._entry_misses = 0
            return self._mode

        if self._mode is Mode.GALLERY:
            required, delay, target = Presence.PRESENT, self._presence_seconds, Mode.MIRROR
        else:
            required, delay, target = Presence.ABSENT, self._absence_seconds, Mode.GALLERY

        if presence is not required:
            if (self._mode is Mode.GALLERY and presence is Presence.ABSENT
                    and self._confirmation_started is not None
                    and self._entry_misses < self._entry_allowed_misses):
                self._entry_misses += 1
                return self._mode
            if self._confirmation_started is not None:
                self._last_confirmation_reset_reason = presence.value
            self._confirmation_started = None
            self._entry_misses = 0
        elif self._confirmation_started is None:
            self._confirmation_started = now
            self._entry_misses = 0
        elif now >= self._confirmation_started + delay:
            self._mode = target
            self._confirmation_started = None
            self._entry_misses = 0
        return self._mode
