"""Run one download to the end: attempts, retries, file renaming, and the final verdict.

The executor is shared by the command-line tool and the app. Everything that touches the outside
world (the program runner, the clock, the wait between attempts) can be replaced, so tests drive
it with a fake yt-dlp and no network.

Each saved file is finished (renamed, given its lyrics, reported) as soon as yt-dlp moves it into
place, so a playlist's songs reach the library while the rest download. A video whose download stops
moving is set aside: the rest of the list goes first, and it gets fresh links afterwards. A signed-in
list's video that fails in a way the sign-in can cause is downloaded once more by its own link, without
the sign-in, into the list's folder.
"""

from __future__ import annotations

import glob
import json
import os
import queue
import re
import shutil
import subprocess
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from gfgmd.core.analyze import AnalyzeError
from gfgmd.core.archive import ArchiveLock
from gfgmd.core.command import (CHAPTERS_FOLDER, Auth, RunPaths, download_command, first_links, gpu_cut, items_first,
                                items_hold, quick_read, run_marker, staging_folder, url_args)
from gfgmd.core.details import can_start
from gfgmd.core.errors import CATEGORIES, Failure, Policy, classify, folder_failure, given_up, judge
from gfgmd.core.gpu import gpu_encoder
from gfgmd.core.lyrics import Fetch, add_lyrics
from gfgmd.core.naming import MEDIA_EXTENSIONS, clean_stem, finalize_file, inside_root
from gfgmd.core.options import DownloadOptions
from gfgmd.core.progress import PHASE_WAIT, Event, ProgressTracker, Snapshot, listed_entries, read_convert_progress
from gfgmd.core.retry import retry_delay
from gfgmd.core.runner import Runner, run_to_completion
from gfgmd.core.sources import MIX_LIMIT, Source, is_mix
from gfgmd.core.tags import retag
from gfgmd.core.tools import ToolSet
from gfgmd.utils.format import count_media, format_wait

# Conversion and merge failures are retried this many times before the job gives up. An MP4 can't hold every
# video (VP8, say), so a single one's last try is an MKV, which can.
POSTPROCESS_ATTEMPTS = 3
# A playlist's video that fails for a temporary reason this many attempts running is skipped, so one
# video can't keep the whole list trying again forever.
ITEM_ATTEMPTS = 3
# A site that answers with the same one of these errors this many times running, with nothing saved in
# between, is asked no more: without a limit on attempts, the download would hold its place forever.
SAME_TROUBLE_ATTEMPTS = 10
_MAY_NEVER_WORK = {"bot_check", "refused", "extractor_broken", "reload", "unknown"}
# A video downloading without a byte or a new part for this long has stalled (its server stopped
# answering); yt-dlp's own retries would hold the whole list for an hour.
STALL_SECONDS = 90.0
# How often the stall check looks.
_WATCH_EVERY = 1.0
# Failures of a shortcut (see JobExecutor._shortcuts) that reading the link the usual way can't get past.
_NOT_THE_SHORTCUT = frozenset({"disk_full", "access_denied", "folder_missing", "file_locked", "postprocess"})
# yt-dlp's line for a server that didn't answer; it goes on trying that one for minutes.
_NO_ANSWER = "[download] Got error"
# Failures of a stream's server that other streams of the same video, from other servers, can get past.
_OTHER_STREAMS_MAY_WORK = frozenset({"refused", "stalled", "network"})
# What a server says to addresses from the Browser page once they have run out.
_PAGE_EXPIRED = frozenset({"refused", "removed", "auth_required", "cookies_stale", "bot_check", "limited_or_private",
                           "private", "private_signin"})
# After this many stalled videos in one run, each further one waits before the list goes on: every
# restart reads the whole playlist again, and a site may count those requests.
MAX_SET_ASIDE = 5
# Marks a playlist file in the finishing queue, which otherwise holds saved files' details.
_LIST_KEY = "__playlist_file__"
WAITING_FOR_ARCHIVE = "Waiting for another download of the same videos to finish"
# A chapter file as --split-chapters names it in the staging folder: "007 Title [id] (requested-...)".
_CHAPTER_NUMBER = re.compile(r"^(?P<number>\d{3}) (?P<rest>.+)$")
# The format names in "Converting to MP3".
_FORMAT_LABELS = {"mp3": "MP3", "m4a": "M4A", "opus": "Opus", "vorbis": "OGG", "flac": "FLAC", "wav": "WAV"}

# ("listed", [entry dicts]) or ("state", (video id, state, message)); see JobExecutor.take_updates.
Update = tuple[str, Any]


@dataclass(frozen=True)
class JobSpec:
    """Everything one download needs."""

    url: str
    source: Source
    options: DownloadOptions
    paths: RunPaths
    auth: Auth | None = None
    max_attempts: int = 0  # 0 keeps retrying temporary failures until stopped
    retry_delay: int = 10
    skip_ids: tuple[str, ...] = ()
    # Links downloaded in place of `url` (a subscription's new uploads), and a folder named outright.
    urls: tuple[str, ...] = ()
    folder: str = ""
    # A video found on the Browser page: only the details read there download it, never the link, which
    # yt-dlp reads as another video or a smaller one.
    from_page: bool = False

    def __post_init__(self) -> None:
        # A mix has no end: only its first videos download, unless some were picked.
        if is_mix(self.source) and not self.options.items and not self.urls:
            object.__setattr__(self, "options", self.options.with_changes(items=f"1:{MIX_LIMIT}"))

    @property
    def label_quality(self) -> bool:
        """True when finished video names end in their measured quality."""
        return self.options.filename_style != "title"


@dataclass(frozen=True)
class ItemControls:
    """What the person asked of a list's videos, read at the start of each run (see JobExecutor.replan):
    the videos paused, by ID; those to download first, by playlist number, or by link for a list of
    links (a subscription's uploads), in the order asked; and those to try again, by ID, which come
    out of the videos left out as failed."""

    held: tuple[str, ...] = ()
    first: tuple[int, ...] = ()
    first_urls: tuple[str, ...] = ()
    retry: tuple[str, ...] = ()


