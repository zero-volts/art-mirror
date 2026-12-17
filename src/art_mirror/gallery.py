"""Stateful selection of image paths for the gallery."""

import random
from pathlib import Path
from typing import Iterable, Optional


class Gallery:
    """Select images without replacement and track successful presentations."""

    def __init__(
        self,
        paths: Iterable[Path],
        *,
        rng: Optional[random.Random] = None,
        order: str = "random",
    ) -> None:
        if order not in ("random", "sequential"):
            raise ValueError("order must be 'random' or 'sequential'")
        self._order = order
        # Deduplicate paths. For sequential playback, sort once at startup.
        self._available: dict[Path, None] = dict.fromkeys(paths)
        if order == "sequential":
            self._available = dict.fromkeys(sorted(
                self._available, key=lambda path: (path.name.casefold(), str(path))
            ))
        self._remaining: list[Path] = []
        self._pending: Optional[Path] = None
        self._current: Optional[Path] = None
        self._rng = rng if rng is not None else random.Random()

    @property
    def current(self) -> Optional[Path]:
        """The last successfully presented image, if any."""
        return self._current

    def next_candidate(self) -> Optional[Path]:
        """Return a candidate to confirm, or None if no change is needed."""
        if self._pending is not None:
            return self._pending

        if not self._available or (
            len(self._available) == 1
            and self._current is not None
            and self._current in self._available
        ):
            return None

        if not self._remaining:
            self._remaining = list(self._available)
            if self._order == "random":
                self._rng.shuffle(self._remaining)
            else:
                # pop() selects the last item; reverse the sorted paths once per cycle.
                self._remaining.reverse()

        # Random cycles must not restart on the current image. Sequential
        # cycles already maintain distinct first/last paths when N > 1.
        if (self._order == "random" and len(self._remaining) > 1
                and self._remaining[-1] == self._current):
            index = self._rng.randrange(len(self._remaining) - 1)
            self._remaining[-1], self._remaining[index] = (
                self._remaining[index], self._remaining[-1]
            )

        # Treat the remaining list as a stack: pop() avoids shifting entries.
        self._pending = self._remaining.pop()
        return self._pending

    def mark_presented(self, path: Path) -> None:
        """Confirm that the renderer successfully presented a candidate."""
        self._require_pending(path)
        self._current = path
        self._pending = None

    def mark_invalid(self, path: Path) -> None:
        """Exclude a failed candidate for the rest of this session."""
        self._require_pending(path)
        del self._available[path]
        self._pending = None

    def mark_current_invalid(self) -> None:
        """Discard an artwork that failed to load again after presentation."""
        if self._current is None or self._pending is not None:
            raise ValueError("No current artwork available for invalidation")
        del self._available[self._current]
        if self._current in self._remaining:
            self._remaining.remove(self._current)
        self._current = None

    def _require_pending(self, path: Path) -> None:
        if self._pending is None or path != self._pending:
            raise ValueError(f"Image is not the pending candidate: {path}")
