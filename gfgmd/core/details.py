"""Keep the details a link was read with, so its download starts from them without reading the link again."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from gfgmd.core.options import DownloadOptions

# A site's download links stop working after a few hours; long before that, the link is read again.
KEEP_SECONDS = 30 * 60
KEEP_LINKS = 10
_LIVE = frozenset({"is_live", "is_upcoming", "post_live"})

# A link and the signed-in account it was read with (0 for none).
Key = tuple[str, int]


def can_start(info: dict[str, Any], options: DownloadOptions) -> bool:
    """True when a download with these options can start from the details: one finished video, whole."""
    return (info.get("_type", "video") == "video" and bool(info.get("formats")) and not info.get("is_live")
            and info.get("live_status") not in _LIVE
            and not (options.items or options.live_from_start or options.wait_for_video))


class DetailsStore:
    """The last few videos' details, in memory only (they can hold a site's cookies); safe from any thread."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._kept: dict[Key, tuple[float, dict[str, Any]]] = {}

    def keep(self, key: Key, info: dict[str, Any]) -> None:
        """Remember a link's details, dropping the oldest past KEEP_LINKS; a list's are left out."""
        if not info.get("formats"):
            return
        with self._lock:
            self._kept.pop(key, None)
            self._kept[key] = (self._clock(), info)
            while len(self._kept) > KEEP_LINKS:
                self._kept.pop(next(iter(self._kept)))

    def get(self, key: Key) -> dict[str, Any] | None:
        """The link's details, or None when it wasn't read lately."""
        with self._lock:
            read_at, info = self._kept.get(key, (0.0, None))
            if info is not None and self._clock() - read_at > KEEP_SECONDS:
                del self._kept[key]
                return None
            return info

    def forget(self, key: Key) -> None:
        """Drop a link's details (a download from them failed)."""
        with self._lock:
            self._kept.pop(key, None)
