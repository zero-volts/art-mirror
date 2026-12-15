"""Discovery of local gallery image paths."""

import os
from pathlib import Path


SUPPORTED_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png"})


class CatalogError(RuntimeError):
    """The image directory could not be scanned."""


def discover_images(directory: Path) -> list[Path]:
    """Return sorted absolute paths for supported regular files."""
    try:
        directory = Path(directory).resolve()
        images: list[Path] = []
        with os.scandir(directory) as entries:
            for entry in entries:
                path = Path(entry.path)
                if (
                    path.suffix.lower() in SUPPORTED_EXTENSIONS
                    and entry.is_file(follow_symlinks=False)
                ):
                    images.append(path)
        return sorted(images)
    except (OSError, RuntimeError, ValueError) as error:
        raise CatalogError(f"Cannot scan image directory {directory}: {error}") from error
