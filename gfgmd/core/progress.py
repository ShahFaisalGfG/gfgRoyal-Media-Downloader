"""Turn yt-dlp's output lines into events, and events into one job's progress snapshot.

The command builder asks yt-dlp to print machine-readable lines that start with "@@gfgr:" followed
by a kind and a JSON object (see command.py). Everything else is a plain log line; "ERROR:" and
"WARNING:" lines are kept for the error classifier.
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from gfgmd.config.defaults import DownloadDefaults
from gfgmd.core.runner import TURN_STREAM, TURN_WAIT

MARKER = "@@gfgr:"
_BARE_NA = re.compile(r"(?<=[:\[,])\s*NA\s*(?=[,}\]])")
_ITEM_PREFIX = re.compile(r"^\[(?P<extractor>[^\]]+)\] (?P<id>[^:\s]{1,128}): ")
_PAGE = re.compile(r"Downloading (?:API JSON )?page (\d+)", re.IGNORECASE)
_WAIT = re.compile(r"\[wait\] Remaining time until next attempt: (\d+):(\d+):(\d+)")
_ITEM_OF = re.compile(r"^\[download\] Downloading item (\d+) of (\d+)")
_ARCHIVED = "has already been recorded in the archive"
# yt-dlp names a video it skips as downloaded before by its ID, then its title when it knows it:
# "[download] <id>: <title> has already been recorded in the archive" (a list's entry), or "[download]
# <id>: has already..." (a link whose ID it knows without reading the page).
_ARCHIVED_ID = re.compile(r"^\[download\] (?P<id>[^\s:]{1,128}): (?:.+ )?has already been recorded in the archive")

# yt-dlp's playlist file (see command.py), written before the playlist's first video downloads.
_LIST_WRITTEN = re.compile(r"^\[info\] Writing playlist metadata as JSON to: (?P<path>.+)$")
# A download yt-dlp is retrying inside one attempt ("[download] Got error: ... Retrying fragment 1 (2/10)...").
_GOT_ERROR = "[download] Got error:"
# Lines that mean yt-dlp moved on, which the stall check counts as activity; the last is ffmpeg's own
# progress, the only sign of life when yt-dlp hands a download to ffmpeg.
_PROGRESS_LOG = re.compile(r"^\[download\] (?:Downloading item|Destination:|Downloading playlist)|"
                           r"^\[info\] [^:]+: Downloading \d+ format|^(?:frame=\s*\d+|size=\s*\S+).*time=")

# The post-processor that converts audio; its ffmpeg run writes a -progress file (see command.py).
_AUDIO_CONVERSION = "ExtractAudio"
# The step each yt-dlp post-processor stands for, by its name without the "FFmpeg" prefix (yt-dlp
# reports "ThumbnailsConvertor" for FFmpegThumbnailsConvertorPP); anything else is "Finishing up".
_PP_STAGES = {
    "Merger": "Putting the video together",
    "EmbedSubtitle": "Adding subtitles",
    "EmbedThumbnail": "Adding the cover",
    "Metadata": "Adding the title and details",
    "VideoRemuxer": "Preparing the file",
    "VideoConvertor": "Preparing the file",
    "SubtitlesConvertor": "Preparing subtitles",
    "ThumbnailsConvertor": "Preparing the cover",
    "SponsorBlock": "Checking for sponsor parts",
    "ModifyChapters": "Handling sponsor parts",
}
FINISHING = "Finishing up"
# A finishing step held while another download's runs (Keep the PC responsive).
WAITING_TURN = "Waiting for another download to finish"
# Snapshot phases: what the current video is doing, which decides how its progress reads.
PHASE_DOWNLOAD, PHASE_POST, PHASE_WAIT = "download", "post", "wait"


def stage_of(postprocessor: str, convert_label: str = "") -> str:
    """The step a yt-dlp post-processor name stands for, in plain words."""
    name = postprocessor[6:] if postprocessor.startswith("FFmpeg") else postprocessor
    if name == _AUDIO_CONVERSION:
        return f"Converting to {convert_label}" if convert_label else "Converting the sound"
    return _PP_STAGES.get(name, FINISHING)


@dataclass(frozen=True)
class Event:
    """One parsed output line."""

    kind: str  # dl, pp, item, parts, file, entry, pl, error, warning, log
    data: dict[str, Any] = field(default_factory=dict)
    text: str = ""
    stream: str = "out"


def _loads(payload: str) -> Any:
    try:
        return json.loads(payload)
    except ValueError:
        try:
            return json.loads(_BARE_NA.sub("null", payload))
        except ValueError:
            return None


def parse_line(stream: str, line: str, marker: str = MARKER) -> Event:
    """Classify one output line; only lines starting with this run's `marker` are the app's own, and
    the runner's notes on its own stream say whether a finishing step waits its turn ("turn")."""
    text = line.strip()
    if stream == TURN_STREAM:
        return Event("turn", {"waiting": text == TURN_WAIT}, "", stream)
    if text.startswith(marker):
        kind, _, payload = text[len(marker):].partition(" ")
        value = _loads(payload)
        if kind == "parts":
            data = {"parts": value if isinstance(value, list) else []}
        elif isinstance(value, dict):
            data = value
        else:
            data = {}
        return Event(kind, data, text, stream)
    if text.startswith("ERROR:"):
        return Event("error", _item_of(text[6:].strip()), text[6:].strip(), stream)
    if text.startswith("WARNING:"):
        return Event("warning", _item_of(text[8:].strip()), text[8:].strip(), stream)
    return Event("log", {}, text, stream)


