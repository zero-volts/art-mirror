"""Pure image fitting, texture bounds and output rotation geometry."""

from typing import NamedTuple


SUPPORTED_ROTATIONS = (0, 90, 270)
SUPPORTED_FITS = ("cover", "contain", "auto")
DEFAULT_AUTO_CROP_LIMIT_PERCENT = 40.0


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


def validate_auto_crop_limit_percent(value: float) -> float:
    """Validate a percentage, including both endpoints."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
        raise ValueError("auto_crop_limit_percent must be a finite number between 0 and 100")
    return float(value)


def cover_crop_percent(width: int, height: int, target_width: int, target_height: int) -> float:
    """Estimate the percentage of source area cropped by cover before pixel rounding."""
    _validate_dimensions(width, height, target_width, target_height)
    a = width * target_height
    b = height * target_width
    return 100 * abs(a - b) / max(a, b)


def adaptive_fit(
    width: int, height: int, target_width: int, target_height: int,
    crop_limit_percent: float = DEFAULT_AUTO_CROP_LIMIT_PERCENT,
) -> tuple[str, float]:
    """Choose cover within the allowed crop percentage; otherwise choose contain."""
    limit = validate_auto_crop_limit_percent(crop_limit_percent)
    crop_percent = cover_crop_percent(width, height, target_width, target_height)
    return ("cover" if crop_percent <= limit else "contain"), crop_percent


def fit_size(width: int, height: int, max_width: int, max_height: int) -> tuple[int, int]:
    """Fit a complete image inside positive bounds, preserving aspect ratio."""
    _validate_dimensions(width, height, max_width, max_height)
    if width * max_height > height * max_width:
        return max_width, max(1, height * max_width // width)
    return max(1, width * max_height // height), max_height


def bounded_texture_size(width: int, height: int, max_width: int, max_height: int) -> tuple[int, int]:
    """Downscale only as needed; zero limits mean no reported bound."""
    _validate_dimensions(width, height)
    for limit in (max_width, max_height):
        if type(limit) is not int or limit < 0:
            raise ValueError("Texture limits must be non-negative integers")
    if (not max_width or width <= max_width) and (not max_height or height <= max_height):
        return width, height
    return fit_size(width, height, min(width, max_width or width),
                    min(height, max_height or height))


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


def validate_mat_margin_percent(value: float) -> float:
    """Reserve at most 30% of the short side on each edge."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 30:
        raise ValueError("mat.margin_percent must be a finite number between 0 and 30")
    return float(value)


def inset_size(width: int, height: int, margin_percent: float) -> tuple[int, int]:
    """Apply equal integer-pixel margins based on the short side."""
    _validate_dimensions(width, height)
    margin = int(min(width, height) * validate_mat_margin_percent(margin_percent) / 100)
    return width - 2 * margin, height - 2 * margin


def destination_rect(
    output_width: int, output_height: int, rotation: int = 0, *, margin_percent: float = 0
) -> DestinationRect:
    """Center the logical rectangle on the output before rotation."""
    width, height = inset_size(*logical_size(output_width, output_height, rotation), margin_percent)

    # Floating-point offsets preserve the exact center for odd dimensions.
    return DestinationRect(
        (output_width - width) / 2,
        (output_height - height) / 2,
        width,
        height,
    )

def contain_rect(
    width: int, height: int, output_width: int, output_height: int, rotation: int = 0,
    *, margin_percent: float = 0
) -> DestinationRect:
    """Center the complete image inside the logical output before rotation."""
    logical_width, logical_height = inset_size(
        *logical_size(output_width, output_height, rotation), margin_percent)
    fitted_width, fitted_height = fit_size(width, height, logical_width, logical_height)
    return DestinationRect(
        (output_width - fitted_width) / 2,
        (output_height - fitted_height) / 2,
        fitted_width,
        fitted_height,
    )
