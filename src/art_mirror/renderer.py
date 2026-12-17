"""Rendering port shared by the application and concrete adapters."""

from enum import Enum
from pathlib import Path
from typing import Protocol

from .capture import VideoFrame


class RendererEvent(Enum):
    NONE = "none"
    QUIT = "quit"


class InvalidImageError(Exception):
    """An unavailable, corrupt or unsupported image file."""


class RendererError(Exception):
    """A graphics backend or resource failure."""


class Renderer(Protocol):
    """Present images and handle events without exposing backend-specific types."""

    def initialize(self) -> None:
        """Prepare rendering resources."""
        ...

    def present_image(self, path: Path) -> None:
        """Present an image; preserve the previous one on InvalidImageError."""
        ...

    def present_black(self) -> None:
        """Present a black screen."""
        ...

    def wait_event(self, timeout_ms: int) -> RendererEvent:
        """Process events and wait at most the specified time in milliseconds."""
        ...

    def shutdown(self) -> None:
        """Release resources, even after partial initialization; idempotent."""
        ...


class VideoRenderer(Protocol):
    """Render owned decoded frames without exposing native textures."""

    def initialize(self) -> None:
        ...

    def present_frame(self, frame: VideoFrame) -> None:
        ...

    def shutdown(self) -> None:
        ...
