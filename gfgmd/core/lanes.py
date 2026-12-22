"""Download one list several videos at a time ("Videos at once").

A list normally downloads one video after another in one yt-dlp run. With Videos at once above one,
a few runs of the same list go side by side, each taking every Nth video (lane 1 takes videos 1, 5,
9, ...; lane 2 takes 2, 6, 10, ...), so the list still saves roughly in its order. Each run is a
JobExecutor with a scratch folder of its own; the archive's lock is held once for all of them, and
their progress, updates, and results are put together, so the queue and the command line see one
download.
"""

from __future__ import annotations

import shutil
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from gfgmd.core.archive import ArchiveLock, gather_archives
from gfgmd.core.errors import classify, folder_failure
from gfgmd.core.jobs import WAITING_FOR_ARCHIVE, JobExecutor, JobResult, JobSpec, Update, take_folders
from gfgmd.core.progress import PHASE_DOWNLOAD, PHASE_POST, PHASE_WAIT, Snapshot
from gfgmd.core.tools import ToolSet

# How a list's states rank when its runs ended differently: one that needs a sign-in names the whole
# download, and a list is done only when every run is.
_STATE_RANK = ("needs_auth", "disk_full", "stopped", "failed", "done")


def lane_items(items: str, lane: int, lanes: int) -> str | None:
    """The --playlist-items of one of `lanes` runs sharing a list (`lane` from 0): every range of the
    chosen videos stepped by `lanes`, and single videos dealt out in turn. "" when this run gets none,
    None when the choice can't be shared out (an open end, a step, or a count from the end)."""
    if not items.strip():
        return f"{lane + 1}::{lanes}"
    parts: list[str] = []
    singles = 0
    for part in (piece.strip() for piece in items.split(",")):
        if not part:
            continue
        first, dash, last = part.replace("-", ":", 1).partition(":")
        if not dash:
            if not first.isdigit():
                return None
            if singles % lanes == lane:
                parts.append(first)
            singles += 1
            continue
        if not first.isdigit() or not last.isdigit():
            return None
        start, end = int(first) + lane, int(last)
        if start <= end:
            parts.append(f"{start}:{end}:{lanes}")
    return ",".join(parts)


def lane_specs(spec: JobSpec, lanes: int) -> list[JobSpec]:
    """The runs that share a list's videos, each with its own scratch folder; just `spec` for one run,
    one video, or a choice of videos that can't be shared out."""
    if lanes <= 1 or not spec.source.is_collection:
        return [spec]

    def lane(number: int, **changes: Any) -> JobSpec:
        # Its own scratch folder, and its own copy of the archive (see LanesExecutor.run).
        folder = spec.paths.job_dir / f"lane-{number + 1}"
        return replace(spec, paths=replace(spec.paths, job_dir=folder, archive=folder / spec.paths.archive.name),
                       **changes)

    if spec.urls:  # a subscription's new uploads, by their own links
        return [lane(number, urls=spec.urls[number::lanes]) for number in range(min(lanes, len(spec.urls)))]
    picks = [lane_items(spec.options.items, number, lanes) for number in range(lanes)]
    if any(pick is None for pick in picks):
        return [spec]
    # The options' items are rebuilt from items already checked, so they aren't checked again.
    return [lane(number, options=replace(spec.options, items=pick)) for number, pick in enumerate(picks) if pick]