@dataclass
class JobResult:
    """How a download ended."""

    # done, failed, stopped, needs_auth, disk_full
    state: str
    attempts: int = 0
    files: list[Path] = field(default_factory=list)
    skipped: list[Failure] = field(default_factory=list)
    failure: Failure | None = None
    rename_errors: list[str] = field(default_factory=list)
    # Videos the archive skipped as downloaded before, and their IDs when yt-dlp named them.
    archived: int = 0
    archived_ids: list[str] = field(default_factory=list)
    # "audio", "video", or "photo", for "3 songs saved".
    kind: str = "video"
    # Pictures among `files`, saved by a post's pictures pass ("1 video and 4 pictures saved").
    pictures: int = 0
    # Said after the summary: why a post's pictures couldn't be saved.
    note: str = ""

    @property
    def message(self) -> str:
        """A one-line summary for the user."""
        if self.failure is not None and self.state != "done":
            return self.failure.category.final
        if not self.files and self.archived and not self.skipped:
            return "Already downloaded" if self.archived == 1 else f"All {self.archived} were downloaded before"
        if not self.files and not self.archived and not self.skipped and self.state == "done":
            if self.kind == "photo":
                return "There were no pictures to save"
            return "There was nothing to download: the list is empty"
        # "7 downloaded before, 1 couldn't be downloaded": a count of nothing saved is left out.
        parts = [f"{self._saved_text()} saved"] if self.files else []
        if self.archived:
            parts.append(f"{self.archived} downloaded before")
        if self.skipped:
            failed = len(self.skipped)
            parts.append(f"{failed if parts else count_media(failed, self.kind)} couldn't be downloaded")
        summary = ", ".join(parts) or f"{count_media(0, self.kind)} saved"
        return f"{summary}; {self.note}" if self.note else summary

    def _saved_text(self) -> str:
        """"3 videos", "4 pictures", or "1 video and 4 pictures"."""
        media = len(self.files) - self.pictures
        if not self.pictures:
            return count_media(media, self.kind)
        pictures = count_media(self.pictures, "photo")
        return f"{count_media(media, self.kind)} and {pictures}" if media else pictures


