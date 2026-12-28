"""A link downloaded before: whether the file it left is the one asked for now."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from gfgmd.core.options import DownloadOptions


def same_file(record: dict[str, Any], options: DownloadOptions, made_with: DownloadOptions | None,
              offered: Iterable[int] = ()) -> bool:
    """True when downloading with `options` would give the file of this library record again.

    `made_with` are the choices its own download was made with (None once that download is off the list),
    and `offered` the qualities the link has, when they are known.
    """
    if options.vault or record["kind"] != options.kind:
        return False
    if made_with is not None and options.same_choices(made_with):
        return True
    parts = options.has_section or options.split_chapters \
        or made_with is not None and (made_with.has_section or made_with.split_chapters)
    if parts or not options.extension or Path(record["filepath"]).suffix[1:].lower() != options.extension:
        return False
    if options.kind == "audio":
        return made_with is None  # its quality isn't known any more
    return record["height"] == _height(options.max_height, sorted(offered)) > 0


def _height(limit: int, offered: list[int]) -> int:
    """The quality a video would be saved in; 0 when it isn't known."""
    if not offered:
        return limit
    return max((height for height in offered if not limit or height <= limit), default=offered[0])


def saved_as(record: dict[str, Any]) -> str:
    """What the file is, after "Already downloaded": "in 720p MP4", "as MP3"."""
    form = Path(record["filepath"]).suffix[1:].upper()
    return f"in {record['height']}p {form}" if record["kind"] == "video" and record["height"] else f"as {form}"