def _item_of(message: str) -> dict[str, Any]:
    """The extractor and item ID an error names ("[youtube] abc123: Private video")."""
    match = _ITEM_PREFIX.match(message)
    if match is None:
        return {}
    return {"extractor": match.group("extractor"), "id": match.group("id")}


def read_convert_progress(path: Path, since: float) -> tuple[float, float] | None:
    """(seconds converted, speed as a multiple of real time) from ffmpeg's -progress file.

    None when the file is missing or older than `since` (the previous item's conversion).
    """
    try:
        if path.stat().st_mtime < since - 1:
            return None
        with path.open("rb") as handle:
            handle.seek(0, 2)
            handle.seek(max(0, handle.tell() - 4096))
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    seconds, speed = None, 0.0
    for line in tail.splitlines():
        key, _, value = line.strip().partition("=")
        if key in ("out_time_us", "out_time_ms") and value.isdigit():
            seconds = int(value) / 1_000_000  # both keys count microseconds
        elif key == "speed" and value.endswith("x"):
            try:
                speed = float(value[:-1])
            except ValueError:
                speed = 0.0
    return (seconds, speed) if seconds is not None else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def pick_thumbnail(info: dict[str, Any]) -> str:
    """A medium-size thumbnail URL: about 320 pixels wide, or 180 high when the site lists only heights
    (Dailymotion), so a row's picture isn't a full-size image."""
    thumbs = [thumb for thumb in info.get("thumbnails") or [] if isinstance(thumb, dict) and thumb.get("url")]
    for side, target in (("width", 320), ("height", 180)):
        sized = [thumb for thumb in thumbs if isinstance(thumb.get(side), int)]
        if sized:
            return str(min(sized, key=lambda thumb: abs(int(thumb[side]) - target))["url"])
    if thumbs:
        return str(thumbs[-1]["url"])
    return str(info.get("thumbnail") or "")


# Link path parts that name a page type, never a video ("watch" in youtube.com/watch?v=...).
_PATH_WORDS = {"watch", "video", "videos", "embed", "status", "shorts", "reel", "reels", "p", "tv", "details",
               "play", "track", "tracks", "clip", "clips", "media", "item", "v", "w", "post", "posts", "view"}


def title_from_url(url: str) -> str:
    """A readable title from a link's last part when a list names no title ("world-on-fire-1" ->
    "World on fire 1"); "" when that part is only an ID or a number."""
    last = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] if url else ""
    if last.lower() in _PATH_WORDS:
        return ""
    words = re.sub(r"[-_+.]+", " ", unquote(last)).strip()
    if not re.search(r"[^\W\d_]{3}", words) or (" " not in words and re.search(r"\d", words)):
        return ""  # an ID such as "dQw4w9WgXcQ", "x96zaza", or "75206121"
    return words[:1].upper() + words[1:]


