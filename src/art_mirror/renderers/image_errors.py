"""Classify SDL_image diagnostics without treating resource failures as bad files."""

from pathlib import Path


# SDL_image exposes text, not a structured error category. Only recognize
# explicit file/format diagnostics; unknown and resource errors are fatal.
INVALID_FORMAT_ERRORS = frozenset({
    "unsupported image format",
    "corrupt png",
    "corrupt jpeg",
    "not a png file",
    "not a jpeg file",
    "invalid png",
    "invalid jpeg",
})


def _is_file_error(path: Path, message: str) -> bool:
    diagnostic = message.strip().lower()
    if diagnostic in INVALID_FORMAT_ERRORS or diagnostic.startswith("not a jpeg file:"):
        return True
    if diagnostic.startswith("couldn't open "):
        # Confirm file access failure where possible. EMFILE, ENOMEM, etc.
        # are system failures, not reasons to discard an image.
        try:
            with path.open("rb"):
                pass
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError, PermissionError):
            return True
        except OSError:
            return False
    return False

