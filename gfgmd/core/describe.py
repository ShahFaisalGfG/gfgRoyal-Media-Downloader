"""Fill in what a quick list of videos leaves out.

yt-dlp lists some sites' playlists and channels by link alone (Dailymotion's, for one): no titles,
lengths, or thumbnails. Those videos' details are then read with yt-dlp itself, a few videos per
run and a few runs side by side, so this works on every site yt-dlp reads, and each video's details
are handed on as they arrive. Nothing is downloaded.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from gfgmd.core.analyze import Entry
from gfgmd.core.command import MARKER, Auth, auth_args, base_args, network_args, print_arg, run_marker
from gfgmd.core.options import DownloadOptions
from gfgmd.core.progress import parse_line, pick_thumbnail
from gfgmd.core.runner import Runner, run_batches, run_to_completion
from gfgmd.core.tools import ToolSet

# Videos per yt-dlp run (each run starts yt-dlp once, about two seconds), and runs side by side.
BATCH = 8
RUNS = 4
# A list's first videos read ahead at most; the rest are named as each one downloads.
LIMIT = 200

_FIELDS = "id,title,duration,thumbnail,thumbnails,uploader,channel,original_url,webpage_url"


@dataclass(frozen=True)
class Details:
    """What one video's own page says about it."""

    id: str  # the ID the list named it by
    title: str
    duration: float = 0.0
    thumbnail: str = ""
    uploader: str = ""


def describe_command(urls: Sequence[str], tools: ToolSet, cache_dir: Path, auth: Auth | None = None,
                     options: DownloadOptions | None = None, marker: str = MARKER) -> list[str]:
    """One yt-dlp run reading these videos' details without downloading: a marked line per video. A
    video that can't be read is passed over, and one without formats still says what it is."""
    command = base_args(tools, cache_dir) + [
        "--simulate",
        "--no-playlist",
        "--ignore-errors",
        "--ignore-no-formats-error",
        "--extractor-retries", "3",
        *print_arg("video", f"{marker}entry %(.{{{_FIELDS}}})j"),
    ]
    if options is not None:
        command += network_args(options)
    command += auth_args(auth)
    return command + ["--", *urls]


def describe(videos: Sequence[tuple[str, str]], tools: ToolSet, cache_dir: Path, on_found: Callable[[Details], object],
             auth: Auth | None = None, options: DownloadOptions | None = None, stop: threading.Event | None = None,
             runner: Runner | None = None) -> None:
    """Read the details of `videos`, (ID, link) pairs, the first LIMIT of them, handing each video's
    to `on_found` (from a worker thread) as it arrives. Returns once all are read or `stop` is set."""
    run = runner or run_to_completion
    wanted = [(video_id, url) for video_id, url in dict.fromkeys(videos) if video_id and url][:LIMIT]

    def read(batch: list[tuple[str, str]]) -> None:
        marker = run_marker()
        by_link = {url: video_id for video_id, url in batch}
        ids = {video_id for video_id, _url in batch}

        def collect(stream: str, line: str) -> None:
            event = parse_line(stream, line, marker)
            if event.kind == "entry":
                details = details_from(event.data, ids, by_link)
                if details is not None:
                    on_found(details)

        run(describe_command([url for _id, url in batch], tools, cache_dir, auth, options, marker), collect, stop)

    run_batches(wanted, BATCH, RUNS, read, stop, name="gfgmd-describe")


def details_from(data: dict[str, Any], ids: set[str], by_link: dict[str, str]) -> Details | None:
    """One printed video as Details under the ID its list used (matched by its link when the site
    names it differently); None without a title or a match."""
    title = str(data.get("title") or "").strip()
    found = str(data.get("id") or "")
    video_id = found if found in ids else by_link.get(str(data.get("original_url") or "")) \
        or by_link.get(str(data.get("webpage_url") or ""))
    if not title or not video_id:
        return None
    duration = data.get("duration")
    return Details(
        id=video_id,
        title=title,
        duration=float(duration) if isinstance(duration, (int, float)) and not isinstance(duration, bool) else 0.0,
        thumbnail=pick_thumbnail(data),
        uploader=str(data.get("uploader") or data.get("channel") or "").strip(),
    )


def unnamed(entries: Iterable[Entry]) -> list[tuple[str, str]]:
    """The (ID, link) of each entry its list gave no title, for describe()."""
    return [(entry.id, entry.url) for entry in entries if not entry.named and entry.url]


def with_details(entry: Entry, details: Details) -> Entry:
    """The entry with its own title, and the length and thumbnail its list left out."""
    return replace(entry, title=details.title, named=True, duration=entry.duration or details.duration,
                   thumbnail=entry.thumbnail or details.thumbnail)


def shared_uploader(details: Iterable[Details]) -> str:
    """The uploader the videos share, for a list that names none ("" when they differ or name none)."""
    names = {item.uploader for item in details if item.uploader}
    return next(iter(names)) if len(names) == 1 else ""