class LanesExecutor:
    """A list downloading several videos at once, with JobExecutor's interface: run() on a worker
    thread, stop() from any thread, and the progress, updates, and partial files of all its runs."""

    def __init__(self, spec: JobSpec, tools: Callable[[], ToolSet], lanes: int, **executor_options: Any) -> None:
        self._spec = spec
        self._specs = lane_specs(spec, lanes)
        self._executors = [JobExecutor(lane, tools, exclusive=False, **executor_options) for lane in self._specs]
        self._stop = threading.Event()
        self._waiting = False

    @property
    def lanes(self) -> int:
        """How many runs share the list."""
        return len(self._executors)

    def stop(self) -> None:
        """Stop every run (or the wait for the archive)."""
        self._stop.set()
        for executor in self._executors:
            executor.stop()

    def replan(self, restart: bool, number: int = 0, url: str = "") -> None:
        """Take changed controls (see JobExecutor.replan): only the run that takes the video acts on it."""
        for executor in self._executors:
            executor.replan(restart, number, url)

    @property
    def retries(self) -> int:
        """The most attempts any run waited out (what "Attempt 2 didn't finish" counts)."""
        return max(executor.retries for executor in self._executors)

    def snapshot(self) -> Snapshot:
        """The runs' progress as one: the leading run's, with every run's speed added up and each run's
        own snapshot in `lanes`."""
        if self._waiting:
            return Snapshot(stage=WAITING_FOR_ARCHIVE, phase=PHASE_WAIT)
        return combine([executor.snapshot() for executor in self._executors])

    def take_updates(self) -> list[Update]:
        """Every run's updates since the last call (see JobExecutor.take_updates)."""
        return [update for executor in self._executors for update in executor.take_updates()]

    def partial_files(self) -> set[str]:
        """Every partial file any run reported."""
        return set().union(*(executor.partial_files() for executor in self._executors))

    def run(self, sleep: Callable[[float], bool] | None = None) -> JobResult:
        """Run every run to its end side by side, holding the archive's lock for them all.

        yt-dlp runs side by side can't append to one archive (their lines could overwrite one another),
        so each run gets a copy of it, and what the runs saved goes back into it once they end, by this
        run alone; what an earlier run cut short left in its copies goes back first.
        """
        spec = self._spec
        lock = ArchiveLock(spec.paths.archive, timeout=1.0)
        self._waiting = True
        try:
            ended = take_folders(spec.paths, lock, self._stop, lambda: None, JobResult("failed", kind=spec.options.kind))
        finally:
            self._waiting = False
        if ended is not None:
            return ended
        try:
            self._share_archive()
        except OSError as error:
            lock.release()
            result = JobResult("failed", failure=folder_failure(error), kind=spec.options.kind)
            result.state = "disk_full" if result.failure is not None and result.failure.category.key == "disk_full" \
                else "failed"
            return result
        results: list[JobResult | None] = [None] * len(self._executors)

        def run_lane(number: int, executor: JobExecutor) -> None:
            try:
                results[number] = executor.run(sleep)
            except Exception as error:  # a run's boundary: the list fails with it, the other runs finish
                results[number] = JobResult("failed", failure=classify(repr(error)), kind=spec.options.kind)

        threads = [threading.Thread(target=run_lane, args=(number, executor), daemon=True, name=f"gfgmd-lane-{number + 1}")
                   for number, executor in enumerate(self._executors)]
        unrecorded = False
        try:
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        finally:
            try:
                gather_archives(spec.paths.archive, (lane.paths.archive for lane in self._specs))
            except OSError:  # the runs' copies stay, and go back in at the list's next run (see _share_archive)
                unrecorded = True
            lock.release()
        result = merge([result for result in results if result is not None], spec.options.kind)
        if unrecorded:
            result.note = "the list's record of downloaded videos catches up at its next download"
        return result

    def _share_archive(self) -> None:
        """Give each run a copy of the list's archive, after taking back what earlier copies gained."""
        archive = self._spec.paths.archive
        copies = [lane.paths.archive for lane in self._specs]
        gather_archives(archive, (copy for copy in copies if copy != archive))
        for copy in copies:
            if copy == archive:
                continue
            copy.parent.mkdir(parents=True, exist_ok=True)
            if archive.exists():
                shutil.copyfile(archive, copy)
            else:
                copy.write_bytes(b"")


def combine(snaps: Sequence[Snapshot]) -> Snapshot:
    """Several runs' snapshots as one: the leading run's (the first downloading, then the first
    converting, then the first), with the speeds added up and each run's own in `lanes`."""
    if not snaps:
        return Snapshot()
    lead = next((snap for snap in snaps if snap.phase == PHASE_DOWNLOAD and snap.item_id), None) \
        or next((snap for snap in snaps if snap.phase == PHASE_POST and snap.item_id), None) or snaps[0]
    title = next((snap.playlist_title for snap in snaps if snap.playlist_title), "")
    return replace(lead, speed=sum(snap.speed for snap in snaps), playlist_title=title,
                   items_done=sum(snap.items_done for snap in snaps), archived=sum(snap.archived for snap in snaps),
                   lanes=[snap for snap in snaps if snap.item_id])


def merge(results: Sequence[JobResult], kind: str) -> JobResult:
    """The runs' results as the list's: every file and skip, and the state that matters most."""
    if not results:
        return JobResult("failed", kind=kind)
    state = next(state for state in _STATE_RANK if any(result.state == state for result in results))
    return JobResult(
        state=state,
        attempts=max(result.attempts for result in results),
        files=[path for result in results for path in result.files],
        skipped=[failure for result in results for failure in result.skipped],
        failure=next((result.failure for result in results if result.state == state and result.failure), None),
        rename_errors=[error for result in results for error in result.rename_errors],
        archived=sum(result.archived for result in results),
        archived_ids=[video_id for result in results for video_id in result.archived_ids],
        kind=kind,
    )


def active_items(snap: Snapshot) -> dict[str, Snapshot]:
    """The videos a download is on now, each with its run's snapshot (one for a single run)."""
    return {lane.item_id: lane for lane in (snap.lanes or [snap]) if lane.item_id}