class JobExecutor:
    """Download one link with retries; call run() on a worker thread and stop() from any thread."""

    def __init__(
        self,
        spec: JobSpec,
        tools: Callable[[], ToolSet],
        on_file: Callable[[dict[str, Any], Path], None] | None = None,
        on_event: Callable[[Event], None] | None = None,
        update_tools: Callable[[], bool] | None = None,
        runner: Runner = run_to_completion,
        lyrics_fetch: Fetch | None = None,
        stall_seconds: float = STALL_SECONDS,
        exclusive: bool = True,
        controls: Callable[[], ItemControls] | None = None,
        details: Callable[[], dict[str, Any] | None] | None = None,
    ) -> None:
        self._spec = spec
        # Whether run() holds the archive's lock itself: runs sharing one list's archive side by side
        # (core/lanes.py) are given it by the run that holds it for them all.
        self._exclusive = exclusive
        # What the person asked of the list's videos, read at each run's start (None: nothing asked).
        self._controls = controls
        # Gives the link's details when they are known already, or can be read without yt-dlp.
        self._details = details
        # Whether the current attempt prefers streams in pieces to plain files (see _try_other_streams),
        # and whether it is a shortcut, whose errors are held back while the usual way is still to come.
        self._pieces = False
        self._switched = False
        # Whether this attempt gives way at the first sign that the video's server doesn't answer, and
        # whether it didn't.
        self._impatient = False
        self._unanswered = threading.Event()
        self._held_errors: list[Event] | None = None
        # Set by replan(): the controls changed, so run once more before finishing (`_rerun`), or stop
        # the current run and start again at once (`_replanning`).
        self._plan_lock = threading.Lock()
        self._rerun = False
        self._replanning = False
        self._tools = tools
        self._on_file = on_file
        self._on_event = on_event
        self._update_tools = update_tools
        self._runner = runner
        # How audio jobs look lyrics up online (lyrics.fetch_json); None uses the site's captions only.
        self._lyrics_fetch = lyrics_fetch
        self._stall_seconds = stall_seconds
        self._stop = threading.Event()
        self._attempt_stop = threading.Event()
        # This run's marker for the lines the app reads (see command.run_marker).
        self._marker = run_marker()
        self._tracker = self._new_tracker()
        self._partials: set[str] = set()
        # Finished files, handled one at a time on their own thread while yt-dlp goes on.
        self._finish_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._files_lock = threading.Lock()
        self._finalized: set[str] = set()
        self._saved: list[Path] = []
        self._rename_errors: list[str] = []
        self._attempt_tools: ToolSet | None = None
        # The graphics card encoder an Exact cut encodes with (see core/gpu.py): None until the first
        # attempt asks, and "" for the processor, also after an attempt with the graphics card failed.
        self._encoder: str | None = None
        # Attempts that waited or failed (set-aside videos restart at once and don't count).
        self._retries = 0
        # IDs of the videos this run saved, which a later attempt's archive check names as downloaded.
        self._saved_ids: set[str] = set()
        self._updates_lock = threading.Lock()
        self._updates: list[Update] = []
        # How many videos the current attempt's playlist files listed so far, and how many list files it
        # has read (its first names the download).
        self._list_offset = 0
        self._attempt_lists = 0
        # The IDs of the lists read (a playlist, a channel's tabs), which are no video of their own,
        # and the parts of the link that can name the list.
        self._list_ids: set[str] = set()
        self._link_names = _link_names(spec.url)
        # Each video's own link and its folder below the download root ("" for the root itself), from
        # the item line yt-dlp prints before downloading it.
        self._places: dict[str, tuple[str, str]] = {}

    def stop(self) -> None:
        """Stop the running attempt (or the wait before the next one)."""
        self._stop.set()
        self._attempt_stop.set()

    def replan(self, restart: bool, number: int = 0, url: str = "") -> None:
        """Take changed controls (see ItemControls): `restart` stops the current run and starts the list
        again at once (a paused video stops, one to go first starts; the interrupted video resumes from
        its partial file later), else they apply once the current run ends. With `number` (or `url`),
        a run that doesn't take that video (another run of Videos at once) is left alone."""
        spec = self._spec
        if spec.urls and url and url not in spec.urls:
            return
        if not spec.urls and number and not items_hold(spec.options.items, number):
            return
        with self._plan_lock:
            self._rerun = True
            if restart:
                self._replanning = True
                self._attempt_stop.set()

    def _read_controls(self) -> ItemControls:
        """The controls for the run about to start; changes asked from now on come after it."""
        with self._plan_lock:
            self._rerun = self._replanning = False
        return self._controls() if self._controls is not None else ItemControls()

    def _restarting(self) -> bool:
        """True (once) when the run just ended was stopped to start again with new controls."""
        with self._plan_lock:
            restarting, self._replanning = self._replanning, False
        return restarting

    def _more_asked(self) -> bool:
        """True when a video was resumed or put back since this run started: one more run before done."""
        with self._plan_lock:
            return self._rerun

    @property
    def retries(self) -> int:
        """How many attempts ended in a failure the download waits out (what "Attempt 2 didn't finish" counts)."""
        return self._retries

    def snapshot(self) -> Snapshot:
        """The current attempt's progress, with an audio conversion's from ffmpeg's progress file."""
        tracker = self._tracker
        snap = tracker.snapshot()
        if tracker.converting_since and snap.duration > 0:
            done = read_convert_progress(self._spec.paths.convert_progress, tracker.converting_since)
            if done is not None:
                seconds, speed = done
                snap.convert_fraction = min(seconds / snap.duration, 1.0)
                snap.eta = int((snap.duration - seconds) / speed) if speed > 0 and seconds < snap.duration else -1
        return snap

    def take_updates(self) -> list[Update]:
        """What happened to a playlist's videos since the last call, from any thread.

        ("listed", entries) when yt-dlp listed the playlist, and ("list_title", its name) for the first
        list of an attempt; ("dropped", id) for an entry that turned out to be a list of its own (its
        videos are listed instead); ("state", (id, state, message)) with
        state "archived" (downloaded before), "skipped" (can't be downloaded, such as a private video),
        "failed" (failed this time), "deferred" (its server stopped answering; tried again after the
        rest), or "pending" (being tried again).
        """
        self._pull_tracker()
        with self._updates_lock:
            updates, self._updates = self._updates, []
        return updates

    def _pull_tracker(self) -> None:
        """Move the tracker's "downloaded before" marks here."""
        self._push(self._tracker.take_updates())

    def partial_files(self) -> set[str]:
        """Every partial file yt-dlp reported in any attempt (for removing a cancelled download)."""
        return self._partials | self._tracker.partials

    def run(self, sleep: Callable[[float], bool] | None = None) -> JobResult:
        """Run attempts until the job finishes, fails for good, or is stopped.

        `sleep(seconds)` waits between attempts and returns True when interrupted; the default
        waits on the stop event, so stop() cuts a five-minute wait short.
        """
        spec = self._spec
        result = JobResult("failed", kind=spec.options.kind)
        lock = ArchiveLock(spec.paths.archive, timeout=1.0) if self._exclusive else None
        ended = take_folders(spec.paths, lock, self._stop, lambda: self._tracker.mark_stage(WAITING_FOR_ARCHIVE, PHASE_WAIT),
                             result)
        if ended is not None:
            return ended
        finisher = threading.Thread(target=self._finish_files, daemon=True, name="gfgmd-finish")
        finisher.start()
        try:
            return self._attempts(result, sleep or self._stop.wait)
        finally:
            self._finish_queue.put(None)
            finisher.join()
            if lock is not None:
                lock.release()

    def _attempts(self, result: JobResult, wait: Callable[[float], bool]) -> JobResult:
        """The attempt loop (see run())."""
        spec = self._spec
        skip_ids = list(spec.skip_ids)
        updated = False
        category_counts: dict[str, int] = {}
        as_mkv = False  # the next attempt saves an MKV in place of an MP4
        same_trouble, in_a_row = ("", 0), 0  # the last error and how much was saved by then
        # Videos whose download stalled, left out until the rest is done; those being tried again; and
        # how many times one was set aside in this run.
        deferred: list[str] = []
        released: set[str] = set()
        set_aside = 0
        # How many attempts running each playlist video failed for a reason of its own, and how many
        # times each one stalled.
        item_failures: dict[str, int] = {}
        stall_counts: dict[str, int] = {}
        # A signed-in list's videos already downloaded once on their own without the sign-in.
        alone: set[str] = set()
        # The sign-in the next attempt uses, and how one video failed with it before going on without.
        auth = spec.auth
        with_sign_in: list[Failure] = []
        shortcuts = self._shortcuts()
        while True:
            # Tries so far, this one included; a restart after setting a stalled video aside isn't one.
            result.attempts = self._retries + 1
            controls = self._read_controls()
            for item in controls.retry:  # asked to try again: no longer left out
                for left_out in (skip_ids, deferred):
                    if item in left_out:
                        left_out.remove(item)
                item_failures.pop(item, None)
                stall_counts.pop(item, None)
            urls = first_links(spec.urls, controls.first_urls)
            options = spec.options if spec.urls else spec.options.with_changes(
                items=items_first(spec.options.items, controls.first))
            if as_mkv and options.kind == "video" and options.container == "mp4":
                options = options.with_changes(container="mkv")
            self._begin_attempt(urls)
            try:
                tools = self._tools()
            except RuntimeError as error:
                result.state, result.failure = "failed", Failure(CATEGORIES["tools"], str(error))
                return result
            self._attempt_tools = tools
            with self._files_lock:
                saved_before = len(self._saved)
            # Set-aside and paused videos go first, so the filter's length limit never drops them.
            encoder = self._video_encoder(tools)
            shortcut = shortcuts.pop(0) if shortcuts else ""
            try:
                details = self._known_details() if shortcut == "details" or spec.from_page else b""
            except AnalyzeError as error:
                result.state, result.failure = "failed", error.failure
                return result
            if spec.from_page and not details:
                result.state, result.failure = "failed", Failure(CATEGORIES["page_expired"], "No details left")
                return result
            if shortcut == "details" and not details:
                shortcut = shortcuts.pop(0) if shortcuts else ""
            self._held_errors = [] if shortcut else None
            # One video with another way to get it left: a shortcut, or streams from other servers.
            self._impatient = not spec.source.is_collection and (bool(shortcut) or not self._switched)
            self._unanswered.clear()
            command = download_command(spec.url, spec.source, options, tools, spec.paths, auth,
                                       deferred + list(controls.held) + skip_ids, urls=urls, folder=spec.folder,
                                       marker=self._marker, video_encoder=encoder, details=bool(details),
                                       quick=shortcut == "quick", pieces=self._pieces)
            stalled: list[str] = []
            try:
                code, stopped = self._run_attempt(command, stalled, details)
            except OSError as error:
                result.state, result.failure = "failed", Failure(CATEGORIES["tools"], f"yt-dlp didn't start: {error}")
                return result
            self._finalize(result)
            self._count_archived(result, saved_before)
            if self._stop.is_set():
                result.state = "stopped"
                return result
            if self._restarting():
                continue  # a video was paused or put first: start again with that, no try counted
            if code != 0 and encoder:
                # The graphics card may be what failed (a driver, another program holding the encoder):
                # the processor encodes from here on.
                self._encoder = ""
            signed_in, single = auth is not None, not spec.source.is_collection
            failures = [classify(event.text, self._video_id(str(event.data.get("id", ""))), signed_in, single)
                        for event in self._tracker.errors if not _harmless(event.text)]
            if spec.from_page:
                failures = [replace(failure, category=CATEGORIES["page_expired"])
                            if failure.category.key in _PAGE_EXPIRED else failure for failure in failures]
            usual_next = bool(shortcut) and code != 0 and (bool(stalled) or not stopped) \
                and not any(failure.category.key in _NOT_THE_SHORTCUT for failure in failures)
            self._release_errors(usual_next)
            if usual_next:
                if stalled:
                    self._try_other_streams("stalled")
                continue  # the shortcut didn't work: the next one or the usual way at once, no try counted
            # Whether this attempt got anywhere (saved a video, or found one saved before): only then
            # does a video's own failure count against it, not when the whole connection is down.
            with self._files_lock:
                progressed = len(self._saved) > saved_before
            progressed = progressed or self._tracker.snapshot().archived > 0
            if stalled and code != 0:
                # Whatever can never download is left out from now on, as after any attempt.
                for failure in failures:
                    if failure.category.policy is Policy.SKIP and failure.item_id and failure.item_id not in skip_ids:
                        skip_ids.append(failure.item_id)
                        result.skipped.append(failure)
                stuck = stalled[0]
                result.failure = Failure(CATEGORIES["stalled"], f"No progress for {self._stall_seconds:.0f} s",
                                         stuck)
                if not spec.source.is_collection:
                    # One video: nothing else to go on with, so wait as for a dropped connection.
                    self._try_other_streams("stalled")
                    if self._out_of_retries(result) or self._wait_to_retry(wait, "stalled", result):
                        return result
                    continue
                set_aside += 1
                stall_counts[stuck] = stall_counts.get(stuck, 0) + 1
                if stall_counts[stuck] >= ITEM_ATTEMPTS:
                    # Its server never answers: left out, so the rest of the list can finish.
                    released.discard(stuck)
                    if stuck in deferred:
                        deferred.remove(stuck)
                    if stuck not in skip_ids:
                        skip_ids.append(stuck)
                        result.skipped.append(given_up(result.failure))
                    self._push([("state", (stuck, "skipped", CATEGORIES["stalled"].final))])
                    continue
                # It stalled again after its second chance, or while it should have been left out
                # (the filter can't name every ID), or the list keeps stalling: wait before going on.
                again = stuck in released or stuck in deferred or set_aside > MAX_SET_ASIDE
                released.discard(stuck)
                if stuck not in deferred:
                    deferred.append(stuck)
                self._push([("state", (stuck, "deferred", CATEGORIES["stalled"].message))])
                if again and (self._out_of_retries(result) or self._wait_to_retry(wait, "stalled", result)):
                    return result
                continue  # the rest of the list goes first
            if stopped and code != 0:
                result.state = "stopped"
                return result
            if code != 0 and not failures and any(_harmless(event.text) for event in self._tracker.errors):
                code = 0  # only yt-dlp's own note that it couldn't rewrite the playlist file
            if code != 0 and failures and spec.auth is not None and spec.source.is_collection:
                failures = self._without_sign_in(failures, alone, result)
                if self._stop.is_set():
                    result.state = "stopped"
                    return result
                if not failures:
                    code = 0  # the videos that failed were saved on their own
            if code != 0 and single and not spec.from_page:
                if auth is None and with_sign_in:
                    failures, auth = with_sign_in, spec.auth  # the sign-in wasn't the reason
                elif auth is not None and not with_sign_in and any(self._sign_in_may_cause(failure) for failure in failures):
                    with_sign_in, auth = failures, None
                    shortcuts = ["quick"] if quick_read(spec.source, spec.options, False) else []
                    self._tracker.mark_stage("Trying without your sign-in")
                    continue  # at once, no try counted
            if code == 0:
                if deferred:
                    self._release(deferred, released)
                    continue
                if self._more_asked():
                    continue  # a video was resumed or put back meanwhile
                result.state = "done"
                return result
            if not failures:
                failures = [Failure(CATEGORIES["unknown"], f"yt-dlp exited with status {code}")]
            if spec.source.is_collection:
                failures = _give_up_on_repeats(failures, item_failures, progressed)
            verdict = judge(failures)
            result.failure = verdict.headline
            for failure in verdict.failures:
                if failure.category.policy is Policy.SKIP and failure.item_id and failure.item_id not in skip_ids:
                    skip_ids.append(failure.item_id)
                    result.skipped.append(failure)
            policy = verdict.policy
            headline = verdict.headline
            key = headline.category.key if headline else "unknown"
            category_counts[key] = category_counts.get(key, 0) + 1
            self._try_other_streams(key)
            if policy is Policy.SKIP:
                if deferred:
                    # The rest is done apart from what can't be downloaded; now the stalled videos.
                    self._release(deferred, released)
                    continue
                if self._more_asked():
                    continue  # a video was resumed or put back meanwhile
                # Done when anything else in the list was saved or was already saved before;
                # a single video, or a list whose every item failed for good, has failed.
                snap = self._tracker.snapshot()
                others = bool(result.files) or result.archived > 0 or snap.item_count > len(result.skipped)
                result.state = "done" if others else "failed"
                return result
            if policy is Policy.STOP:
                result.state = "needs_auth" if headline and headline.category.action == "signin" else "failed"
                return result
            if policy is Policy.PAUSE_QUEUE:
                result.state = "disk_full"
                return result
            if policy is Policy.UPDATE and not updated and self._update_tools is not None:
                updated = True
                self._tracker.mark_stage("Updating the download tools", PHASE_WAIT)
                if self._update_tools():
                    continue
            # A link that could hold many videos (an unknown page, a file) often holds one.
            many = spec.source.is_collection and self._tracker.snapshot().item_count > 1
            one_of_many = many and headline is not None and bool(headline.item_id)
            if key == "postprocess" and not one_of_many:
                if category_counts[key] >= POSTPROCESS_ATTEMPTS:
                    result.state = "failed"
                    return result
                as_mkv = category_counts[key] == POSTPROCESS_ATTEMPTS - 1 and not many
            # The connection comes back by itself; a site that refuses the same way every time doesn't change.
            saved = len(self._saved)
            in_a_row = in_a_row + 1 if (key, saved) == same_trouble else 1
            same_trouble = (key, saved)
            if key in _MAY_NEVER_WORK and in_a_row >= SAME_TROUBLE_ATTEMPTS:
                result.state = "failed"
                return result
            if self._out_of_retries(result):
                return result
            if as_mkv and key == "postprocess":
                continue  # at once: what is downloaded only goes into another kind of file
            if self._wait_to_retry(wait, key, result):
                return result

    def _shortcuts(self) -> list[str]:
        """Faster ways to start than yt-dlp reading the link, in the order they are tried: from details
        known already, then as the YouTube client that needs no JavaScript challenge."""
        spec = self._spec
        if spec.urls or spec.from_page:
            return []
        quick = quick_read(spec.source, spec.options, spec.auth is not None)
        return (["details"] if self._details is not None else []) + (["quick"] if quick else [])

    def _known_details(self) -> bytes:
        """The link's details for yt-dlp to download from; empty when there are none it can use.
        Raises AnalyzeError when the link can't be downloaded at all."""
        info = self._details() if self._details is not None else None
        return json.dumps(info).encode() if info is not None and can_start(info, self._spec.options) else b""

    def _release_errors(self, retrying: bool) -> None:
        """Report the errors a shortcut met: as warnings when the usual way comes next, else as they are."""
        held, self._held_errors = self._held_errors, None
        for event in held or []:
            self._report(replace(event, kind="warning") if retrying else event)

    def _try_other_streams(self, key: str) -> None:
        """Have the next attempt take the other kind of streams (in pieces, or plain files) when this
        one's server sent nothing at all; one that got somewhere goes on from its partial file."""
        if key in _OTHER_STREAMS_MAY_WORK and not self._tracker.received:
            self._pieces = not self._pieces
            self._switched = True

    def _count_archived(self, result: JobResult, saved_before: int) -> None:
        """Note the videos the archive skipped, leaving out this run's own: a later attempt walks the list
        again and finds the `saved_before` files earlier attempts saved there (yt-dlp often names them
        by title, so they can't all be told apart by ID)."""
        tracker = self._tracker
        with self._files_lock:
            own = sum(1 for video_id in tracker.archived_ids if video_id in self._saved_ids)
            saved = set(self._saved_ids)
        result.archived = max(result.archived, tracker.snapshot().archived - max(own, saved_before))
        result.archived_ids += [video_id for video_id in tracker.archived_ids
                                if video_id not in result.archived_ids and video_id not in saved]

    def _out_of_retries(self, result: JobResult) -> bool:
        """Count a retry; True (with the job failed) when the attempts allowed are used up."""
        self._retries += 1
        if self._spec.max_attempts and self._retries >= self._spec.max_attempts:
            result.state = "failed"
            return True
        return False

    def _wait_to_retry(self, wait: Callable[[float], bool], key: str, result: JobResult) -> bool:
        """Wait before the next attempt; True (with the job stopped) when stopped meanwhile."""
        delay = retry_delay(self._retries, self._spec.retry_delay, key)
        reason = result.failure.category.cause if result.failure is not None else ""
        self._tracker.mark_stage(f"Trying again {format_wait(delay)}", PHASE_WAIT, reason)
        if wait(delay) or self._stop.is_set():
            result.state = "stopped"
            return True
        return False

    def _without_sign_in(self, failures: list[Failure], tried: set[str], result: JobResult) -> list[Failure]:
        """Download a signed-in list's videos that failed in a way the sign-in can cause once more, each by
        its own link without the sign-in, into the folder yt-dlp chose for it; the failures of those saved
        are left out. A video that fails this way too keeps its first failure, and its row says so."""
        with self._updates_lock:
            places = dict(self._places)
        retried: dict[str, Failure] = {}  # each video's first failure
        for failure in failures:
            item = failure.item_id
            fresh = item not in tried and item not in retried
            if fresh and item in places and failure.category.key in _SIGN_IN_MAY_CAUSE:
                retried[item] = failure
        if not retried:
            return failures
        tried.update(retried)
        folders: dict[str, list[str]] = {}
        for item in retried:
            link, folder = places[item]
            folders.setdefault(folder, []).append(link)
        list_tracker = self._tracker
        self._tracker = self._new_tracker()
        self._tracker.mark_stage("Trying without your sign-in")
        self._push([("state", (item, "pending", "")) for item in retried])
        try:
            for folder, links in folders.items():
                if not self._stop.is_set():
                    self._run_alone(links, folder)
        finally:
            self._pull_tracker()
            self._partials |= self._tracker.partials
            self._tracker = list_tracker
        self._finalize(result)
        with self._files_lock:
            saved = set(self._saved_ids)
        self._push([("state", (item, "skipped" if failure.category.policy is Policy.SKIP else "failed",
                               failure.category.final)) for item, failure in retried.items() if item not in saved])
        return [failure for failure in failures if failure.item_id not in saved]

    def _sign_in_may_cause(self, failure: Failure) -> bool:
        """True when one video may download without the sign-in; what often passes by itself is first tried again."""
        passes = failure.category.policy is Policy.RETRY or failure.category.key == "refused"
        return failure.category.key in _SIGN_IN_MAY_CAUSE | {"cookies_stale"} and (self._retries > 0 or not passes)

    def _video_encoder(self, tools: ToolSet) -> str:
        """The graphics card encoder for an Exact cut, found the first time one is asked for ("" for
        the processor, or when the download encodes nothing)."""
        if self._encoder is None:
            self._encoder = gpu_encoder(tools.ffmpeg, self._spec.paths.cache_dir) if gpu_cut(self._spec.options) else ""
        return self._encoder

    def _run_alone(self, links: list[str], folder: str) -> None:
        """One yt-dlp run for videos by their own links, without the sign-in, saved in `folder`."""
        spec, tools = self._spec, self._attempt_tools
        if tools is None:
            return
        # Whatever the list's choices picked out of it (--playlist-items) doesn't apply to its videos' own links.
        options = spec.options.with_changes(items="")
        command = download_command(links[0], Source("video", "", spec.source.site), options, tools, spec.paths,
                                   urls=links, folder=folder, marker=self._marker,
                                   video_encoder=self._video_encoder(tools))
        batch = url_args(links, spec.paths.job_dir)[1]
        try:
            if batch:
                (spec.paths.job_dir / "urls.txt").write_text(batch, encoding="utf-8")
            self._run_attempt(command, [])
        except OSError:
            return  # yt-dlp didn't start: the videos keep their failures

    def _release(self, deferred: list[str], released: set[str]) -> None:
        """Try the set-aside videos again, with fresh links, now that the rest of the list is done."""
        self._push([("state", (item, "pending", "")) for item in deferred])
        released.update(deferred)
        deferred.clear()

    def _begin_attempt(self, urls: Sequence[str] = ()) -> None:
        """A fresh tracker, keeping what the last one noted; a fresh playlist file to read; and the
        batch file of `urls`, the links this run downloads in place of the list."""
        self._pull_tracker()
        self._partials |= self._tracker.partials
        self._tracker = self._new_tracker()
        with self._updates_lock:
            self._list_offset = 0
            self._attempt_lists = 0
        # yt-dlp leaves an existing playlist file alone, and then never says where it is.
        shutil.rmtree(self._spec.paths.lists, ignore_errors=True)
        batch = url_args(urls, self._spec.paths.job_dir)[1] if urls else ""
        if batch:
            self._spec.paths.job_dir.mkdir(parents=True, exist_ok=True)
            (self._spec.paths.job_dir / "urls.txt").write_text(batch, encoding="utf-8")

    def _new_tracker(self) -> ProgressTracker:
        options = self._spec.options
        label = _FORMAT_LABELS.get(options.audio_format, "") if options.kind == "audio" else ""
        return ProgressTracker(convert_label=label, marker=self._marker)

    def _run_attempt(self, command: list[str], stalled: list[str], details: bytes = b"") -> tuple[int, bool]:
        """Run yt-dlp once, stopping it when the job stops or its current video stalls (noted in `stalled`);
        it reads `details` from its input."""
        attempt_stop = threading.Event()
        with self._plan_lock:  # a restart asked as this run starts stops it at once (see replan)
            self._attempt_stop = attempt_stop
            if self._replanning:
                attempt_stop.set()
        if self._stop.is_set():
            attempt_stop.set()
        done = threading.Event()

        def watch() -> None:
            while not done.wait(_WATCH_EVERY):
                if self._stop.is_set():
                    attempt_stop.set()
                    return
                stuck = self._tracker.stalled(self._stall_seconds)
                if self._unanswered.is_set():
                    stuck = self._tracker.snapshot().item_id
                if stuck:
                    stalled.append(stuck)
                    attempt_stop.set()
                    return

        watcher = threading.Thread(target=watch, daemon=True, name="gfgmd-stall-check")
        watcher.start()
        try:
            return self._runner(command, self._feed, attempt_stop, **({"feed": details} if details else {}))
        finally:
            done.set()
            watcher.join()

    def _push(self, updates: list[Update]) -> None:
        if updates:
            with self._updates_lock:
                self._updates.extend(updates)

    def _feed(self, stream: str, line: str) -> None:
        tracker = self._tracker
        event = tracker.feed(stream, line)
        listed = tracker.pop_list_file()
        if listed:
            # Read on the finishing thread: a channel's list can be megabytes, and the reader must keep up.
            self._finish_queue.put({_LIST_KEY: listed})
        self._pull_tracker()
        if self._impatient and not tracker.received and event.kind == "log" and event.text.startswith(_NO_ANSWER):
            self._unanswered.set()
        if event.kind == "item":
            self._note_place(event.data)
            self._note_scratch(tracker, event.data)
        elif event.kind == "file":
            self._finish_queue.put(dict(event.data))
        elif event.kind == "error" and self._held_errors is not None:
            self._held_errors.append(event)
            return
        self._report(event)

    def _report(self, event: Event) -> None:
        """Pass an event on, noting a video's failure."""
        if event.kind == "error" and event.data.get("id") and not self._is_list(str(event.data["id"])):
            spec = self._spec
            failure = classify(event.text, str(event.data["id"]), spec.auth is not None, not spec.source.is_collection)
            state = "skipped" if failure.category.policy is Policy.SKIP else "failed"
            self._push([("state", (failure.item_id, state, failure.category.final))])
        if self._on_event is not None:
            self._on_event(event)

    def _note_place(self, data: dict[str, Any]) -> None:
        """Note a video's own link and the folder yt-dlp is about to save it in."""
        video_id, link, filename = (str(data.get(key) or "") for key in ("id", "webpage_url", "filename"))
        if not video_id or not filename or not link.startswith(("https://", "http://")):
            return
        try:
            folder = Path(filename).parent.relative_to(self._spec.paths.root)
        except ValueError:
            return  # never outside the download folder
        with self._updates_lock:
            self._places[video_id] = (link, "" if folder == Path(".") else folder.as_posix())

    def _note_scratch(self, tracker: ProgressTracker, data: dict[str, Any]) -> None:
        """Note where yt-dlp keeps a video's unfinished files before any progress line names them.

        It writes the thumbnail, an empty part, and the fragment list there first, so a video whose
        server never sends a byte (it stalls, or is cancelled first) still has them deleted with the
        download's other unfinished files.
        """
        filename = str(data.get("filename") or "")
        if not filename:
            return
        try:
            relative = Path(filename).relative_to(self._spec.paths.root)
        except ValueError:
            return  # never outside the download folder
        tracker.partials.add(str(staging_folder(self._spec.paths, self._pieces) / relative))

    def _video_id(self, item_id: str) -> str:
        """The ID an error names when it is a video's; "" for the list's own (an error about the list)."""
        return "" if item_id and self._is_list(item_id) else item_id

    def _is_list(self, item_id: str) -> bool:
        """True for the playlist's or a tab's own ID (a part of its link, or a list file read): an error
        about the list, not one of its videos, so it gets no row of its own."""
        with self._updates_lock:
            return item_id in self._link_names or item_id in self._list_ids

    def _finish_files(self) -> None:
        """On its own thread: finish each saved file as yt-dlp reports it, until run() ends.

        Nothing may end this thread early: each attempt waits for it to finish every file.
        """
        while True:
            info = self._finish_queue.get()
            try:
                if info is None:
                    return
                if _LIST_KEY in info:
                    self._read_list(str(info[_LIST_KEY]))
                else:
                    self._finish(info)
            except Exception as error:  # the thread's boundary: note it with the file, go on with the next
                name = Path(str(info.get("filepath") or info.get(_LIST_KEY) or "")).name if info else ""
                with self._files_lock:
                    self._rename_errors.append(f"{name}: {error!r}")
            finally:
                self._finish_queue.task_done()

    def _read_list(self, path: str) -> None:
        """Hand on the videos a playlist file lists; a list inside another (a tab, an album) replaces its entry.

        Only files in this run's own list folder are read, whatever yt-dlp's output names.
        """
        if not inside_root(Path(path), self._spec.paths.lists):
            return
        try:
            info = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return  # without the list, the videos still show as they download
        if not isinstance(info, dict):
            return
        with self._updates_lock:
            first = self._attempt_lists == 0
            self._attempt_lists += 1
            entries = listed_entries(info, self._list_offset)
            self._list_offset += len(entries)
        updates: list[Update] = []
        if first and info.get("title"):
            updates.append(("list_title", str(info["title"])))
        if info.get("id"):
            updates.append(("dropped", str(info["id"])))
            with self._updates_lock:
                self._list_ids.add(str(info["id"]))
        if entries:
            updates.append(("listed", entries))
        self._push(updates)

    def _finish(self, info: dict[str, Any]) -> None:
        """Rename one saved file to its clean name, add lyrics to a song, and report it (once per file)."""
        path = str(info.get("filepath") or "")
        tools = self._attempt_tools
        with self._files_lock:
            if not path or path in self._finalized or tools is None:
                return
            self._finalized.add(path)
        if not inside_root(Path(path), self._spec.paths.root):
            return  # yt-dlp saves only in the download folder; anything else is never touched
        if self._spec.options.split_chapters and self._finish_chapters(info, Path(path), tools):
            return
        try:
            final = finalize_file(Path(path), self._spec.paths.root, tools.ffprobe, self._spec.label_quality)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            with self._files_lock:
                self._rename_errors.append(f"{Path(path).name}: {error}")
            final = Path(path)
        if not final.exists():
            return
        self._add_lyrics(final, info, tools)
        with self._files_lock:
            self._saved.append(final)
            if info.get("id"):
                self._saved_ids.add(str(info["id"]))
        if self._on_file is not None:
            self._on_file(info, final)

    def _finish_chapters(self, info: dict[str, Any], whole: Path, tools: ToolSet) -> bool:
        """Finish a video split into chapters: move its chapter files from their staging folder into a
        folder named after the video, give each its clean name, its own title and track number (the
        video's title as the album), and lyrics, report each one, and delete the whole file.

        False when the video had no chapters to split (yt-dlp then saves it whole), so it is finished
        as one file.
        """
        video_id = str(info.get("id") or "")
        staging = whole.parent / f"{CHAPTERS_FOLDER}{video_id}"
        root = self._spec.paths.root
        if not video_id or not staging.is_dir() or not inside_root(staging, root):
            return False
        numbered = [(int(match.group("number")), match.group("rest"), path) for path in sorted(staging.iterdir())
                    if path.is_file() and path.suffix[1:].lower() in MEDIA_EXTENSIONS
                    and (match := _CHAPTER_NUMBER.match(path.name))]
        if not numbered:
            return False
        folder = whole.parent / clean_stem(whole.stem)
        folder.mkdir(exist_ok=True)
        listed = info.get("chapters")
        chapters: list[Any] = listed if isinstance(listed, list) else []
        album = str(info.get("title") or clean_stem(whole.stem))
        width = 2 if len(numbered) < 100 else 3
        for number, rest, staged in numbered:
            found = chapters[number - 1] if 0 < number <= len(chapters) else None
            chapter: dict[str, Any] = found if isinstance(found, dict) else {}
            # The staged name carries the video's ID and request, so a file of that name is this app's own
            # (left by an interrupted run) and is replaced; the clean name below never overwrites one.
            moved = folder / f"{number:0{width}d} {rest}"
            os.replace(staged, moved)
            try:
                final = finalize_file(moved, root, tools.ffprobe, self._spec.label_quality)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                with self._files_lock:
                    self._rename_errors.append(f"{moved.name}: {error}")
                final = moved
            if not final.exists():
                continue
            title = str(chapter.get("title") or "").strip() or clean_stem(rest.rsplit(".", 1)[0])
            retag(final, {"title": title, "track": f"{number}/{len(numbered)}", "album": album},
                  tools.ffmpeg, tools.ffprobe)
            song = {**info, "title": title, "track": title, "album": album, "filepath": str(final)}
            if isinstance(chapter.get("start_time"), (int, float)) and isinstance(chapter.get("end_time"), (int, float)):
                song["duration"] = chapter["end_time"] - chapter["start_time"]
            self._add_lyrics(final, song, tools)
            with self._files_lock:
                self._saved.append(final)
            if self._on_file is not None:
                self._on_file(song, final)
        with self._files_lock:
            self._saved_ids.add(video_id)
        self._drop_whole(whole)
        shutil.rmtree(staging, ignore_errors=True)
        return True

    @staticmethod
    def _drop_whole(whole: Path) -> None:
        """Delete the whole file a split leaves, with its own side files (they share its staged name, so
        nothing else matches)."""
        for path in [whole, *whole.parent.glob(f"{glob.escape(whole.stem)}.*")]:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                continue  # held open (a virus scan): the chapters are saved, the whole file stays

    def _finalize(self, result: JobResult) -> None:
        """After an attempt: finish what yt-dlp reported, then anything only its own journal recorded."""
        self._finish_queue.join()
        for info in read_journal(self._spec.paths.journal):
            self._finish_queue.put(info)
        self._finish_queue.join()
        with self._files_lock:
            result.files = list(self._saved)
            result.rename_errors = list(self._rename_errors)

    def _add_lyrics(self, audio: Path, info: dict[str, Any], tools: ToolSet) -> None:
        """Save timed lyrics beside a finished audio file and put plain lyrics in its tags; the file's
        details then say it has lyrics (info["_lyrics"])."""
        options = self._spec.options
        # A part of a song has no lyrics of its own to line up with.
        if options.kind != "audio" or not options.lyrics or options.has_section:
            return
        online = options.lyrics_online and self._lyrics_fetch is not None
        found = add_lyrics(audio, info, options.subtitle_langs, online, tools.ffmpeg, tools.ffprobe,
                           self._lyrics_fetch or (lambda _url: None))
        info["_lyrics"] = found.synced or found.embedded