def is_container(entry: dict[str, Any]) -> bool:
    """True for an entry that is itself a list (a channel's Videos or Shorts tab), not one video."""
    return entry.get("_type") == "playlist" or str(entry.get("ie_key") or "").endswith("Tab")


def entry_id(entry: dict[str, Any]) -> str:
    """A listed video's ID. A podcast's or another feed's list names none: yt-dlp puts the one it will give the
    file in the link, and without that the link itself tells the entries apart. "" when there is no link either."""
    if entry.get("id"):
        return str(entry["id"])
    url = str(entry.get("url") or "")
    try:
        hidden = json.loads(parse_qs(urlsplit(url).fragment)["__youtubedl_smuggle"][0])
        return str(hidden["force_videoid"])
    except (KeyError, TypeError, ValueError):
        return url


def listed_entries(info: dict[str, Any], offset: int = 0) -> list[dict[str, Any]]:
    """The videos a playlist file lists, in order: id, title, index, duration, url, and thumbnail.

    Lists inside it (a channel's tabs) are left out; yt-dlp writes each of those as a file of its own
    when it reaches it, numbered after the videos listed before (`offset`). With --playlist-items,
    `requested_entries` holds each listed video's place in the whole playlist.
    """
    entries = info.get("entries")
    if not isinstance(entries, list):
        return []
    places = info.get("requested_entries")
    places = places if isinstance(places, list) and len(places) == len(entries) else None
    listed = []
    for position, entry in enumerate(entries):
        if not isinstance(entry, dict) or is_container(entry) or not entry_id(entry):
            continue
        place = places[position] if places is not None else position + 1
        index = offset + (place if isinstance(place, int) else position + 1)
        listed.append({
            "id": entry_id(entry),
            "title": str(entry.get("title") or title_from_url(str(entry.get("url") or ""))),
            "index": index,
            "duration": _number(entry.get("duration")) or 0.0,
            "url": str(entry.get("webpage_url") or entry.get("url") or ""),
            "thumbnail": pick_thumbnail(entry),
        })
    return listed


# A size worked out from a bitrate is checked against the pieces that arrived, as lists often give a stream's
# highest bitrate: from this share of the stream on. It may be off by this much of what is still to come, so
# it holds still early on, when the pieces say little, and is right by the end.
_CHECKED_FROM, _MAY_BE_OFF = 0.2, 0.3
# Totals under this are yt-dlp's guess from the first small part of a download ("1.0 KB of 1.0 KB").
FIRST_GUESS_BYTES = 64 * 1024


@dataclass
class Snapshot:
    """What the UI shows for a running job; plain values so it can cross threads."""

    stage: str = "Starting"
    title: str = ""
    playlist_title: str = ""
    thumbnail: str = ""
    item_id: str = ""
    item_index: int = 0
    item_count: int = 0
    items_done: int = 0
    # Items yt-dlp skipped because the archive says they were downloaded before.
    archived: int = 0
    downloaded: int = 0
    total: int = 0
    speed: float = 0.0
    eta: int = -1
    fragment: str = ""
    item_fraction: float = 0.0
    overall: float = 0.0
    is_live: bool = False
    page: int = 0
    wait_seconds: int = -1
    updated: float = 0.0
    # The current item's length in seconds, and how much of its audio conversion is done (-1: unknown).
    duration: float = 0.0
    convert_fraction: float = -1.0
    # PHASE_DOWNLOAD while the current video downloads (or connects), PHASE_POST while it is converted
    # or put together, PHASE_WAIT while waiting (to try again, for a stream, for another download).
    phase: str = ""
    # While waiting to try again: what went wrong ("The connection dropped").
    reason: str = ""
    # True while the total is an estimate (a part's size is a bitrate guess or yt-dlp's running one): "~606 MB".
    size_approx: bool = False
    # A list downloading several videos at once (core/lanes.py): each run's own snapshot; the fields
    # above are the leading run's, with the speeds added up.
    lanes: list[Snapshot] = field(default_factory=list)

    @property
    def size_guessed(self) -> bool:
        """True while the total is yt-dlp's opening guess from one small part; the next line has the full size."""
        return 0 < self.total < FIRST_GUESS_BYTES

    def as_dict(self) -> dict[str, Any]:
        """The snapshot as a dict (for the database and QML), without its runs' own snapshots."""
        return {key: value for key, value in self.__dict__.items() if key != "lanes"}


