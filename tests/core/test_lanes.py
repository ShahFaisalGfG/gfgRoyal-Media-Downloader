"""Videos at once: one list downloading several videos side by side (core/lanes.py), against the fake yt-dlp."""

import json
import threading
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from gfgmd.core import naming
from gfgmd.core.archive import ArchiveLock, archive_lines, archive_path, gather_archives, read_archive_ids
from gfgmd.core.command import RunPaths
from gfgmd.core.errors import classify
from gfgmd.core.jobs import JobResult, JobSpec
from gfgmd.core.lanes import LanesExecutor, active_items, combine, lane_items, lane_specs, merge
from gfgmd.core.options import DownloadOptions
from gfgmd.core.progress import PHASE_DOWNLOAD, PHASE_POST, PHASE_WAIT, Snapshot
from gfgmd.core.runner import run_to_completion
from gfgmd.core.sources import Source
from gfgmd.core.tools import ToolSet

TOOLS = ToolSet("FAKE-YT-DLP", "ffmpeg", "ffprobe", "deno")


def make_spec(tmp_path: Path, items: str = "", kind: str = "playlist", urls: tuple[str, ...] = ()) -> JobSpec:
    source = Source(kind, "PLfake" if kind == "playlist" else "aaaaaaaaaaa")
    options = DownloadOptions(items=items, videos_at_once=3)
    root = tmp_path / "Downloads"
    paths = RunPaths(root, archive_path(root, source, options.profile), root / ".gfgmd" / "jobs" / "x", tmp_path / "cache")
    return JobSpec("https://fake.test/lanes", source, options, paths, retry_delay=1, urls=urls)


def fake_runner(prefix: list[str]):
    def run(command, on_line, stop):
        return run_to_completion(prefix + command[1:], on_line, stop)
    return run


@pytest.fixture(autouse=True)
def fixed_quality():
    with patch.object(naming, "video_quality", return_value=720):
        yield


@pytest.mark.parametrize("items, lanes, expected", [
    ("", 4, ["1::4", "2::4", "3::4", "4::4"]),
    ("1:10,15,20,22:23", 3, ["1:10:3,15,22:23:3", "2:10:3,20,23:23:3", "3:10:3"]),
    ("1-4", 2, ["1:4:2", "2:4:2"]),
    ("5,9", 3, ["5", "9", ""]),  # a run with nothing to do
])
def test_a_choice_of_videos_is_shared_out_in_turn(items, lanes, expected) -> None:
    assert [lane_items(items, lane, lanes) for lane in range(lanes)] == expected


@pytest.mark.parametrize("items", ["9:", ":5", "1:9:2", "-3", "1,x"])
def test_a_choice_that_cant_be_shared_out_runs_as_one(items, tmp_path) -> None:
    assert lane_items(items, 0, 2) is None
    spec = replace(make_spec(tmp_path), options=replace(make_spec(tmp_path).options, items=items))
    assert lane_specs(spec, 2) == [spec]


def test_each_run_has_its_own_scratch_folder_and_copy_of_the_archive(tmp_path) -> None:
    spec = make_spec(tmp_path, items="5,9")
    specs = lane_specs(spec, 3)
    assert [lane.options.items for lane in specs] == ["5", "9"]  # the third run had nothing to do
    assert [lane.paths.job_dir.name for lane in specs] == ["lane-1", "lane-2"]
    assert [lane.paths.archive for lane in specs] == [lane.paths.job_dir / spec.paths.archive.name for lane in specs]
    assert {lane.paths.root for lane in specs} == {spec.paths.root}  # the same download folder
    batch = lane_specs(make_spec(tmp_path, urls=("u1", "u2", "u3", "u4", "u5")), 2)
    assert [lane.urls for lane in batch] == [("u1", "u3", "u5"), ("u2", "u4")]
    single = make_spec(tmp_path, kind="video")
    assert lane_specs(single, 3) == [single] and lane_specs(spec, 1) == [spec]


def test_a_list_downloads_several_videos_at_once(fake_ytdlp, tmp_path) -> None:
    """Three runs share the list's eight videos and overlap; every video is saved once, each run's
    updates reach the caller, and the archive lists all eight."""
    spec = make_spec(tmp_path)
    saved: list[str] = []
    lock = threading.Lock()

    def keep(info, path) -> None:
        with lock:
            saved.append(Path(path).name)

    executor = LanesExecutor(spec, lambda: TOOLS, 3, on_file=keep, runner=fake_runner(fake_ytdlp))
    assert executor.lanes == 3
    result = executor.run()
    assert result.state == "done" and len(result.files) == 8 and len(saved) == 8
    runs = [json.loads(log.read_text(encoding="utf-8")) for log in Path(fake_ytdlp[-1]).glob("lane-run-*.json")]
    assert sorted(place for run in runs for place in run["places"]) == list(range(1, 9))
    assert sorted(len(run["places"]) for run in runs) == [2, 3, 3]
    assert max(run["start"] for run in runs) < min(run["end"] for run in runs)  # side by side
    listed = [entry["id"] for kind, value in executor.take_updates() if kind == "listed" for entry in value]
    assert sorted(listed) == [f"lanevideo{number:02d}" for number in range(1, 9)]
    # The runs wrote their own copies of the archive; the list's own has every video once.
    assert sorted(archive_lines(spec.paths.archive)) == [f"youtube lanevideo{number:02d}" for number in range(1, 9)]
    assert len(archive_lines(spec.paths.job_dir / "lane-1" / spec.paths.archive.name)) == 3
    lock = ArchiveLock(spec.paths.archive, timeout=0.1)
    assert lock.acquire()  # given back when the runs ended
    lock.release()