def take_folders(paths: RunPaths, lock: ArchiveLock | None, stop: threading.Event, on_wait: Callable[[], object],
                 result: JobResult) -> JobResult | None:
    """Make the download's folders and take its archive's lock, waiting while another download of the
    same videos holds it (`on_wait` says so); None when the download can go on, else how it ended."""
    try:
        paths.prepare()
        while lock is not None and not lock.acquire():
            on_wait()
            if stop.is_set():
                result.state = "stopped"
                return result
    except OSError as error:  # the download folder is full, not allowed, or not there
        result.failure = folder_failure(error)
        result.state = "disk_full" if result.failure.category.key == "disk_full" else "failed"
        return result
    return None


def _link_names(url: str) -> set[str]:
    """The parts of a list's link that can name the list itself (path parts, query values), but not a
    video it also names (a watch link's v=, which yt-dlp downloads alone when the list can't be read)."""
    parts = urlsplit(url)
    names = {part for part in parts.path.split("/") if part}
    return names | {value for key, value in parse_qsl(parts.query) if key != "v" and value}


def _give_up_on_repeats(failures: list[Failure], counts: dict[str, int], progressed: bool) -> list[Failure]:
    """Count each playlist video's temporary failures of its own; one that failed ITEM_ATTEMPTS attempts
    running is skipped from now on, so the rest of the list can finish. A video that went through is
    forgotten. Rate limits and bot checks never count, nor does an attempt that got nowhere (the whole
    list failing at once means the connection, not the videos)."""
    failing = {failure.item_id for failure in failures
               if failure.item_id and failure.category.policy in (Policy.RETRY, Policy.UPDATE)
               and failure.category.key not in _NOT_THE_VIDEO}
    for item in list(counts):
        if item not in failing:
            del counts[item]
    if not progressed:
        return failures
    for item in failing:
        counts[item] = counts.get(item, 0) + 1
    return [given_up(failure) if failure.item_id in failing and counts[failure.item_id] >= ITEM_ATTEMPTS
            else failure for failure in failures]


# Failures of a signed-in download that one without the sign-in can get past: a site can refuse
# a signed-in download of a video anyone can watch (YouTube's signed-in players can break off partway or
# offer fewer formats).
_SIGN_IN_MAY_CAUSE = frozenset({"network", "unknown", "bot_check", "refused", "reload", "extractor_broken", "format",
                                "no_formats"})

# Temporary failures that say nothing about one video: the site limiting or refusing downloads, a bot check, or a
# stall (counted on its own). A dropped connection counts only when the same attempt got somewhere,
# so an outage never does, while a video whose server never answers your PC is given up on.
_NOT_THE_VIDEO = frozenset({"rate_limited", "bot_check", "refused", "stalled"})


def _harmless(error: str) -> bool:
    """True for yt-dlp's note that it couldn't rewrite a playlist file at the end; the videos are fine."""
    return error.startswith("Cannot write") and "playlist metadata" in error


def read_journal(journal: Path) -> list[dict[str, Any]]:
    """The finished files yt-dlp wrote to its journal, skipping a line cut short by a crash.

    One that can't be read (its drive was pulled out) lists nothing for now; the download's next try reads it.
    """
    try:
        text = journal.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    entries: list[dict[str, Any]] = []
    for line in text.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            entries.append(value)
    return entries
