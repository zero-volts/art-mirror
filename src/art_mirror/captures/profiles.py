"""Rank advertised camera modes without loading a native camera library."""

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import Iterable, Optional, Tuple

from ..capture import CaptureError


class CameraProfile(Enum):
    AUTO = "auto"
    LIGHTWEIGHT = "lightweight"


@dataclass(frozen=True)
class CameraMode:
    """An advertised mode; preserve its exact rate and colorspace for opening."""

    width: int
    height: int
    encoding: str
    fps_numerator: int
    fps_denominator: int
    colorspace: int = 0

    @property
    def fps(self) -> Optional[Fraction]:
        """Return the exact positive frame rate, or None if unspecified."""
        if self.fps_numerator <= 0 or self.fps_denominator <= 0:
            return None
        return Fraction(self.fps_numerator, self.fps_denominator)


_MIN_WIDTH, _MIN_HEIGHT = 320, 180
_MIN_FPS, _TARGET_FPS = 10, 15
_HD = (1280, 720)
_VGA = (640, 480)
_SUPPORTED_ENCODINGS = frozenset(("YUY2", "MJPG"))


def _encoding_rank(mode: CameraMode) -> int:
    # Prefer the measured VGA raw path for smaller modes and MJPG above VGA.
    preferred = "YUY2" if mode.width <= 640 and mode.height <= 480 else "MJPG"
    return int(mode.encoding != preferred)


def _rank_key(mode: CameraMode, fps: Fraction) -> tuple:
    size = (mode.width, mode.height)
    if fps == _TARGET_FPS and size == _HD:
        priority = 0
    elif fps == _TARGET_FPS and size == _VGA:
        priority = 1
    else:
        priority = 2
    return (priority, -fps, -(mode.width * mode.height), _encoding_rank(mode),
            -mode.width, -mode.height, mode.colorspace,
            mode.fps_numerator, mode.fps_denominator)


def rank_modes(
    modes: Iterable[CameraMode],
    profile: CameraProfile = CameraProfile.AUTO,
) -> Tuple[CameraMode, ...]:
    """Return eligible native modes in deterministic preference order.

    Unknown encodings and modes outside the initial resource budget are not
    selectable. The input capabilities themselves are not changed.
    """
    if profile is CameraProfile.AUTO:
        max_width, max_height = _HD
    elif profile is CameraProfile.LIGHTWEIGHT:
        max_width, max_height = _VGA
    else:
        raise ValueError("Unsupported camera profile")

    eligible = []
    for mode in modes:
        if not (_MIN_WIDTH <= mode.width <= max_width
                and _MIN_HEIGHT <= mode.height <= max_height
                and mode.encoding in _SUPPORTED_ENCODINGS):
            continue
        fps = mode.fps
        if fps is None or not _MIN_FPS <= fps <= _TARGET_FPS:
            continue
        eligible.append((_rank_key(mode, fps), mode))

    # The sort key includes every distinguishing mode field (encoding rank
    # distinguishes the two supported formats at identical dimensions).
    eligible.sort(key=lambda entry: entry[0])
    return tuple(mode for _, mode in eligible)


def select_mode(
    modes: Iterable[CameraMode],
    profile: CameraProfile = CameraProfile.AUTO,
) -> CameraMode:
    """Select the preferred advertised mode or raise a clear capture error."""
    ranked = rank_modes(modes, profile)
    if not ranked:
        raise CaptureError(
            f"No supported camera mode for profile {profile.value}: "
            "requires YUY2 or MJPG at 10–15 FPS within the profile resolution limits"
        )
    return ranked[0]
