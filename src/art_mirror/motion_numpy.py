"""Optional vectorized motion math equivalent to the Python reference."""

import numpy as np

from .capture import VideoFrame
from .motion import MotionSample, validate_sampling, validate_comparison

VERSION = np.__version__


def sample_luminance(frame: VideoFrame, width: int, height: int) -> bytes:
    """Sample the same coordinates and use the same integer RGB weights."""
    validate_sampling(frame, width, height)
    # View the owned frame without copying the entire image, including padded rows.
    rgba = np.ndarray((frame.height, frame.width, 4), dtype=np.uint8,
                      buffer=frame.pixels, strides=(frame.pitch, 4, 1))
    rows = np.arange(height, dtype=np.intp) * frame.height // height
    columns = np.arange(width, dtype=np.intp) * frame.width // width
    rgb = rgba[rows[:, None], columns[None, :], :3].astype(np.uint16)
    # The maximum weighted sum is 65280, within unsigned 16-bit range.
    luminance = (rgb[..., 0] * np.uint16(77)
                 + rgb[..., 1] * np.uint16(150)
                 + rgb[..., 2] * np.uint16(29)) >> 8
    return luminance.astype(np.uint8).tobytes()


def compare_luminance(previous: bytes, current: bytes, width: int, height: int,
                      *, threshold: int = 20) -> MotionSample:
    """Compute the same signed differences, threshold and inclusive bounds."""
    validate_comparison(previous, current, width, height, threshold)
    before = np.frombuffer(previous, dtype=np.uint8).astype(np.int16)
    after = np.frombuffer(current, dtype=np.uint8).astype(np.int16)
    signed = after - before
    delta = np.abs(signed)
    mask = (delta >= threshold).reshape(height, width)
    changed = int(np.count_nonzero(mask))
    bounds = None
    if changed:
        ys = np.flatnonzero(mask.any(axis=1))
        xs = np.flatnonzero(mask.any(axis=0))
        bounds = (int(xs[0]), int(ys[0]), int(xs[-1]), int(ys[-1]))
    count = len(current)
    return MotionSample(100 * changed / count, int(delta.sum(dtype=np.int64)) / count,
                        int(signed.sum(dtype=np.int64)) / count, bounds)