class ProgressTracker:
    """Fold a job's events into a snapshot; thread-safe so readers feed while the UI polls.

    Besides the snapshot it keeps, for the queue, the videos a playlist lists (from yt-dlp's
    playlist file) and how each one went, handed over by take_updates(); and when the download last
    moved, so a stalled video can be noticed (stalled()).
    """

    def __init__(self, expected_items: int = 0, convert_label: str = "", marker: str = MARKER) -> None:
        self._lock = threading.Lock()
        # The start of the lines the app asked yt-dlp to print in this run (see command.run_marker).
        self._marker = marker
        self._snap = Snapshot(item_count=expected_items)
        self._expected = expected_items
        # The audio format a conversion makes ("MP3"), for "Converting to MP3".
        self._convert_label = convert_label
        self._parts: dict[str, int] = {}  # format_id -> expected bytes for the current item
        # The parts whose size is exact (from the format list or yt-dlp's download), and those worked out
        # from the stream's bitrate.
        self._listed: set[str] = set()
        self._guessed: set[str] = set()
        self._cut = False
        self._done_parts: dict[str, int] = {}  # format_id -> bytes of parts already finished
        self._seen_items: set[str] = set()
        self.files: list[dict[str, Any]] = []
        self.errors: list[Event] = []
        self.warnings: list[Event] = []
        self.entries: list[dict[str, Any]] = []
        self.playlist: dict[str, Any] = {}
        # Partial files yt-dlp reported writing, so a cancelled download can remove them.
        self.partials: set[str] = set()
        # IDs of the videos the archive skipped, when yt-dlp named them.
        self.archived_ids: list[str] = []
        # When the current audio conversion started (wall clock; 0 when none is running).
        self.converting_since = 0.0
        # When the download last moved on (monotonic), for stalled().
        self.last_activity = time.monotonic()
        self._last_bytes = (-1, -1)  # (downloaded bytes, fragment index) of the latest progress line
        # Whether any stream got further than where it began, resumed or not.
        self.received = False
        self._first_bytes: dict[str, int] = {}
        # A playlist file yt-dlp announced, and the same once its next line shows the file is written.
        self._pending_list = ""
        self._list_file = ""
        # The stage a finishing step showed before it was held for another download's.
        self._stage_before_turn = ""
        self._updates: list[tuple[str, Any]] = []
        # The stream of an "ERROR:" line yt-dlp ended with a carriage return; its text is the next line.
        self._blank_error = ""

    def feed(self, stream: str, line: str) -> Event:
        """Parse a line, update the snapshot, and return the event."""
        event = parse_line(stream, line, self._marker)
        with self._lock:
            if self._pending_list and stream == "out":
                # yt-dlp writes the file between announcing it and its next line on the same stream.
                self._list_file, self._pending_list = self._pending_list, ""
            self._apply(event)
            self._snap.updated = time.monotonic()
        return event

    def pop_list_file(self) -> str:
        """The playlist file yt-dlp has just written, once ("" when there is none new)."""
        with self._lock:
            path, self._list_file = self._list_file, ""
        return path

    def snapshot(self) -> Snapshot:
        """A copy of the current snapshot."""
        with self._lock:
            return Snapshot(**self._snap.__dict__)

    @staticmethod
    def _own_video(event: Event, snap: Snapshot) -> None:
        """An error that names no video ("fragment 30 not found", "HTTP Error 403"), said while a video
        downloads or is put together, is that video's (the caller holds the lock)."""
        if not event.data.get("id") and snap.item_id and snap.phase in (PHASE_DOWNLOAD, PHASE_POST):
            event.data["id"] = snap.item_id

    def mark_stage(self, stage: str, phase: str = "", reason: str = "") -> None:
        """Set the stage from outside (Trying again in 20 seconds, and why); a wait clears the last
        video's sizes."""
        with self._lock:
            snap = self._snap
            snap.stage = stage
            snap.reason = reason
            if phase:
                snap.phase = phase
            if phase == PHASE_WAIT:
                snap.downloaded, snap.total, snap.speed, snap.eta, snap.fragment = 0, 0, 0.0, -1, ""

    def take_updates(self) -> list[tuple[str, Any]]:
        """What happened to the playlist's videos since the last call.

        ("state", (id, "archived", "")) when the archive skipped a video downloaded before. Failures
        and the list itself are the executor's.
        """
        with self._lock:
            updates, self._updates = self._updates, []
        return updates

    def stalled(self, seconds: float) -> str:
        """The video that has been downloading without moving for `seconds`, or "".

        Only the download counts: a merge or conversion can run long with nothing to report, and a
        live recording or a wait for a stream is meant to sit still.
        """
        with self._lock:
            snap = self._snap
            if snap.phase != PHASE_DOWNLOAD or snap.is_live or not snap.item_id:
                return ""
            return snap.item_id if time.monotonic() - self.last_activity > seconds else ""

    def _moved(self) -> None:
        self.last_activity = time.monotonic()

    def _apply(self, event: Event) -> None:
        snap = self._snap
        data = event.data
        if event.kind == "turn":
            if data["waiting"]:
                self._stage_before_turn = snap.stage
                snap.stage = WAITING_TURN
            elif snap.stage == WAITING_TURN:
                snap.stage = self._stage_before_turn
        elif event.kind == "item":
            item_id = str(data.get("id") or "")
            if item_id and item_id not in self._seen_items:
                self._seen_items.add(item_id)
                snap.item_index = max(snap.item_index, len(self._seen_items))
            snap.item_id = item_id
            snap.title = str(data.get("title") or snap.title)
            if item_id and data.get("title"):
                self._updates.append(("titled", (item_id, str(data["title"]))))
            snap.playlist_title = str(data.get("playlist_title") or snap.playlist_title)
            snap.thumbnail = str(data.get("thumbnail") or snap.thumbnail)
            count = data.get("n_entries")
            if isinstance(count, int) and count > 0 and not self._expected:
                snap.item_count = count
            snap.is_live = data.get("live_status") == "is_live"
            snap.stage = "Recording" if snap.is_live else "Starting"
            snap.phase = PHASE_DOWNLOAD
            snap.duration = _number(data.get("duration")) or 0.0
            self.converting_since = 0.0
            snap.item_fraction = 0.0
            snap.downloaded = 0
            snap.total = 0
            snap.speed, snap.eta, snap.fragment = 0.0, -1, ""
            snap.size_approx = False
            # Only a part of the video is downloaded, and the sizes listed are the whole one's.
            self._cut = data.get("section_start") is not None or data.get("section_end") is not None
            self._list_parts([data])
            self._done_parts = {}
            self._last_bytes = (-1, -1)
            self._moved()
        elif event.kind == "parts":
            parts = [part for part in data.get("parts", []) if isinstance(part, dict)]
            if parts:  # none for a stream with picture and sound in one: its item line has the size
                self._list_parts(parts)
        elif event.kind == "dl":
            self._apply_download(data)
        elif event.kind == "pp":
            progress = data.get("p") if isinstance(data.get("p"), dict) else {}
            name = str((progress or {}).get("postprocessor") or "")
            self._moved()
            if (progress or {}).get("status") == "started":
                snap.stage = stage_of(name, self._convert_label)
                # Steps before the download (preparing the cover) leave it in the download phase.
                if self._done_parts:
                    snap.phase = PHASE_POST
                # The download's speed and time left no longer apply.
                snap.speed, snap.eta = 0.0, -1
                plain = name[6:] if name.startswith("FFmpeg") else name
                self.converting_since = time.time() if plain == _AUDIO_CONVERSION else 0.0
        elif event.kind == "file":
            self.converting_since = 0.0
            self.files.append(data)
            snap.items_done += 1
            snap.item_fraction = 1.0
            snap.stage = "Saved"
            snap.phase = ""
            self._moved()
        elif event.kind == "entry":
            self.entries.append(data)
        elif event.kind == "pl":
            self.playlist = data
        elif event.kind == "error":
            if event.text:
                self._own_video(event, snap)
                self.errors.append(event)
                snap.phase = ""  # the video gave up; what comes next is the next one
            else:
                self._blank_error = event.stream
        elif event.kind == "warning":
            self.warnings.append(event)
        elif event.kind == "log":
            if self._blank_error and self._blank_error == event.stream:
                # "ERROR: \r[download] Got error: ... Giving up after 10 retries" arrives as two lines.
                self._blank_error = ""
                joined = Event("error", _item_of(event.text), event.text, event.stream)
                self._own_video(joined, snap)
                self.errors.append(joined)
                snap.phase = ""
            else:
                self._apply_log(event.text)
        snap.overall = self._overall()

    def _list_parts(self, parts: list[dict[str, Any]]) -> None:
        """Note the streams a video is made of, each with its size: exact, worked out from its bitrate, or 0."""
        self._parts, self._listed, self._guessed = {}, set(), set()
        for part in parts:
            if not part.get("format_id"):
                continue
            format_id = str(part["format_id"])
            exact = 0.0 if self._cut else _number(part.get("filesize")) or 0.0
            rough = 0.0 if self._cut else (_number(part.get("filesize_approx"))
                                           or (_number(part.get("tbr")) or 0.0) * 125 * self._snap.duration)
            self._parts[format_id] = int(exact or rough)
            if self._parts[format_id]:
                (self._listed if exact else self._guessed).add(format_id)

    def _list_exact(self, format_id: str, size: int) -> None:
        """Note a stream's exact size."""
        self._parts[format_id] = size
        self._listed.add(format_id)
        self._guessed.discard(format_id)

    def _check_guess(self, format_id: str, downloaded: int, index: int, count: int) -> None:
        """Correct a size worked out from the bitrate when the pieces that arrived show it is far off."""
        at_once = DownloadDefaults.AUTO_FRAGMENTS
        # The bytes include those of the pieces still arriving, on average half of each.
        arriving = min(at_once, count - index) / 2
        share = (index + arriving) / count
        told = downloaded / share
        guess = self._parts[format_id]
        checked = index >= max(count * _CHECKED_FROM, 2 * at_once)
        may_be_off = _MAY_BE_OFF * (1 - share) + arriving / (index + arriving)
        if downloaded > guess or (checked and abs(told - guess) > guess * may_be_off):
            self._parts[format_id] = max(int(told), downloaded)

    def _apply_download(self, data: dict[str, Any]) -> None:
        snap = self._snap
        progress = data.get("p") if isinstance(data.get("p"), dict) else {}
        info = data.get("i") if isinstance(data.get("i"), dict) else {}
        assert isinstance(progress, dict) and isinstance(info, dict)
        status = progress.get("status")
        for key in ("tmpfilename", "filename"):
            if isinstance(progress.get(key), str) and progress[key]:
                self.partials.add(progress[key])
        format_id = str(info.get("format_id") or "")
        downloaded = int(_number(progress.get("downloaded_bytes")) or 0)
        exact = int(_number(progress.get("total_bytes")) or 0)
        snap.is_live = bool(info.get("is_live")) or snap.is_live
        snap.phase = PHASE_DOWNLOAD
        index, count = progress.get("fragment_index"), progress.get("fragment_count")
        position = (downloaded, index if isinstance(index, int) else -1)
        if status == "finished" or position != self._last_bytes:
            # yt-dlp repeats the same line while it retries; only new bytes or a new part count.
            self._last_bytes = position
            self._moved()
        if downloaded > self._first_bytes.setdefault(format_id, downloaded):
            self.received = True
        if status == "finished":
            size = self._done_parts[format_id] = max(exact, downloaded)
            if format_id:  # subtitles and lyrics have none
                self._list_exact(format_id, size)
                self._show_sizes(format_id, 0, 0, None)
            return
        speed = _number(progress.get("speed"))
        eta = _number(progress.get("eta"))
        snap.speed = speed or 0.0
        snap.eta = int(eta) if eta is not None else -1
        # Kept for the share of a download whose size the site doesn't give; never shown as "part 3/9".
        snap.fragment = f"{index}/{count}" if isinstance(index, int) and isinstance(count, int) else ""
        snap.stage = "Recording" if snap.is_live else "Downloading"
        # A listed size holds from start to end, exact or not (then marked "~"): it is the one shown beside
        # the quality that was picked. yt-dlp's running estimate for a stream that comes in pieces changes
        # with every piece (145 MB, 282 MB, 146 MB for one video), so it is never shown: a stream without a
        # size or a bitrate has no total, only how many of its pieces are in.
        if format_id and exact:
            self._list_exact(format_id, exact)
        pieces = None
        if isinstance(index, int) and isinstance(count, int) and count > 0:
            pieces = index / count
            if format_id in self._guessed:
                self._check_guess(format_id, downloaded, index, count)
        self._show_sizes(format_id, downloaded, exact, pieces)

    def _show_sizes(self, format_id: str, downloaded: int, exact: int, pieces: float | None) -> None:
        """Set the video's bytes, total, and share done from its streams: those finished, and the one
        downloading now with its bytes, its exact size (0: not known), and the share of its pieces."""
        snap = self._snap
        done_bytes = sum(self._done_parts.values())
        snap.downloaded = done_bytes + downloaded
        sized = self._listed | self._guessed
        unsized = [part for part in {*self._parts, format_id} if part not in sized and part not in self._done_parts]
        snap.size_approx = bool(self._guessed or unsized)
        expected = 0 if unsized and not exact else sum(self._parts.values()) or exact
        snap.total = max(expected, snap.downloaded) if expected else 0
        if snap.total:
            # A total worked out from the bitrate may be corrected on the way; the share done never goes back for it.
            reached = snap.item_fraction if self._guessed else 0.0
            snap.item_fraction = max(reached, min(snap.downloaded / snap.total, 0.999))
        elif pieces is not None or format_id in self._done_parts:
            streams = max(len(self._parts), len(self._done_parts) + (pieces is not None))
            snap.item_fraction = min((len(self._done_parts) + (pieces or 0.0)) / streams, 0.999)
        else:
            snap.item_fraction = 0.0

    def _apply_log(self, text: str) -> None:
        snap = self._snap
        if _PROGRESS_LOG.match(text):
            self._moved()
        listed = _LIST_WRITTEN.match(text)
        if listed:
            self._pending_list = listed.group("path").strip()
            return
        if text.startswith(_GOT_ERROR):
            if snap.phase == PHASE_DOWNLOAD:
                snap.stage = "Connection trouble, trying again"
            return
        position = _ITEM_OF.match(text)
        if position:
            snap.item_index, snap.item_count = int(position.group(1)), int(position.group(2))
            snap.phase = ""  # until the video's details are read and its download starts
            return
        if _ARCHIVED in text:
            snap.items_done += 1
            snap.archived += 1
            snap.phase = ""
            self._moved()
            skipped = _ARCHIVED_ID.match(text)
            if skipped:
                self.archived_ids.append(skipped.group("id"))
                self._updates.append(("state", (skipped.group("id"), "archived", "")))
            return
        page = _PAGE.search(text)
        if page:
            snap.page = int(page.group(1))
            snap.stage = "Reading the playlist"
            self._moved()
            return
        wait = _WAIT.search(text)
        if wait:
            hours, minutes, seconds = (int(part) for part in wait.groups())
            snap.wait_seconds = hours * 3600 + minutes * 60 + seconds
            snap.stage = "Waiting for the stream to start"
            snap.phase = PHASE_WAIT
            return
        if text.startswith("[wait]") or "Waiting for video" in text:
            snap.stage = "Waiting for the stream to start"
            snap.phase = PHASE_WAIT

    def _overall(self) -> float:
        snap = self._snap
        count = snap.item_count or self._expected
        if count <= 1:
            return 1.0 if snap.items_done else snap.item_fraction
        current = 0.0 if snap.item_fraction >= 1.0 else snap.item_fraction
        return min((snap.items_done + current) / count, 1.0)
