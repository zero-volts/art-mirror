"""Application configuration loaded from a local JSON file."""

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from .geometry import (DEFAULT_AUTO_CROP_LIMIT_PERCENT, SUPPORTED_FITS,
                       validate_auto_crop_limit_percent, validate_mat_margin_percent)


DEFAULT_INTERVAL_SECONDS = 600.0
DEFAULT_ORDER = "random"
DEFAULT_FIT = "cover"


@dataclass(frozen=True)
class MatConfig:
    enabled: bool = False
    color: str = "#EAE4D8"
    margin_percent: float = 10.0
    color_mode: str = "solid"

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("mat.enabled must be a boolean")
        if not isinstance(self.color, str) or re.fullmatch(r"#[0-9a-fA-F]{6}", self.color) is None:
            raise ValueError("mat.color must be a hexadecimal RGB color (#RRGGBB)")
        if self.color_mode not in ("solid", "adaptive", "adaptive_edges"):
            raise ValueError("mat.color_mode must be 'solid', 'adaptive' or 'adaptive_edges'")
        object.__setattr__(self, "color", self.color.upper())
        object.__setattr__(self, "margin_percent", validate_mat_margin_percent(self.margin_percent))

    @property
    def rgb(self) -> tuple[int, int, int]:
        return tuple(int(self.color[index:index + 2], 16) for index in (1, 3, 5))


@dataclass(frozen=True)
class Config:
    images_directory: Path
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS
    order: str = DEFAULT_ORDER
    fit: str = DEFAULT_FIT
    auto_crop_limit_percent: float = DEFAULT_AUTO_CROP_LIMIT_PERCENT
    mat: MatConfig = MatConfig()


class ConfigError(ValueError):
    """The configuration file or its values are invalid."""


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


def load_config(path: Path) -> Config:
    """Load, validate and resolve configuration relative to its file."""
    try:
        path = Path(path).resolve()
        with path.open(encoding="utf-8") as file:
            data = json.load(file, parse_constant=_reject_json_constant)
    except (OSError, ValueError, RuntimeError) as error:
        raise ConfigError(f"Cannot read configuration {path}: {error}") from error

    if not isinstance(data, dict):
        raise ConfigError(f"{path}: configuration must be a JSON object")

    directory = data.get("images_directory", "images")
    if not isinstance(directory, str) or not directory.strip() or "\x00" in directory:
        raise ConfigError(f"{path}: images_directory must be a non-empty path")
    try:
        images_directory = (path.parent / directory).resolve()
    except (OSError, ValueError, RuntimeError) as error:
        raise ConfigError(f"{path}: invalid images_directory: {error}") from error

    interval = data.get("interval_seconds", DEFAULT_INTERVAL_SECONDS)
    if isinstance(interval, bool) or not isinstance(interval, (int, float)):
        raise ConfigError(f"{path}: interval_seconds must be a positive finite number")
    try:
        interval = float(interval)
    except OverflowError as error:
        raise ConfigError(f"{path}: interval_seconds is too large") from error
    if not math.isfinite(interval) or interval <= 0:
        raise ConfigError(f"{path}: interval_seconds must be a positive finite number")

    order = data.get("order", DEFAULT_ORDER)
    if order not in ("random", "sequential"):
        raise ConfigError(f"{path}: order must be 'random' or 'sequential'")

    fit = data.get("fit", DEFAULT_FIT)
    if fit not in SUPPORTED_FITS:
        raise ConfigError(f"{path}: fit must be 'cover', 'contain' or 'auto'")

    try:
        crop_limit = validate_auto_crop_limit_percent(
            data.get("auto_crop_limit_percent", DEFAULT_AUTO_CROP_LIMIT_PERCENT))
    except ValueError as error:
        raise ConfigError(f"{path}: {error}") from error

    mat_data = data.get("mat", {})
    if not isinstance(mat_data, dict):
        raise ConfigError(f"{path}: mat must be a JSON object")
    if set(mat_data) - {"enabled", "color", "margin_percent", "color_mode"}:
        raise ConfigError(f"{path}: unknown mat setting")
    try:
        mat = MatConfig(**mat_data)
    except ValueError as error:
        raise ConfigError(f"{path}: {error}") from error

    return Config(images_directory=images_directory, interval_seconds=interval, order=order,
                  fit=fit, auto_crop_limit_percent=crop_limit, mat=mat)
