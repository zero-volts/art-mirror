"""Pure perimeter sampling geometry and low-resolution mat interpolation."""

from typing import NamedTuple

from .geometry import fit_size, inset_size

RGB = tuple[int, int, int]
EDGE_SAMPLE_COUNT = 16
BACKGROUND_SIZE = 64


class EdgeColors(NamedTuple):
    """Top/bottom from left to right; left/right from top to bottom."""

    top: tuple[RGB, ...]
    bottom: tuple[RGB, ...]
    left: tuple[RGB, ...]
    right: tuple[RGB, ...]


def edge_coordinates(width: int, height: int):
    """Sample the actual perimeter, including shared corner coordinates."""
    xs = [(width - 1) * i // (EDGE_SAMPLE_COUNT - 1) for i in range(EDGE_SAMPLE_COUNT)]
    ys = [(height - 1) * i // (EDGE_SAMPLE_COUNT - 1) for i in range(EDGE_SAMPLE_COUNT)]
    return ([(x, 0) for x in xs], [(x, height - 1) for x in xs],
            [(0, y) for y in ys], [(width - 1, y) for y in ys])


def smooth_edge(colors: tuple[RGB, ...]) -> tuple[RGB, ...]:
    """Suppress narrow details while preserving shared corner colors."""
    return (colors[0], *(tuple((a + 2*b + c) // 4 for a, b, c in zip(
        colors[i-1], colors[i], colors[i+1])) for i in range(1, len(colors)-1)), colors[-1])


def _interpolate(colors: tuple[RGB, ...], position: float) -> RGB:
    index = min(1.0, max(0.0, position)) * (len(colors) - 1)
    start = int(index)
    end = min(start + 1, len(colors) - 1)
    t = index - start
    return tuple(round(a + (b - a) * t) for a, b in zip(colors[start], colors[end]))


def _extended_color(edges: EdgeColors, u: float, v: float) -> RGB:
    # Outside the artwork, project onto its nearest edge. Shared corner
    # samples make the transitions between adjacent extensions continuous.
    if v <= 0:
        return _interpolate(edges.top, u)
    if v >= 1:
        return _interpolate(edges.bottom, u)
    if u <= 0:
        return _interpolate(edges.left, v)
    if u >= 1:
        return _interpolate(edges.right, v)
    # The interior is normally covered by the artwork. Blend smoothly there
    # as well, so transparent artwork cannot reveal a hard diagonal seam.
    colors = (_interpolate(edges.top, u), _interpolate(edges.bottom, u),
              _interpolate(edges.left, v), _interpolate(edges.right, v))
    weights = (1/v, 1/(1-v), 1/u, 1/(1-u))
    total = sum(weights)
    return tuple(round(sum(color[i]*weight for color, weight in zip(colors, weights))/total)
                 for i in range(3))


def background_pixels(edges: EdgeColors, width: int, height: int,
                      artwork_width: int, artwork_height: int,
                      margin_percent: float, size: int = BACKGROUND_SIZE) -> bytes:
    """Build an opaque RGBA texture aligned with the centered contain rectangle."""
    aw, ah = fit_size(artwork_width, artwork_height, *inset_size(width, height, margin_percent))
    left, top = (width-aw)/2, (height-ah)/2
    pixels = bytearray()
    for y in range(size):
        v = ((y+0.5)*height/size - top)/ah
        for x in range(size):
            u = ((x+0.5)*width/size - left)/aw
            pixels.extend((*_extended_color(edges, u, v), 255))
    return bytes(pixels)
