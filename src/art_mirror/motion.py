"""Reference frame differencing and optional backend selection."""

from dataclasses import dataclass
from typing import Optional, Tuple

from .capture import VideoFrame


def validate_sampling(frame: VideoFrame, width: int, height: int) -> None:
    if (type(width) is not int or type(height) is not int
            or not (0 < width <= frame.width and 0 < height <= frame.height)):
        raise ValueError("Analysis dimensions must fit within source frame")


def sample_luminance(frame: VideoFrame, width: int, height: int) -> bytes:
    """Nearest-neighbor luminance sampling of RGBA, respecting source pitch."""
    validate_sampling(frame, width, height)
    columns = [(x * frame.width // width) * 4 for x in range(width)]
    pixels = frame.pixels
    result = bytearray()
    for y in range(height):
        row = (y * frame.height // height) * frame.pitch
        for x in columns:
            i = row + x
            result.append((77 * pixels[i] + 150 * pixels[i + 1] + 29 * pixels[i + 2]) >> 8)
    return bytes(result)


@dataclass(frozen=True)
class MotionSample:
    changed_percent: float
    mean_difference: float
    mean_brightness_shift: float
    bounds: Optional[Tuple[int, int, int, int]]


def validate_comparison(previous: bytes, current: bytes, width: int, height: int,
                        threshold: int) -> None:
    if (type(width) is not int or type(height) is not int or width <= 0 or height <= 0
            or len(previous) != width * height or len(current) != len(previous)):
        raise ValueError("Sample dimensions do not match")
    if type(threshold) is not int or not 1 <= threshold <= 255:
        raise ValueError("Pixel threshold must be an integer from 1 to 255")


def compare_luminance(previous: bytes, current: bytes, width: int, height: int,
                      *, threshold: int = 20) -> MotionSample:
    """Report changes, not distance or person identity; bounds are inclusive."""
    validate_comparison(previous, current, width, height, threshold)
    changed = difference_sum = shift_sum = 0
    left, top, right, bottom = width, height, -1, -1
    for i, (before, after) in enumerate(zip(previous, current)):
        signed = after - before
        delta = abs(signed)
        difference_sum += delta
        shift_sum += signed
        if delta >= threshold:
            changed += 1
            y, x = divmod(i, width)
            left, top = min(left, x), min(top, y)
            right, bottom = max(right, x), max(bottom, y)
    count = len(current)
    return MotionSample(100 * changed / count, difference_sum / count, shift_sum / count,
                        (left, top, right, bottom) if changed else None)


def load_backend(name: str):
    """Return sampling/comparison functions and an optional dependency version."""
    if name == "python":
        return sample_luminance, compare_luminance, None
    if name == "numpy":
        try:
            from . import motion_numpy
        except ImportError as error:
            raise ValueError("NumPy backend unavailable; use --backend python or install NumPy "
                             "in the selected Python environment") from error
        return motion_numpy.sample_luminance, motion_numpy.compare_luminance, motion_numpy.VERSION
    raise ValueError(f"Unknown motion backend: {name}")
