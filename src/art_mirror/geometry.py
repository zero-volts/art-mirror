"""Pure cover and output rotation geometry."""

from typing import NamedTuple


SUPPORTED_ROTATIONS = (0, 90, 270)


class SourceRect(NamedTuple):
    x: int
    y: int
    width: int
    height: int


class DestinationRect(NamedTuple):
    x: float
    y: float
    width: int
    height: int


def _validate_dimensions(*dimensions: int) -> None:
    for value in dimensions:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError("Dimensions must be positive integers")


def cover_rect(
    width: int, height: int, target_width: int, target_height: int
) -> SourceRect:
    """Crop the source centrally to approximate the target aspect ratio."""
    _validate_dimensions(width, height, target_width, target_height)

    if width * target_height > height * target_width:
        crop_width = max(1, height * target_width // target_height)
        return SourceRect((width - crop_width) // 2, 0, crop_width, height)

    crop_height = max(1, width * target_height // target_width)
    return SourceRect(0, (height - crop_height) // 2, width, crop_height)


def logical_size(
    output_width: int, output_height: int, rotation: int = 0
) -> tuple[int, int]:
    """Return the image area before rotating it into the physical output."""
    _validate_dimensions(output_width, output_height)

    if (
        isinstance(rotation, bool)
        or not isinstance(rotation, int)
        or rotation not in SUPPORTED_ROTATIONS
    ):
        raise ValueError("Rotation must be 0, 90 or 270 degrees")

    if rotation in (90, 270):
        return output_height, output_width

    return output_width, output_height


def destination_rect(
    output_width: int, output_height: int, rotation: int = 0
) -> DestinationRect:
    """Center the logical rectangle on the output before rotation."""
    width, height = logical_size(output_width, output_height, rotation)

    # Floating-point offsets preserve the exact center for odd dimensions.
    return DestinationRect(
        (output_width - width) / 2,
        (output_height - height) / 2,
        width,
        height,
    )
