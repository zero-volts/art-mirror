"""Experimental NumPy motion profiles; camera coordinates, not metric distance."""

from dataclasses import dataclass
from typing import Tuple

import numpy as np

from .capture import VideoFrame
from .motion import validate_comparison, validate_sampling


@dataclass(frozen=True)
class SpatialProfile:
    name: str
    grid_width: int
    grid_height: int
    roi: Tuple[int, int, int, int]  # Half-open coordinates within the sampling grid.
    tile_size: int
    tile_percent: float
    changed_percent: float
    min_connected_tiles: int

    @property
    def width(self):
        return self.roi[2] - self.roi[0]

    @property
    def height(self):
        return self.roi[3] - self.roi[1]


ENTRY = SpatialProfile("entry", 80, 60, (10, 10, 70, 50), 10, 20, 20, 4)
MAINTENANCE = SpatialProfile("maintenance", 160, 120, (0, 0, 160, 120), 20, 20, 5, 1)
PROFILES = {"entry": ENTRY, "maintenance": MAINTENANCE}


@dataclass(frozen=True)
class TileMotion:
    changed_percent: float
    active_tiles: int
    connected_tiles: int
    positive: bool


@dataclass(frozen=True)
class SpatialMotion:
    brightness_offset: int
    raw: TileMotion
    compensated: TileMotion


def sample_region(frame: VideoFrame, profile: SpatialProfile) -> bytes:
    """Sample only ROI coordinates without allocating a full luminance image."""
    validate_sampling(frame, profile.grid_width, profile.grid_height)
    x0, y0, x1, y1 = profile.roi
    rgba = np.ndarray((frame.height, frame.width, 4), dtype=np.uint8,
                      buffer=frame.pixels, strides=(frame.pitch, 4, 1))
    rows = np.arange(y0, y1, dtype=np.intp) * frame.height // profile.grid_height
    cols = np.arange(x0, x1, dtype=np.intp) * frame.width // profile.grid_width
    rgb = rgba[rows[:, None], cols[None, :], :3].astype(np.uint16)
    luminance = (rgb[..., 0] * 77 + rgb[..., 1] * 150 + rgb[..., 2] * 29) >> 8
    return luminance.astype(np.uint8).tobytes()


def largest_component(active) -> int:
    """Largest four-connected component of a small Boolean tile grid."""
    remaining = set(zip(*np.nonzero(active)))
    largest = 0
    while remaining:
        pending = [remaining.pop()]
        size = 0
        while pending:
            y, x = pending.pop()
            size += 1
            for adjacent in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if adjacent in remaining:
                    remaining.remove(adjacent)
                    pending.append(adjacent)
        largest = max(largest, size)
    return largest


def summarize_mask(mask, profile: SpatialProfile) -> TileMotion:
    tile = profile.tile_size
    counts = mask.reshape(profile.height // tile, tile,
                          profile.width // tile, tile).sum(axis=(1, 3))
    active = counts * 100 >= profile.tile_percent * tile * tile
    changed = 100 * int(np.count_nonzero(mask)) / mask.size
    connected = largest_component(active)
    return TileMotion(changed, int(active.sum()), connected,
                      changed >= profile.changed_percent and connected >= profile.min_connected_tiles)


def compare_regions(previous: bytes, current: bytes, profile: SpatialProfile,
                    *, threshold: int = 20) -> SpatialMotion:
    """Compare raw and median-offset corrected differences on the same samples.

    Compensation assumes an approximately uniform additive exposure change.
    It cannot distinguish all lighting changes from motion, especially when
    a moving foreground occupies most of the region.
    """
    validate_comparison(previous, current, profile.width, profile.height, threshold)
    signed = (np.frombuffer(current, dtype=np.uint8).astype(np.int16)
              - np.frombuffer(previous, dtype=np.uint8).astype(np.int16))
    # Median resists localized changes; signed values remain in int16 range.
    offset = int(np.median(signed))
    raw = (np.abs(signed) >= threshold).reshape(profile.height, profile.width)
    corrected = (np.abs(signed - offset) >= threshold).reshape(profile.height, profile.width)
    return SpatialMotion(offset, summarize_mask(raw, profile), summarize_mask(corrected, profile))