def test_what_an_unfinished_run_saved_reaches_the_archive_and_isnt_downloaded_again(fake_ytdlp, tmp_path) -> None:
    """A run cut short (the app closed) left its copy of the archive; the next run takes it back first,
    so those videos count as downloaded before."""
    spec = make_spec(tmp_path)
    leftover = spec.paths.job_dir / "lane-2" / spec.paths.archive.name
    leftover.parent.mkdir(parents=True)
    leftover.write_text("youtube lanevideo02\nyoutube lanevideo06\n", encoding="utf-8")
    result = LanesExecutor(spec, lambda: TOOLS, 3, runner=fake_runner(fake_ytdlp)).run()
    assert result.state == "done" and len(result.files) == 6
    assert len(archive_lines(spec.paths.archive)) == 8


def test_a_run_cut_short_mid_line_leaves_no_half_line(tmp_path) -> None:
    archive, copy = tmp_path / "a.txt", tmp_path / "b.txt"
    archive.write_text("youtube a\n", encoding="utf-8")
    copy.write_bytes(b"youtube a\nyoutube b\nyoutube c")  # the last line was being written
    assert gather_archives(archive, [copy]) == 1 and archive_lines(archive) == ["youtube a", "youtube b"]
    assert read_archive_ids(archive) == {"a", "b"} and gather_archives(archive, [copy]) == 0


def test_a_list_another_download_holds_waits_and_a_stop_ends_the_wait(tmp_path) -> None:
    spec = make_spec(tmp_path)
    spec.paths.prepare()
    holder = ArchiveLock(spec.paths.archive, timeout=1.0)
    assert holder.acquire()
    executor = LanesExecutor(spec, lambda: TOOLS, 2)
    done: list[JobResult] = []
    worker = threading.Thread(target=lambda: done.append(executor.run()))
    worker.start()
    try:
        assert _eventually(lambda: executor.snapshot().phase == PHASE_WAIT)
        executor.stop()
        worker.join(10)
        assert done and done[0].state == "stopped"
    finally:
        holder.release()


def _eventually(condition, timeout: float = 10.0) -> bool:
    event = threading.Event()
    for _ in range(int(timeout / 0.05)):
        if condition():
            return True
        event.wait(0.05)
    return False


def test_the_runs_progress_reads_as_one() -> None:
    waiting = Snapshot(stage="Waiting", phase=PHASE_WAIT)
    converting = Snapshot(stage="Converting", phase=PHASE_POST, item_id="b", speed=0.0, playlist_title="List")
    downloading = Snapshot(stage="Downloading", phase=PHASE_DOWNLOAD, item_id="c", speed=2.0, items_done=1)
    other = Snapshot(stage="Downloading", phase=PHASE_DOWNLOAD, item_id="d", speed=3.0, items_done=2)
    snap = combine([waiting, converting, downloading, other])
    assert (snap.item_id, snap.speed, snap.playlist_title, snap.items_done) == ("c", 5.0, "List", 3)
    assert [lane.item_id for lane in snap.lanes] == ["b", "c", "d"]
    assert list(active_items(snap)) == ["b", "c", "d"]
    assert list(active_items(Snapshot(item_id="x"))) == ["x"] and active_items(Snapshot()) == {}
    assert combine([]).stage == "Starting"


def test_the_runs_results_read_as_one() -> None:
    private = classify("ERROR: [youtube] a: Private video", "a")
    done = JobResult("done", attempts=1, files=[Path("1.mp4")], archived=2, archived_ids=["x", "y"])
    skipped = JobResult("done", attempts=3, files=[Path("2.mp4")], skipped=[private])
    signed_out = JobResult("needs_auth", failure=classify("Sign in to confirm your age", "z", signed_in=False))
    merged = merge([done, skipped], "video")
    assert (merged.state, merged.attempts, [path.name for path in merged.files]) == ("done", 3, ["1.mp4", "2.mp4"])
    assert (merged.archived, merged.archived_ids, len(merged.skipped)) == (2, ["x", "y"], 1)
    worst = merge([done, signed_out], "video")
    assert worst.state == "needs_auth" and worst.failure is signed_out.failure
    assert merge([], "audio").state == "failed"
