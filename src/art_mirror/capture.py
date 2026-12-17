"""Backend-independent camera capture port and owned video frame."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Protocol


class PixelFormat(Enum):
    """Supported decoded pixel formats, independent of camera encoding."""

    RGBA32 = "rgba32"


@dataclass(frozen=True)
class VideoFrame:
    """One decoded frame with immutable, independently owned pixel bytes.

    Rows are top-to-bottom, with RGBA bytes per pixel and optional row padding.
    The timestamp is host monotonic acquisition time, not optical capture time.
    """

    width: int
    height: int
    pixel_format: PixelFormat
    pitch: int
    pixels: bytes = field(repr=False)
    received_at_ns: int

    def __post_init__(self) -> None:
        if type(self.width) is not int or self.width <= 0:
            raise ValueError("Frame width must be a positive integer")
        if type(self.height) is not int or self.height <= 0:
            raise ValueError("Frame height must be a positive integer")
        if self.pixel_format is not PixelFormat.RGBA32:
            raise ValueError("Unsupported frame pixel format")
        if type(self.pitch) is not int or self.pitch < self.width * 4:
            raise ValueError("Frame pitch must be an integer of at least width * 4")
        if type(self.pixels) is not bytes:
            raise ValueError("Frame pixels must be immutable bytes")
        if len(self.pixels) != self.pitch * self.height:
            raise ValueError("Frame pixel length must equal pitch * height")
        if type(self.received_at_ns) is not int or self.received_at_ns < 0:
            raise ValueError("Frame acquisition timestamp must be a nonnegative integer")


class CaptureError(Exception):
    """A capture lifecycle, device or backend failure."""


class Capture(Protocol):
    """Retrieve decoded frames without exposing native camera resources."""

    def initialize(self) -> None:
        """Open the configured device; raise CaptureError if active or on failure."""
        ...

    def read_frame(self) -> Optional[VideoFrame]:
        """Return an owned frame or None without waiting for a new frame.

        Raise CaptureError if inactive or if a capture failure is detected.
        """
        ...

    def shutdown(self) -> None:
        """Release owned resources; idempotent even after partial initialization."""
        ...
