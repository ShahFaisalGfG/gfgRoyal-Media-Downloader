"""The queue controller end to end with the fake yt-dlp: adding, running, finishing, and stopping."""

import json
import sqlite3
import threading
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from gfgmd import system
from gfgmd.controllers import queue_ctrl
from gfgmd.controllers.queue_ctrl import QueueController, base_options, moving_note
from gfgmd.controllers.queue_rows import (collection_values, entry_row, job_key, job_row, running_values, vault_key, vault_row,
                                          videos_at_once_values)
from gfgmd.core import extract, naming
from gfgmd.core.naming import group_of
from gfgmd.core.command import VAULT_ARCHIVE, RunPaths
from gfgmd.core.extract import VideoProbe
from gfgmd.core.jobs import JobExecutor, JobSpec
from gfgmd.core.options import DownloadOptions
from gfgmd.core.progress import PHASE_DOWNLOAD, Snapshot
from gfgmd.core.runner import run_to_completion
from gfgmd.core.sources import Source
from gfgmd.core.store import TRASH
from gfgmd.core.tools import ToolSet
from gfgmd.services import recycle as recycle_module
from gfgmd.services.context import AppContext
from gfgmd.services.notifier import Notifier
from gfgmd.services.thumbnails import cache_file
from gfgmd.services.tool_manager import ToolManager
from gfgmd.utils.settings import get_default_settings, load_settings, save_settings

TOOLS = ToolSet("FAKE-YT-DLP", "ffmpeg", "ffprobe", "deno", gallery_dl="FAKE-GALLERY-DL")


@pytest.fixture
def context(tmp_path: Path, monkeypatch) -> AppContext:
    context = AppContext(tmp_path / "local")
    monkeypatch.setattr(context, "tools", lambda: TOOLS)
    settings = get_default_settings()
    settings["downloads"]["folder"] = str(tmp_path / "Downloads")
    settings["downloads"]["audio_folder"] = str(tmp_path / "Music")
    settings["downloads"]["photo_folder"] = str(tmp_path / "Pictures")
    settings["notifications"]["enabled"] = False
    save_settings(settings)
    yield context
    context.close()


@pytest.fixture(autouse=True)
def fixed_quality():
    with patch.object(naming, "video_quality", return_value=720):
        yield


def fake_ffmpeg(command, on_line, stop):
    """Extract audio's ffmpeg run: progress, then the audio file."""
    on_line("out", "out_time_us=1000000")
    Path(command[-1]).write_bytes(b"audio")
    return 0, False


@pytest.fixture
def queue(qapp, context, fake_ytdlp, fake_gallerydl):
    def runner(command, on_line, stop, feed=b""):
        if command[0] == TOOLS.ffmpeg:
            return fake_ffmpeg(command, on_line, stop)
        if command[0] == TOOLS.gallery_dl:
            return run_to_completion(fake_gallerydl + command[1:], on_line, stop)
        return run_to_completion(fake_ytdlp + command[1:], on_line, stop, feed=feed)
    notifier = Notifier(lambda: None, lambda path: None)
    controller = QueueController(context, ToolManager(context), notifier, runner=runner)
    yield controller
    controller.shutdown()


def wait_for(qapp, condition, timeout=30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


def states(context: AppContext) -> list[str]:
    return [job["state"] for job in context.store.jobs()]


def test_download_finishes_and_reaches_the_library(qapp, queue, context):
    saved = []
    queue.fileSaved.connect(lambda history_id, path: saved.append(path))
    assert queue.addLinks("https://fake.test/ok", "video") == 1
    assert wait_for(qapp, lambda: states(context) == ["done"])
    assert wait_for(qapp, lambda: len(saved) == 1)
    assert saved[0].endswith("Clip (720p).mp4") and Path(saved[0]).exists()
    record = context.store.history()[0]
    assert record["filepath"] == saved[0] and record["kind"] == "video"
    row = queue.model.get(0)
    assert row["jobState"] == "done" and row["title"] == "Clip" and row["format"] == "MP4"
    assert queue.busy is False


def test_a_list_named_by_link_only_shows_its_waiting_videos_details(qapp, queue, context):
    """Queued straight from the link box, a list yt-dlp names by link only shows each waiting video's
    ID, then its own title, length, and thumbnail, read while the download starts; the list takes its
    first video's picture. A video that can't be read keeps its ID."""
    queue.addLinks("https://fake.test/untitled", "video")
    job_id = context.store.jobs()[0]["id"]

    def items() -> dict:
        return {item["item_id"]: item for item in context.store.job_items(job_id)}

    assert wait_for(qapp, lambda: items().get("x96wx3i", {}).get("thumbnail") == "https://img.fake.test/x96wx3i/x240")
    assert context.store.job(job_id)["state"] == "running"  # before the download got to it
    waiting = items()
    assert (waiting["x96wx3i"]["title"], waiting["alias7"]["title"]) == ("Episode x96wx3i", "Episode alias7")
    assert waiting["x96wx3i"]["duration"] > 0 and waiting["gone4"]["title"] == ""
    assert context.store.job(job_id)["thumbnail"] == "https://img.fake.test/x96zaza/x240"
    gone = entry_row(context.store.job(job_id), waiting["gone4"], 3, "video", "", None)
    assert gone["title"] == "gone4"
    assert wait_for(qapp, lambda: states(context) == ["done"])


def test_a_list_downloads_several_videos_at_once_and_says_which(qapp, queue, context):
    """Videos at once: two runs share the list; its row names both videos, each video's row shows its
    own progress, and Downloads at once still counts the list as one download."""
    assert queue.addLinksWith("https://fake.test/lanes", {"kind": "video", "videos_at_once": 2}) == 1
    job_id = context.store.jobs()[0]["id"]
    queue.setExpanded(job_id, True)
    seen: list[str] = []

    def watch() -> bool:
        row = queue.model.get(queue.model.row_of(job_key(job_id)))
        seen.append(row.get("itemText", ""))
        return context.store.job(job_id)["state"] == "done"

    assert wait_for(qapp, watch)
    assert any(text.startswith("Videos ") and " of 8" in text for text in seen)
    assert queue.runningCount == 0 and len(context.store.history()) == 8
    row = queue.model.get(queue.model.row_of(job_key(job_id)))
    assert (row["videosAtOnce"], row["canVideosAtOnce"]) == (2, False)  # done: nothing left to share out


def test_a_list_row_names_every_video_in_progress_and_adds_up_their_progress():
    downloading = Snapshot(stage="Downloading", phase=PHASE_DOWNLOAD, item_id="a", item_fraction=0.5, speed=2048.0)
    other = Snapshot(stage="Downloading", phase=PHASE_DOWNLOAD, item_id="b", item_fraction=0.25, speed=1024.0)
    one = collection_values(downloading, {"done": 2}, 10, "video", [4])
    assert one["itemText"] == "Video 4 of 10" and one["progress"] == pytest.approx(0.25)
    both = collection_values(replace(downloading, lanes=[downloading, other], speed=3072.0), {"done": 2}, 10, "audio",
                             [6, 5])
    assert both["itemText"] == "Songs 5, 6 of 10" and both["progress"] == pytest.approx(0.275)
    assert "3.0 KB/s" in both["detail"]


@pytest.mark.parametrize("job, total, changeable", [
    ({"source_kind": "playlist", "input_path": "", "site": "youtube", "state": "queued"}, 0, True),
    ({"source_kind": "generic", "input_path": "", "site": "dailymotion", "state": "running"}, 97, True),
    ({"source_kind": "generic", "input_path": "", "site": "vimeo", "state": "running"}, 0, False),  # one video
    ({"source_kind": "playlist", "input_path": "", "site": "spotify", "state": "queued"}, 20, False),
    ({"source_kind": "playlist", "input_path": "", "site": "youtube", "state": "done"}, 20, False),
    ({"source_kind": "video", "input_path": "C:/v.mp4", "site": "youtube", "state": "queued"}, 0, False),
])
def test_videos_at_once_is_offered_for_lists_still_to_finish(job, total, changeable):
    values = videos_at_once_values(job, {"videos_at_once": 3}, total)
    assert values == {"videosAtOnce": 3, "canVideosAtOnce": changeable}
    assert videos_at_once_values(job, {}, total)["videosAtOnce"] == 1


def test_changing_videos_at_once_starts_the_list_again_from_where_it_was(qapp, queue, context):
    queue.addLinks("https://fake.test/lanes", "video")
    job_id = context.store.jobs()[0]["id"]
    assert wait_for(qapp, lambda: len(context.store.history()) >= 1)
    assert queue.model.get(queue.model.row_of(job_key(job_id)))["canVideosAtOnce"]
    queue.setVideosAtOnce(job_id, 3)
    queue.setVideosAtOnce(job_id, 9)  # out of range: ignored
    assert json.loads(context.store.job(job_id)["options_json"])["videos_at_once"] == 3
    assert wait_for(qapp, lambda: context.store.job(job_id)["state"] == "done")
    ids = [record["video_id"] for record in context.store.history()]
    assert sorted(ids) == [f"lanevideo{number:02d}" for number in range(1, 9)]  # none twice


def test_a_saved_files_subtitles_lyrics_and_quality_are_noted(tmp_path):
    from gfgmd.controllers.queue_ctrl import saved_extras, short_side
    video = tmp_path / "Clip.mp4"
    video.write_bytes(b"v")
    assert saved_extras(video, "video", {}) == (False, False)
    assert saved_extras(video, "video", {"requested_subtitles": {"en": {"ext": "vtt"}}}) == (True, False)
    (tmp_path / "Clip.en.srt").write_text("1", encoding="utf-8")
    assert saved_extras(video, "video", {}) == (True, False)
    song = tmp_path / "Song.mp3"
    song.write_bytes(b"a")
    assert saved_extras(song, "audio", {"requested_subtitles": {"en": {}}}) == (False, False)
    assert saved_extras(song, "audio", {"_lyrics": True}) == (False, True)
    (tmp_path / "Song.lrc").write_text("[00:01.00]la", encoding="utf-8")
    assert saved_extras(song, "audio", {}) == (False, True)
    assert (short_side(1920, 1080), short_side(720, None), short_side(None, None), short_side(True, 5)) == (1080, 720, 0, 5)


def test_a_saved_entry_shows_its_files_facts_and_its_length():
    job = {"id": 1, "state": "running", "options_json": "{}", "url": "u", "site": "youtube"}
    item = {"item_id": "a", "title": "A", "url": "", "thumbnail": "", "state": "done", "message": "", "duration": 60.0}
    record = {"filepath": "C:/V/A (720p).mp4", "kind": "video", "height": 720, "duration": 1887.0, "size": 3_000_000,
              "subtitles": 1, "lyrics": 0, "finished": 5.0}
    row = entry_row(job, item, 1, "video", record, None)
    assert (row["statusText"], row["duration"], row["lastFile"]) == ("Saved", "31:27", "C:/V/A (720p).mp4")
    assert [fact["text"] for fact in row["facts"]] == ["MP4 720p", "31:27", "2.9 MB", ""]
    waiting = entry_row(job, {**item, "state": "pending"}, 2, "video", None, None)
    assert (waiting["facts"], waiting["duration"]) == ([], "1:00")  # the list's own length, before it is saved


def test_bad_links_are_reported_not_queued(qapp, queue, context):
    notices = []
    queue.notice.connect(notices.append)
    assert queue.addLinks("not a link\nftp://x/y", "video") == 0
    assert context.store.jobs() == []
    assert notices and notices[0].startswith("4 links couldn't be added.")  # split at spaces and line breaks


def test_text_without_a_link_says_so_and_bare_links_get_https(qapp, queue, context):
    """Words copied by mistake read as "isn't a link"; "fake.test/ok" is taken as the link box takes it."""
    notices = []
    queue.notice.connect(notices.append)
    queue.pauseAll()
    assert queue.addLinks("just some words", "video") == 0
    assert notices[-1] == "The copied text isn't a link. Copy the link from your browser's address bar."
    assert queue.addLinks("fake.test/ok", "video") == 1
    assert context.store.jobs()[0]["url"] == "https://fake.test/ok"


def test_sign_in_needed_then_retry_after_sign_in(qapp, queue, context):
    sites = []
    queue.signInNeeded.connect(sites.append)
    queue.addLinks("https://fake.test/auth", "video")
    assert wait_for(qapp, lambda: states(context) == ["needs_auth"])
    job = context.store.jobs()[0]
    assert job["action"] == "signin" and sites == [job["site"]]
    queue.retrySignIn(job["site"])
    assert wait_for(qapp, lambda: states(context) == ["needs_auth"] and context.store.jobs()[0]["attempts"] == 1)


def test_yt_dlp_errors_reach_the_log(qapp, queue, context):
    """yt-dlp's own words for a failure go to the log (written when logging is on); the row says it plainly."""
    lines: list[tuple[str, str]] = []

    def logged(message: str, level: str = "general") -> None:
        lines.append((message, level))
    with patch("gfgmd.controllers.queue_ctrl.write_log", logged):
        queue.addLinks("https://fake.test/private", "video")
        assert wait_for(qapp, lambda: states(context) == ["failed"])
    prefix = f"Download {context.store.jobs()[0]['id']}: "
    assert any(level == "critical" and message.startswith(prefix) and "Private video" in message
               for message, level in lines)


def test_a_finished_download_deletes_its_saved_videos_leftovers(qapp, queue, context):
    """A part an earlier attempt left of a video since saved (another stream) goes when the download
    finishes; a skipped video's part stays for Try again until the download leaves the list, and the
    emptied folder goes with it."""
    queue.pauseAll()
    queue.addLinks("https://fake.test/playlist", "video")
    job = context.store.jobs()[0]
    context.store.add_items(job["id"], [{"id": video_id, "title": title, "index": number} for number, (video_id, title)
                                        in enumerate((("aaaaaaaaaaa", "First"), ("bbbbbbbbbbb", "Second"),
                                                      ("ccccccccccc", "Third")), start=1)])
    folder = Path(job["output_root"]) / ".incomplete" / "Fake List"
    folder.mkdir(parents=True)
    saved_part = folder / "First [aaaaaaaaaaa] (requested-best).mp4.part"
    skipped_part = folder / "Second [bbbbbbbbbbb] (requested-best).mp4.part"
    for part in (saved_part, saved_part.with_suffix(".ytdl"), skipped_part):
        part.write_bytes(b"part")
    queue._keep_partials(job["id"], {str(saved_part), str(skipped_part)})
    queue.resumeAll()
    assert wait_for(qapp, lambda: states(context) == ["done"])
    assert sorted(path.name for path in folder.iterdir()) == [skipped_part.name]
    queue.clearFinished()
    assert not folder.exists() and folder.parent.is_dir()


def test_full_disk_pauses_the_queue(qapp, queue, context):
    queue.addLinks("https://fake.test/disk", "video")
    assert wait_for(qapp, lambda: states(context) == ["paused"])
    assert queue.paused is True
    queue.addLinks("https://fake.test/ok", "video")
    qapp.processEvents()
    assert states(context) == ["paused", "queued"]  # nothing starts while paused
    queue.resumeAll()
    assert wait_for(qapp, lambda: "done" in states(context))


def test_pause_resume_and_cancel_a_running_download(qapp, queue, context):
    """Cancel and delete unfinished files takes the download off the list once it stops."""
    queue.addLinks("https://fake.test/slow", "video")
    assert wait_for(qapp, lambda: queue.runningCount == 1)
    job_id = context.store.jobs()[0]["id"]
    queue.pause(job_id)
    assert wait_for(qapp, lambda: states(context) == ["paused"] and queue.runningCount == 0)
    queue.resume(job_id)
    assert wait_for(qapp, lambda: queue.runningCount == 1)
    queue.remove(job_id, False)
    assert wait_for(qapp, lambda: context.store.jobs() == [] and queue.runningCount == 0)


def test_a_stronger_stop_reason_is_kept(qapp):
    """Pause all after Remove, or a restart after Pause, doesn't change what the download becomes."""
    from gfgmd.controllers.queue_ctrl import _Running
    running = _Running(1, "archive", "youtube", False)
    running.stop("remove")
    running.stop("pause_all")
    running.stop("shutdown")
    assert running.stop_reason == "remove"
    paused = _Running(2, "archive", "youtube", False)
    paused.stop("pause")
    paused.stop("restart")
    assert paused.stop_reason == "pause"
    paused.stop("remove")
    assert paused.stop_reason == "remove"


def test_quitting_keeps_a_paused_download_paused(qapp, context, fake_ytdlp):
    """A download paused just before the app quits is still paused at the next start, not queued."""
    controller = QueueController(context, ToolManager(context), Notifier(lambda: None, lambda path: None),
                                 runner=lambda c, o, s: run_to_completion(fake_ytdlp + c[1:], o, s))
    controller.addLinks("https://fake.test/slow", "video")
    assert wait_for(qapp, lambda: controller.runningCount == 1)
    job_id = context.store.jobs()[0]["id"]
    controller.pause(job_id)
    controller.shutdown()
    assert context.store.job(job_id)["state"] == "paused"


def test_concurrency_limit_and_shared_archive(qapp, queue, context):
    settings = get_default_settings()
    settings["downloads"]["folder"] = str(Path(context.store.path).parent / "Downloads")
    settings["downloads"]["concurrent"] = 1
    save_settings(settings)
    queue.addLinks("https://fake.test/slow\nhttps://fake.test/ok", "video")
    assert wait_for(qapp, lambda: queue.runningCount == 1)
    assert sorted(states(context)) == ["queued", "running"]
    queue.pauseAll()
    assert wait_for(qapp, lambda: queue.runningCount == 0)


def test_when_done_countdown(qapp, queue, context):
    countdowns = []
    queue.whenDoneCountdown.connect(countdowns.append)
    queue.setWhenDone("sleep")
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: countdowns == ["sleep"])
    queue.cancelWhenDone()
    assert queue.whenDone == "nothing"


def test_when_done_waits_while_a_download_is_paused(qapp, queue, context):
    """Pausing the last download (or Pause all) is not the queue finishing: no countdown."""
    countdowns = []
    queue.whenDoneCountdown.connect(countdowns.append)
    queue.setWhenDone("sleep")
    queue.addLinks("https://fake.test/slow", "video")
    assert wait_for(qapp, lambda: queue.runningCount == 1)
    job_id = context.store.jobs()[0]["id"]
    queue.pause(job_id)
    assert wait_for(qapp, lambda: states(context) == ["paused"] and queue.runningCount == 0)
    wait_for(qapp, lambda: bool(countdowns), timeout=1.5)
    assert countdowns == []
    queue.cancelWhenDone()


def test_downloads_that_needed_the_tools_try_again_once_updated(qapp, queue, context):
    notices = []
    queue.notice.connect(notices.append)
    queue.pauseAll()
    job_id = context.store.add_job("https://fake.test/ok", "generic", "https://fake.test/ok", "fake.test",
                                   {"kind": "video"}, str(Path(context.store.path).parent / "D"), state="failed")
    context.store.update_job(job_id, action="update_tools", error_key="extractor_broken")
    queue.retry_after_tools()
    assert context.store.job(job_id)["state"] == "queued" and context.store.job(job_id)["action"] == ""
    assert notices and "trying again" in notices[-1]


def test_downloads_wait_while_the_tools_are_fetched(qapp, queue, context):
    """A link given on the first start waits for the tools instead of failing for want of them."""
    queue.wait_for_tools(True)
    queue.addLinks("https://fake.test/ok", "video")
    assert states(context) == ["queued"]
    assert queue.model.get(0)["statusText"] == "Waiting for the download tools"
    queue.wait_for_tools(False)
    assert wait_for(qapp, lambda: states(context) == ["done"])


def test_quit_when_done_is_handed_to_the_app(qapp, queue):
    """Quit after the countdown asks the app to quit (past the window's close-to-tray), never the PC."""
    asked = []
    queue.quitRequested.connect(lambda: asked.append(True))
    queue.setWhenDone("quit")
    with patch("gfgmd.controllers.queue_ctrl.power.perform") as power:
        queue.performWhenDone()
    assert asked == [True] and not power.called and queue.whenDone == "nothing"


def test_interrupted_jobs_resume_on_start(qapp, context, fake_ytdlp):
    """They start at once, not at the queue's first tick 15 seconds later."""
    job_id = context.store.add_job("https://fake.test/ok", "generic", "https://fake.test/ok", "fake.test",
                                   {"kind": "video"}, str(Path(context.store.path).parent / "D"), state="running")
    notifier = Notifier(lambda: None, lambda path: None)
    controller = QueueController(context, ToolManager(context), notifier,
                                 runner=lambda c, o, s: run_to_completion(fake_ytdlp + c[1:], o, s))
    try:
        assert wait_for(qapp, lambda: context.store.job(job_id)["state"] == "done", timeout=8.0)
    finally:
        controller.shutdown()


def test_sign_in_copies_left_by_a_crash_are_removed_at_start(qapp, context):
    """Whatever a run left in the run folder (cookie copies above all) goes when the queue starts."""
    left = context.run_root / "7-1700000000"
    left.mkdir(parents=True)
    (left / "cookies.txt").write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    controller = QueueController(context, ToolManager(context), Notifier(lambda: None, lambda path: None))
    try:
        assert context.run_root.is_dir() and list(context.run_root.iterdir()) == []
    finally:
        controller.shutdown()


def test_move_and_remove(qapp, queue, context):
    queue.pauseAll()
    queue.addLinks("https://fake.test/ok\nhttps://fake.test/flaky", "audio")
    first, second = (job["id"] for job in context.store.jobs())
    assert json.loads(context.store.job(first)["options_json"])["kind"] == "audio"
    queue.move(second, -1)
    assert [job["id"] for job in context.store.jobs()] == [second, first]
    queue.remove(second, False)
    assert [job["id"] for job in context.store.jobs()] == [first]
    assert queue.model.count == 1


def _partials(context: AppContext) -> list[Path]:
    incomplete = Path(load_settings()["downloads"]["folder"]) / ".incomplete"
    return [entry for entry in incomplete.rglob("*.part")] if incomplete.is_dir() else []


def test_remove_with_files_sends_them_to_the_recycle_bin(qapp, queue, context):
    removed = []
    queue.filesRemoved.connect(lambda: removed.append(True))
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and context.store.history())
    job_id = context.store.jobs()[0]["id"]
    saved = context.store.history()[0]["filepath"]
    (context.job_dir(job_id) / "journal-marker").write_text("x", encoding="utf-8")
    with patch.object(recycle_module, "to_recycle_bin", return_value=False):
        queue.remove(job_id, True)
    assert states(context) == ["done"] and context.store.history()  # Windows refused: nothing changes
    with patch.object(recycle_module, "to_recycle_bin", return_value=True) as recycle:
        queue.remove(job_id, True)
    recycle.assert_called_once_with([saved])
    assert context.store.jobs() == [] and context.store.history() == [] and removed == [True]
    assert not context.job_dir(job_id).exists()  # a later job given the same id starts clean


def _moved_out(paths: list[str]) -> bool:
    """Windows moving files to the Recycle Bin, as far as their folder sees it."""
    for path in paths:
        Path(path).unlink()
    return True


def test_removing_a_playlist_with_its_files_removes_its_emptied_folder(qapp, queue, context):
    """The playlist's folder goes with its last file and the download folder stays; yt-dlp's emptied
    folder in .incomplete went when the download finished."""
    queue.addLinks("https://fake.test/listed", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and len(context.store.history()) == 3)
    root = Path(load_settings()["downloads"]["folder"])
    folder = root / "Fake List"
    assert folder.is_dir() and not (root / ".incomplete" / "Fake List").exists()
    assert {record["output_root"] for record in context.store.history()} == {str(root)}
    with patch.object(recycle_module, "to_recycle_bin", side_effect=_moved_out):
        queue.remove(context.store.jobs()[0]["id"], True)
    assert context.store.history() == [] and not folder.exists() and root.is_dir()


def test_emptied_scratch_folders_stay_while_another_download_there_runs(qapp, queue, context):
    """Another download into the same folder may have just made its folder in .incomplete."""
    from gfgmd.controllers.queue_ctrl import _Running
    root = load_settings()["downloads"]["folder"]
    left = Path(root) / ".incomplete" / "Fake List"
    left.mkdir(parents=True)
    queue._running[99] = _Running(99, "archive", "youtube", False, root)
    queue._tidy_scratch(root)
    assert left.is_dir()
    del queue._running[99]
    queue._tidy_scratch(root)
    assert not left.exists() and left.parent.is_dir()


def test_the_pc_stays_awake_while_downloading_unless_turned_off(qapp, queue, context):
    """On while a download runs, off once nothing does, and off straight away when the setting is."""
    calls: list[bool] = []
    settings = load_settings()
    with patch("gfgmd.controllers.queue_ctrl.power.keep_awake", side_effect=calls.append):
        queue.addLinks("https://fake.test/slow", "video")
        assert wait_for(qapp, lambda: calls == [True])
        settings["downloads"]["keep_awake"] = False
        save_settings(settings)
        assert wait_for(qapp, lambda: calls == [True, False])
        settings["downloads"]["keep_awake"] = True
        save_settings(settings)
        assert wait_for(qapp, lambda: calls == [True, False, True])
        queue.remove(context.store.jobs()[0]["id"], False)
        assert wait_for(qapp, lambda: queue.runningCount == 0 and calls == [True, False, True, False])


def test_removing_a_running_download_with_files_deletes_its_unfinished_files(qapp, queue, context):
    queue.addLinks("https://fake.test/slow", "video")
    # The file is written a moment before yt-dlp's first progress line names it.
    assert wait_for(qapp, lambda: _partials(context) and any(
        running.executor and running.executor.partial_files() for running in queue._running.values()))
    queue.remove(context.store.jobs()[0]["id"], True)
    assert wait_for(qapp, lambda: context.store.jobs() == [] and queue.runningCount == 0)
    assert _partials(context) == []


def test_extract_audio_of_a_finished_download(qapp, queue, context):
    notices = []
    queue.notice.connect(notices.append)
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and context.store.history())
    video_job = context.store.jobs()[0]["id"]
    probe = VideoProbe(duration=2.0, audio_stream=1, audio_codec="aac")
    with patch.object(extract, "probe_video", return_value=probe):
        queue.pauseAll()
        choices = {"audio_format": "flac", "embed_thumbnail": False, "lyrics": False, "kind": "video", "max_height": 0}
        queue.extractJobAudio(video_job, choices)
        queue.extractJobAudio(video_job, choices)  # a second press while it waits adds nothing
        assert len(context.store.jobs()) == 2 and notices[-1] == "Its audio is already being extracted."
        job = context.store.jobs()[1]
        options = json.loads(job["options_json"])
        assert (options["kind"], options["audio_format"], options["lyrics"]) == ("audio", "flac", False)
        assert job["input_path"] == context.store.history()[0]["filepath"] and job["title"] == "Clip"
        queue.resumeAll()
        assert wait_for(qapp, lambda: states(context) == ["done", "done"] and len(context.store.history()) == 2)
    song = Path(context.store.history()[0]["filepath"])
    assert song.name == "Clip.flac" and song.is_file() and song.is_relative_to(Path(load_settings()["downloads"]["audio_folder"]))
    assert context.store.history()[0]["kind"] == "audio"
    row = queue.model.get(1)
    assert row["kind"] == "audio" and row["lastFile"] == str(song)


def test_the_same_video_again_plays_the_file_already_downloaded(qapp, queue, context):
    notices = []
    queue.notice.connect(notices.append)
    queue.pauseAll()
    assert queue.addLinks("https://fake.test/ok", "video") == 1
    # The same link with the same choices while it waits: nothing more is queued.
    assert queue.addLinks("https://fake.test/ok", "video") == 1
    assert len(context.store.jobs()) == 1 and notices[-1] == "Already in the list with the same choices."
    queue.resumeAll()
    assert wait_for(qapp, lambda: states(context) == ["done"] and context.store.history())
    first = context.store.history()[0]["filepath"]
    assert queue.addJob("https://fake.test/ok", {"kind": "video"}, [], "", "", 0.0)
    assert wait_for(qapp, lambda: states(context) == ["done", "done"])
    again = context.store.jobs()[1]
    assert again["message"] == "Already downloaded" and again["title"] == "Clip"
    assert queue.model.get(1)["lastFile"] == first and len(context.store.history()) == 1
    # Download again ignores the archive and saves a second copy.
    assert queue.model.get(1)["canRedownload"] is True
    assert queue.addJob(again["url"], {"kind": "video", "ignore_archive": True}, [], "Clip", "", 0.0)
    assert wait_for(qapp, lambda: states(context) == ["done"] * 3 and len(context.store.history()) == 2)
    third = context.store.jobs()[2]
    assert third["message"] == "1 video saved"
    # Try again goes back to the archive's rule.
    queue.retry(third["id"])
    assert wait_for(qapp, lambda: context.store.job(third["id"])["message"] == "Already downloaded")


def test_a_deleted_files_download_leaves_the_list_and_comes_back_with_it(qapp, queue, context):
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and context.store.history())
    record = context.store.history()[0]
    before = queue.model.get(0)
    context.store.set_missing([record["id"]], True)
    queue.files_changed()
    assert job_rows(queue) == [] and len(context.store.jobs()) == 1
    context.store.set_missing([record["id"]], False)
    queue.files_changed()
    assert queue.model.get(0) == before and before["lastFile"] == record["filepath"]


def test_a_download_goes_with_its_last_file_in_the_trash(qapp, queue, context):
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and context.store.history())
    record = context.store.history()[0]
    context.store.set_missing([record["id"]], True)
    queue.files_changed()
    context.store.delete_history([record["id"]])
    queue.trash_changed()
    assert context.store.jobs() == [] and job_rows(queue) == []


def test_a_link_whose_file_is_there_asks_first(qapp, queue, context):
    """The same choices ask to open the file or download it again; others only say what is there."""
    asked, said = [], []
    queue.repeatQuestion.connect(asked.append)
    queue.notice.connect(said.append)
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and context.store.history()) and not asked
    assert queue.addLinks("https://fake.test/ok", "video") == 1 and asked == [1]
    assert queue.repeated["same"] and queue.repeated["path"] == context.store.history()[0]["filepath"]
    queue.answerRepeats(False)
    assert states(context) == ["done"] and queue.repeated == {}
    queue.addLinks("https://fake.test/ok", "video")
    queue.answerRepeats(True)
    assert wait_for(qapp, lambda: len(context.store.history()) == 2 and states(context) == ["done", "done"])
    queue.addLinks("https://fake.test/ok", "audio")
    assert asked == [1, 1] and said[-1].startswith("Already downloaded in ") and len(context.store.jobs()) == 3


def test_downloading_again_takes_the_old_file_out_of_the_trash(qapp, queue, context):
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and context.store.history())
    first = context.store.history()[0]
    Path(first["filepath"]).unlink()
    context.store.set_missing([first["id"]], True)
    queue.files_changed()
    assert context.store.history_ids(kind=TRASH) == [first["id"]]
    queue.addLinks("https://fake.test/ok", "video", "video")
    assert wait_for(qapp, lambda: context.store.history() and states(context) == ["done"])
    assert context.store.history_ids(kind=TRASH) == [] and len(job_rows(queue)) == 1


def test_a_download_shows_its_files_own_picture_unless_it_is_kept_from_others():
    """Without one from its site; a private or a vault download's never goes into the cache on disk."""
    record = {"filepath": "C:/Music/a.mp3", "kind": "audio", "finished": 5.0, "duration": 0, "size": 1}

    def shown(origin="user", vault="", thumbnail=""):
        job = {"id": 1, "options_json": json.dumps({"kind": "audio", "vault": vault}), "state": "done", "message": "", "not_before": 0,
               "items_total": 0, "origin": origin, "title": "A", "url": "", "thumbnail": thumbnail, "action": "", "output_root": "",
               "skip_ids_json": "", "site": "x"}
        return job_row(job, "", record["filepath"], {}, False, "audio", record)["thumbnail"]
    assert shown() == "picture:audio:5:C:/Music/a.mp3"
    assert shown(thumbnail="https://fake.test/a.jpg") == "https://fake.test/a.jpg"
    assert shown(origin="private") == shown(vault="v1") == ""


def test_a_video_whose_file_is_gone_downloads_again(qapp, queue, context):
    """Deleted after downloading (in Explorer, or with its library record): asking again downloads it."""
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and context.store.history())
    first = Path(context.store.history()[0]["filepath"])
    first.unlink()
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done", "done"] and first.exists())
    again = context.store.jobs()[1]
    assert again["message"] == "1 video saved" and queue.model.get(1)["lastFile"] == str(first)
    # The file took its old name back, so its library record is the new download's.
    assert [record["job_id"] for record in context.store.history()] == [again["id"]]


def test_the_list_shows_how_far_a_conversion_has_got():
    """Converting shows its own share done and time left, not the finished download's speed."""
    snap = Snapshot(stage="Converting to MP3", downloaded=12_000_000, total=12_000_000, convert_fraction=0.45,
                    eta=10, overall=0.999, item_count=1, phase="post")
    values = running_values(snap)
    assert values["progress"] == 0.45 and values["statusText"] == "Converting to MP3"
    assert values["detail"] == "45%  ·  11.4 MB downloaded  ·  About 10 seconds left"
    # Without ffmpeg's progress (merging, or a conversion not started yet) the bar sweeps.
    merging = Snapshot(stage="Putting the video together", downloaded=5, speed=900.0, phase="post")
    assert running_values(merging)["progress"] == -1.0 and "/s" not in running_values(merging)["detail"]


def test_the_list_says_how_much_of_the_whole_is_in():
    """The total when it is known, marked when it is an estimate; without one, the bytes say what they are."""
    snap = Snapshot(stage="Downloading", downloaded=130 << 20, total=180 << 20, item_fraction=0.73, phase="download")
    assert running_values(snap)["detail"] == "130.0 of 180.0 MB"
    assert running_values(replace(snap, size_approx=True))["detail"] == "130.0 of ~180.0 MB"
    unknown = running_values(replace(snap, total=0, fragment="73/100"))
    assert unknown["detail"] == "130.0 MB downloaded" and unknown["progress"] == 0.73


def test_finished_downloads_leave_the_list_when_the_app_closes(qapp, context, fake_ytdlp):
    """The Library keeps finished files; the list keeps what still needs doing."""
    def make():
        return QueueController(context, ToolManager(context), Notifier(lambda: None, lambda path: None),
                               runner=lambda c, o, s: run_to_completion(fake_ytdlp + c[1:], o, s))
    first = make()
    first.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and context.store.history())
    first.addLinks("https://fake.test/auth", "audio")
    assert wait_for(qapp, lambda: states(context) == ["done", "needs_auth"])
    first.pauseAll()
    first.addLinks("https://fake.test/slow", "video")
    first.shutdown()
    assert states(context) == ["needs_auth", "queued"] and len(context.store.history()) == 1
    # Kept when Preferences says so, and cleared at the next start otherwise (after a crash, say).
    settings = load_settings()
    settings["downloads"]["clear_finished_on_exit"] = False
    save_settings(settings)
    finished = context.store.add_job("https://fake.test/x", "generic", "x", "fake.test", {"kind": "video"},
                                     settings["downloads"]["folder"], state="done")
    second = make()
    second.shutdown()
    assert context.store.job(finished) is not None
    settings["downloads"]["clear_finished_on_exit"] = True
    save_settings(settings)
    third = make()
    try:
        assert context.store.job(finished) is None and third.model.count == 2
    finally:
        third.shutdown()


def test_removing_always_deletes_unfinished_parts_and_asks_only_when_needed(qapp, queue, context):
    """A paused download's parts go with it; saved files stay unless asked; the page asks only to lose work."""
    queue.addLinks("https://fake.test/slow", "video")
    assert wait_for(qapp, lambda: queue.runningCount == 1 and _partials(context))
    slow = context.store.jobs()[0]["id"]
    assert queue.removal([slow]) == {"count": 1, "inProgress": 1, "savedFiles": 0}
    queue.pause(slow)
    assert wait_for(qapp, lambda: states(context) == ["paused"] and queue.runningCount == 0)
    assert queue.removal([slow]) == {"count": 1, "inProgress": 1, "savedFiles": 0}  # paused is still to finish
    assert _partials(context)  # a paused download keeps them to continue later
    queue.remove(slow, False)
    assert context.store.jobs() == [] and _partials(context) == []
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and context.store.history())
    done = context.store.jobs()[0]["id"]
    assert queue.removal([done]) == {"count": 1, "inProgress": 0, "savedFiles": 1}
    queue.remove(done, False)
    assert context.store.jobs() == [] and Path(context.store.history()[0]["filepath"]).exists()


def test_actions_on_several_downloads_at_once(qapp, queue, context):
    """One refresh and one Recycle Bin notice for the lot; removal() adds up what would be lost."""
    notices = []
    queue.notice.connect(notices.append)
    queue.pauseAll()
    queue.addLinks("https://fake.test/ok https://fake.test/playlist", "video")
    ids = [job["id"] for job in context.store.jobs()]
    changes = []
    queue.changed.connect(lambda: changes.append(True))
    queue.applyToJobs("pause", ids)
    assert states(context) == ["paused", "paused"] and len(changes) == 1
    assert queue.removal(ids) == {"count": 2, "inProgress": 2, "savedFiles": 0}
    queue.applyToJobs("resume", ids)
    queue.resumeAll()
    assert wait_for(qapp, lambda: states(context) == ["done", "done"] and len(context.store.history()) == 3)
    assert queue.removal(ids) == {"count": 2, "inProgress": 0, "savedFiles": 3}
    with patch.object(recycle_module, "to_recycle_bin", return_value=True):
        queue.applyToJobs("remove_saved", ids)
    assert context.store.jobs() == [] and context.store.history() == []
    assert notices[-1] == f"Moved 3 files to the {system.TRASH}."
    queue.applyToJobs("unknown", ids)  # ignored


def test_deleting_a_video_stops_extracting_its_audio_first(qapp, context, fake_ytdlp, tmp_path):
    """FFmpeg reading the video would keep Windows from moving it, so the extraction is stopped, taken
    off the list, and waited for before the players let go."""
    reading = threading.Event()

    def runner(command, on_line, stop):
        if command[0] == TOOLS.ffmpeg:
            reading.set()
            stop.wait(10)
            return 1, True
        return run_to_completion(fake_ytdlp + command[1:], on_line, stop)

    notifier = Notifier(lambda: None, lambda path: None)
    released: list[list[str]] = []
    queue = QueueController(context, ToolManager(context), notifier, runner=runner, release_player=released.append)
    video = tmp_path / "Clip (720p).mp4"
    video.write_bytes(b"v")
    video_id = context.store.add_history(str(video), title="Clip", kind="video")
    probe = VideoProbe(duration=2.0, audio_stream=1, audio_codec="aac")
    with patch.object(extract, "probe_video", return_value=probe):
        queue.extractAudio([video_id], {"audio_format": "flac", "embed_thumbnail": False, "lyrics": False})
        assert wait_for(qapp, reading.is_set)
        queue.release_files([str(video)])
    assert context.store.jobs() == [] and released == [[str(video)]]
    queue.shutdown()


def test_extract_audio_of_several_library_files_leaves_songs_out(qapp, queue, context, tmp_path):
    notices = []
    queue.notice.connect(notices.append)
    queue.pauseAll()
    song = tmp_path / "Song.mp3"
    song.write_bytes(b"a")
    song_id = context.store.add_history(str(song), title="Song", kind="audio")
    queue.extractAudio([song_id], {})
    assert context.store.jobs() == [] and notices[-1].startswith("Only videos have audio")
    video = tmp_path / "Clip (720p).mp4"
    video.write_bytes(b"v")
    video_id = context.store.add_history(str(video), title="Clip", kind="video")
    queue.extractAudio([song_id, video_id], {"audio_format": "flac"})
    jobs = context.store.jobs()
    assert [job["input_path"] for job in jobs] == [str(video)]



# ── Playlists in the list ──

def rows_of(queue) -> list[dict]:
    return [queue.model.get(i) for i in range(queue.model.count)]


def test_a_playlist_shows_its_videos_and_each_lands_in_the_library(qapp, queue, context):
    saved = []
    queue.fileSaved.connect(lambda history_id, path: saved.append(path))
    queue.addLinks("https://fake.test/listed", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and len(saved) == 3)
    job = context.store.jobs()[0]
    rows = rows_of(queue)
    assert [row["rowType"] for row in rows] == ["job", "entry", "entry", "entry"]
    assert rows[0]["entryCount"] == 3 and rows[0]["expanded"] is True and rows[0]["detail"] == "3 videos saved"
    assert [(row["number"], row["title"], row["statusText"]) for row in rows[1:]] == [
        (1, "First", "Saved"), (2, "Second", "Saved"), (3, "Third", "Saved")]
    assert rows[1]["lastFile"] == saved[0] and rows[1]["thumbnail"].endswith("/aaaaaaaaaaa/hq.jpg")
    records = sorted(context.store.history(), key=lambda record: record["position"])
    assert [record["position"] for record in records] == [1, 2, 3]
    assert {record["group_title"] for record in records} == {"Fake List"}
    assert queue.savedFiles(job["id"]) == [row["lastFile"] for row in rows[1:]]  # Play's order
    queue.setExpanded(job["id"], False)
    assert [row["rowType"] for row in rows_of(queue)] == ["job"]


def test_a_stalled_video_waits_while_the_rest_download(qapp, context, fake_ytdlp):
    def runner(command, on_line, stop):
        return run_to_completion(fake_ytdlp + command[1:], on_line, stop)
    notifier = Notifier(lambda: None, lambda path: None)
    queue = QueueController(context, ToolManager(context), notifier, runner=runner, stall_seconds=1.0)
    try:
        queue.addLinks("https://fake.test/stall", "video")
        job_id = context.store.jobs()[0]["id"]
        assert wait_for(qapp, lambda: states(context) == ["done"])
        assert context.store.item_counts(job_id) == {"done": 3}
        assert queue.model.get(queue.model.row_of(job_key(job_id)))["progress"] == 1.0
        # The stalled video was saved after the rest. Its "deferred" state can come and go between two
        # polls, so the order of the saved files is what shows it waited.
        saved = [record["video_id"] for record in sorted(context.store.history_for_job(job_id), key=lambda r: r["id"])]
        assert saved == ["aaaaaaaaaaa", "ccccccccccc", "bbbbbbbbbbb"]
    finally:
        queue.shutdown()


def test_videos_its_archive_records_show_as_downloaded_before(qapp, queue, context):
    """A list's videos still waiting when it ends, but in its archive, read "Downloaded before"."""
    from gfgmd.core.jobs import JobResult
    queue.pauseAll()
    queue.addLinks("https://fake.test/playlist", "video")
    job = context.store.jobs()[0]
    context.store.add_items(job["id"], [{"id": "aaaaaaaaaaa", "title": "First", "index": 1},
                                        {"id": "bbbbbbbbbbb", "title": "Second", "index": 2}])
    archive = Path(queue._job_archive(job))
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_text("youtube aaaaaaaaaaa\n", encoding="utf-8")
    queue._record_result(context.store.job(job["id"]), JobResult("done", archived=1, kind="video"))
    states_by_id = {item["item_id"]: item["state"] for item in context.store.job_items(job["id"])}
    assert states_by_id == {"aaaaaaaaaaa": "archived", "bbbbbbbbbbb": "pending"}


def test_a_wait_to_try_again_says_why():
    from gfgmd.core.progress import PHASE_WAIT
    snap = Snapshot(stage="Trying again in 5 minutes", phase=PHASE_WAIT, reason="The connection dropped")
    assert running_values(snap)["detail"] == "The connection dropped"


def test_a_video_set_aside_says_it_waits_for_its_server():
    job = {"id": 1, "state": "running", "options_json": "{}"}
    item = {"item_id": "bbbbbbbbbbb", "state": "deferred", "title": "Clip", "url": "", "thumbnail": "", "message": ""}
    assert entry_row(job, item, 2, "video", "", None)["statusText"] == "Waiting for its server"


def test_a_subscriptions_new_uploads_are_one_download(qapp, queue, context):
    from gfgmd.core.sources import source_from_url
    queue.pauseAll()
    source = source_from_url("https://www.youtube.com/playlist?list=PLabcdefghijklmnop")
    uploads = [{"id": video_id, "title": f"Upload {video_id[:3]}", "url": f"https://fake.test/batch/{video_id}",
                "thumbnail": ""} for video_id in ("aaaaaaaaaaa", "bbbbbbbbbbb")]
    options = base_options(load_settings(), "video")
    assert queue.add_subscription_items(uploads, source, options, 1, None, title="Mix", url="https://youtu.be/mix",
                                        folder="Mix: Best of") == 2
    job = context.store.jobs()[0]
    assert (job["title"], job["batch"], job["folder"], job["items_total"]) == ("Mix: 2 videos", 1, "Mix: Best of", 2)
    queue.resumeAll()
    assert wait_for(qapp, lambda: states(context) == ["done"])
    assert {Path(record["filepath"]).parent.name for record in context.store.history()} == {"Mix_ Best of"}
    assert context.store.item_counts(job["id"]) == {"done": 2}


def test_picked_flags_say_what_the_selection_allows(qapp, queue, context):
    queue.pauseAll()
    queue.addLinks("https://fake.test/ok", "video")
    job_id = context.store.jobs()[0]["id"]
    nothing_saved = {"canRetry": False, "hasFiles": False, "hasVideos": False}
    assert queue.pickedFlags([job_id]) == {"canPause": True, "canResume": False, **nothing_saved}
    queue.pause(job_id)
    assert queue.pickedFlags([job_id]) == {"canPause": False, "canResume": True, **nothing_saved}


def test_files_are_grouped_by_their_playlist_folder(tmp_path):
    root = tmp_path / "Videos"
    assert group_of(root / "Clip.mp4", root) == ("", "")
    key, title = group_of(root / "Channel" / "Videos" / "Clip.mp4", root)
    assert key == str(root / "Channel" / "Videos").casefold() and title == "Channel · Videos"
    assert group_of(tmp_path / "Elsewhere" / "Clip.mp4", root) == ("", "")


# ── A video inside a playlist, and Smart Mode ──

IN_LIST = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabcdefghijklmnop"


def test_a_video_inside_a_playlist_waits_for_the_answer(qapp, queue, context):
    """Other links queue at once; the answer decides, and remembering it skips the question next time."""
    queue.pauseAll()
    asked = []
    queue.playlistQuestion.connect(asked.append)
    assert queue.addLinks(f"https://fake.test/ok\n{IN_LIST}", "video") == 2
    assert asked == [1] and [job["url"] for job in context.store.jobs()] == ["https://fake.test/ok"]
    queue.answerPlaylist("video", False)
    job = context.store.jobs()[1]
    assert (job["source_kind"], job["source_id"], job["url"]) == ("video", "dQw4w9WgXcQ",
                                                                  "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert load_settings()["downloads"]["playlist_links"] == "ask"
    saved = []
    queue.settingsSaved.connect(lambda: saved.append(True))
    queue.addLinks(IN_LIST, "audio")
    queue.answerPlaylist("playlist", True)
    assert saved == [True]  # Preferences reads the remembered answer again
    job = context.store.jobs()[2]
    assert (job["source_kind"], job["source_id"], job["url"]) == ("playlist", "PLabcdefghijklmnop", IN_LIST)
    assert json.loads(job["options_json"])["kind"] == "audio"
    assert load_settings()["downloads"]["playlist_links"] == "playlist"
    queue.addLinks(IN_LIST, "video")  # remembered: no question
    assert asked == [1, 1] and len(context.store.jobs()) == 4


def test_cancelling_the_question_drops_the_waiting_links(qapp, queue, context):
    queue.pauseAll()
    queue.addLinks(IN_LIST, "video")
    queue.answerPlaylist("", True)
    assert context.store.jobs() == [] and load_settings()["downloads"]["playlist_links"] == "ask"
    queue.answerPlaylist("video", False)  # nothing waits any more
    assert context.store.jobs() == []


def test_the_question_names_and_pictures_the_video_and_its_playlist(qapp, context):
    """The waiting link's video and playlist titles and thumbnails come from oEmbed, and go with the answer."""
    asked = []

    def fetch(url):
        asked.append(url)
        if "playlist%3Flist%3DPLabcdefghijklmnop" in url:
            return {"title": "Road trip", "author_name": "Someone", "thumbnail_url": "https://i.ytimg.com/vi/x/hq.jpg"}
        return {"title": "Never Gonna Give You Up", "author_name": "Rick Astley",
                "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"}

    queue = QueueController(context, ToolManager(context), Notifier(lambda: None, lambda path: None),
                            quick_fetch=fetch)
    try:
        queue.pauseAll()
        queue.addLinks(IN_LIST, "video")
        assert wait_for(qapp, lambda: queue.heldVideo and queue.heldPlaylist, timeout=5.0)
        assert queue.heldVideo == {"title": "Never Gonna Give You Up", "uploader": "Rick Astley",
                                   "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"}
        assert queue.heldPlaylist["title"] == "Road trip"
        assert any("watch%3Fv%3DdQw4w9WgXcQ%26" not in url and "dQw4w9WgXcQ" in url for url in asked)
        queue.addLinks("https://www.youtube.com/watch?v=aaaaaaaaaaa&list=PLother", "video")
        assert len(asked) == 2  # a second link joins the open question; the first one's details stay
        queue.answerPlaylist("video", False)
        assert queue.heldVideo == {} and queue.heldPlaylist == {}
    finally:
        queue.shutdown()


def test_links_from_outside_open_download_options_when_smart_mode_is_off(qapp, queue, context):
    queue.pauseAll()
    requested = []
    queue.optionsRequested.connect(lambda links, kind: requested.append((links, kind)))
    settings = load_settings()
    settings["downloads"]["smart_mode"] = False
    save_settings(settings)
    assert queue.receiveLinks("https://fake.test/ok fake.test/flaky", "audio") == 2
    assert requested == [(["https://fake.test/ok", "https://fake.test/flaky"], "audio")] and context.store.jobs() == []
    settings["downloads"]["smart_mode"] = True
    save_settings(settings)
    assert queue.receiveLinks("https://fake.test/ok", "audio") == 1
    assert json.loads(context.store.jobs()[0]["options_json"])["kind"] == "audio"


def test_smart_mode_uses_the_video_or_audio_defaults(qapp, queue, context):
    """Audio has its own "Save in the file" choices; the video quality default applies."""
    queue.pauseAll()
    settings = load_settings()
    settings["formats"].update({"max_height": 720, "embed_thumbnail": True, "audio_embed_cover": False})
    save_settings(settings)
    queue.addLinks("https://fake.test/ok", "video")
    queue.addLinks("https://fake.test/ok", "audio")
    video, audio = (json.loads(job["options_json"]) for job in context.store.jobs())
    assert (video["kind"], video["max_height"], video["embed_thumbnail"]) == ("video", 720, True)
    assert (audio["kind"], audio["embed_thumbnail"]) == ("audio", False)


def _history(context: AppContext) -> list[tuple[str, str]]:
    """(kind, file name) of each library record, sorted."""
    return sorted((record["kind"], Path(record["filepath"]).name) for record in context.store.history())


def test_a_picture_site_link_saves_its_pictures(qapp, queue, context, tmp_path):
    """A picture site's link saves pictures whatever was chosen, in the pictures folder."""
    assert queue.addLinks("https://imgur.com/a/album1", "audio") == 1
    assert wait_for(qapp, lambda: states(context) == ["done"])
    job = context.store.jobs()[0]
    assert json.loads(job["options_json"])["kind"] == "photo" and job["output_root"] == str(tmp_path / "Pictures")
    assert job["message"] == "3 pictures saved"
    assert wait_for(qapp, lambda: len(context.store.history()) == 3)
    assert _history(context) == [("photo", "album 01.jpg"), ("photo", "album 02.png"), ("photo", "album 03.gif")]
    folder = tmp_path / "Pictures" / "Imgur album1"
    assert sorted(path.name for path in folder.iterdir()) == ["album 01.jpg", "album 02.png", "album 03.gif"]
    assert queue.model.get(0)["kind"] == "photo"
    # Saved before: the archive skips them all.
    queue.addLinks("https://imgur.com/a/album1", "video")
    assert wait_for(qapp, lambda: states(context) == ["done", "done"])
    assert context.store.jobs()[1]["message"] == "All 3 were downloaded before"


def test_a_direct_picture_link_keeps_its_name(qapp, queue, context, tmp_path):
    assert queue.addLinks("https://fake.test/sunset.jpg", "video") == 1
    assert wait_for(qapp, lambda: states(context) == ["done"])
    assert (tmp_path / "Pictures" / "sunset.jpg").read_bytes() == b"direct"
    assert wait_for(qapp, lambda: _history(context) == [("photo", "sunset.jpg")])


def test_a_post_saves_its_videos_then_its_pictures(qapp, queue, context, tmp_path, fake_gallerydl):
    assert queue.addLinks("https://x.com/mixed/status/1", "video") == 1
    assert wait_for(qapp, lambda: states(context) == ["done"])
    assert context.store.jobs()[0]["message"] == "1 video and 1 picture saved"
    assert wait_for(qapp, lambda: len(context.store.history()) == 2)
    assert _history(context) == [("photo", "mixed 01.jpg"), ("video", "Mixed Post (720p).mp4")]
    # The pictures pass leaves the post's videos to yt-dlp, and its one picture needs no folder.
    argv = json.loads((Path(fake_gallerydl[-1]) / "gallery-argv.json").read_text(encoding="utf-8"))
    assert "--filter" in argv and "extractor.twitter.videos=false" in argv
    assert (tmp_path / "Pictures" / "mixed 01.jpg").is_file() and not (tmp_path / "Pictures" / "X (Twitter) 1").exists()
    picture = next(record for record in context.store.history() if record["kind"] == "photo")
    assert picture["output_root"] == str(tmp_path / "Pictures")


def test_a_post_with_pictures_only_is_done_with_them(qapp, queue, context, tmp_path):
    """yt-dlp finds no video in it; the pictures pass saves the post's pictures in its own folder."""
    assert queue.addLinks("https://x.com/pictures/status/2", "video") == 1
    assert wait_for(qapp, lambda: states(context) == ["done"])
    job = context.store.jobs()[0]
    assert job["message"] == "4 pictures saved" and job["error_key"] == ""
    folder = tmp_path / "Pictures" / "X (Twitter) 2"
    assert sorted(path.name for path in folder.iterdir()) == ["post 01.jpg", "post 02.jpg", "post 03.webp",
                                                              "post 04.jpg"]


def test_saving_pictures_can_be_turned_off(qapp, queue, context):
    settings = load_settings()
    settings["downloads"]["save_photos"] = False
    save_settings(settings)
    queue.addLinks("https://x.com/pictures/status/2", "video")
    assert wait_for(qapp, lambda: states(context) == ["failed"])
    assert context.store.jobs()[0]["message"] == "This post has only pictures, no video."


def test_a_spotify_album_downloads_its_songs_from_youtube(qapp, queue, context, tmp_path):
    """Queued as songs whatever was chosen; each found song is saved, named, and listed under the album."""
    from tests.core.test_spotify import ALBUM_ID, album_page
    from gfgmd.controllers import queue_ctrl

    class Offline(queue_ctrl.SpotifyExecutor):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, page=lambda url: album_page("Song One", "Nowhere", "Song Three"),
                             cover=lambda url: b"\xff\xd8\xff", **kwargs)
    with patch.object(queue_ctrl, "SpotifyExecutor", Offline):
        assert queue.addLinks(f"https://open.spotify.com/album/{ALBUM_ID}?si=share", "video") == 1
        assert wait_for(qapp, lambda: states(context) in (["done"], ["failed"]))
    job = context.store.jobs()[0]
    assert json.loads(job["options_json"])["kind"] == "audio" and job["output_root"] == str(tmp_path / "Music")
    assert job["state"] == "done" and job["message"] == "2 songs saved, 1 couldn't be downloaded"
    assert job["title"] == "Fake Album"
    assert wait_for(qapp, lambda: len(context.store.history()) == 2)
    assert sorted(Path(record["filepath"]).name for record in context.store.history()) == [
        "Fake Artist - Song One.mp4", "Fake Artist - Song Three.mp4"]
    items = {item["title"]: item["state"] for item in context.store.job_items(job["id"])}
    assert items == {"Fake Artist - Song One": "done", "Fake Artist - Nowhere": "skipped",
                     "Fake Artist - Song Three": "done"}



def test_download_again_saves_a_picture_again(qapp, queue, context, tmp_path):
    """Download again on a picture saves it once more, past the pictures archive."""
    link = "https://imgur.com/a/album1"
    queue.addLinks(link, "video")
    assert wait_for(qapp, lambda: states(context) == ["done"])
    assert queue.addJob(link, {"kind": "photo", "ignore_archive": True}, [], "Album", "", 0.0)
    assert wait_for(qapp, lambda: states(context) == ["done", "done"])
    assert context.store.jobs()[1]["message"] == "3 pictures saved"


def job_rows(queue) -> list[dict]:
    return [row for row in queue.model.rows() if row["rowType"] == "job"]


def test_a_download_without_a_title_is_called_by_its_link_once_it_stops_reading(qapp, queue, context):
    queue.pauseAll()
    queue.addLinks("https://www.fake.test/gone.mp4", "video")
    job = context.store.jobs()[0]
    titles = {state: job_row({**job, "title": "", "state": state}, "", "", {}, False, "video")["title"]
              for state in ("queued", "running", "failed", "paused", "retry_wait")}
    assert titles == {"queued": "Reading the link...", "running": "Reading the link...", "failed": "fake.test/gone.mp4",
                      "paused": "fake.test/gone.mp4", "retry_wait": "fake.test/gone.mp4"}
    job = {**job, "title": "", "state": "running"}
    assert "title" not in queue._live_values(job, Snapshot(), {}, [])
    assert queue._live_values(job, Snapshot(phase=PHASE_DOWNLOAD), {}, [])["title"] == "fake.test/gone.mp4"
    assert "title" not in queue._live_values({**job, "title": "Known"}, Snapshot(phase=PHASE_DOWNLOAD), {}, [])


def test_downloads_show_what_is_happening_first(qapp, queue, context):
    """Downloading, then needing attention, then waiting, then ended; each group in queue order."""
    queue.pauseAll()
    states = ["done", "queued", "failed", "running", "paused", "cancelled", "retry_wait", "scheduled", "needs_auth"]
    queue.addLinks("\n".join(f"https://fake.test/ok?n={n}" for n in range(len(states))), "video")
    ids = [job["id"] for job in context.store.jobs()]
    for job_id, state in zip(ids, states):
        context.store.update_job(job_id, state=state)
    queue._sync_model()
    shown = job_rows(queue)
    assert [row["jobState"] for row in shown] == ["running", "failed", "retry_wait", "needs_auth", "queued", "paused",
                                                  "scheduled", "done", "cancelled"]
    edges = {row["jobState"]: (row["canMoveUp"], row["canMoveDown"]) for row in shown}
    assert edges["running"] == (False, False)  # alone in its group
    assert (edges["failed"], edges["needs_auth"], edges["paused"]) == ((False, True), (True, False), (True, True))

    # Move up passes the download above it in its group, whatever ended download sits between in the queue.
    by_state = dict(zip(states, ids))
    queue.move(by_state["paused"], -1)
    assert [row["jobState"] for row in job_rows(queue)][4:7] == ["paused", "queued", "scheduled"]
    queue.move(by_state["paused"], -1)  # the top of its group: nothing to pass
    assert [row["jobState"] for row in job_rows(queue)][4:7] == ["paused", "queued", "scheduled"]
    queue.move(by_state["done"], 1)
    assert [row["jobState"] for row in job_rows(queue)][-2:] == ["cancelled", "done"]


def test_a_playlists_videos_show_what_is_happening_first(qapp, queue, context):
    """The video downloading, then those that couldn't download or wait for another try, then those
    still to come, then those saved; each group in playlist order, each video with its own number."""
    from gfgmd.controllers.queue_ctrl import _Running
    queue.pauseAll()
    states = {"v1": "done", "v2": "failed", "v3": "pending", "v4": "archived", "v5": "deferred", "v6": "pending",
              "v7": "skipped", "v8": "pending"}
    items = [{"id": item_id, "title": item_id.upper(), "index": n, "url": f"https://www.youtube.com/watch?v={item_id}"}
             for n, item_id in enumerate(states, start=1)]
    assert queue.addJob("https://www.youtube.com/playlist?list=PLabcdefghijklmnop", {"kind": "video"}, items,
                        "A list", "", 0)
    job_id = context.store.jobs()[0]["id"]
    context.store.set_item_states(job_id, [(item_id, state, "") for item_id, state in states.items()])
    context.store.update_job(job_id, state="running")
    snap = Snapshot(stage="Downloading", phase=PHASE_DOWNLOAD, item_id="v6", item_fraction=0.4)

    class Executor:
        def snapshot(self):
            return snap

        def take_updates(self):
            return []

        def partial_files(self):
            return set()

    running = _Running(job_id, "archive", "youtube", False, context.store.job(job_id)["output_root"])
    running.executor = Executor()  # type: ignore[assignment]
    queue._running[job_id] = running
    queue._snapshots[job_id] = snap
    try:
        queue.setExpanded(job_id, True)
        entries = [(row["itemId"], row["number"]) for row in queue.model.rows() if row["rowType"] == "entry"]
        assert entries == [("v6", 6), ("v2", 2), ("v5", 5), ("v7", 7), ("v3", 3), ("v8", 8), ("v1", 1), ("v4", 4)]
        # v6 is saved and v8 starts: v6 takes its place among the saved ones, v8 goes on top.
        context.store.set_item_states(job_id, [("v6", "done", "")])
        snap = replace(snap, item_id="v8")
        queue._snapshots[job_id] = snap
        queue._sync_model()
        entries = [row["itemId"] for row in queue.model.rows() if row["rowType"] == "entry"]
        assert entries == ["v8", "v2", "v5", "v7", "v3", "v1", "v4", "v6"]
    finally:
        del queue._running[job_id]


def test_one_video_of_a_list_is_paused_put_first_or_tried_again(qapp, queue, context):
    """Each video's own button: Pause and Resume, Download first, and Try again; an ended list is
    queued again for what was asked of it, and the list's runs read it all as they start."""
    queue.pauseAll()
    items = [{"id": f"v{n}", "title": f"V{n}", "index": n, "url": f"https://www.youtube.com/watch?v=v{n}"}
             for n in range(1, 6)]
    assert queue.addLinks("https://fake.test/ok", "video") == 1
    assert queue.addJob("https://www.youtube.com/playlist?list=PLabcdefghijklmnop", {"kind": "video"}, items,
                        "A list", "", 0)
    other, job_id = (job["id"] for job in context.store.jobs())
    context.store.set_item_states(job_id, [("v2", "failed", "HTTP Error 403"), ("v3", "skipped", "Private video")])
    context.store.update_job(job_id, skip_ids_json='["v3"]')

    def entries() -> dict:
        queue._sync_model()
        return {row["itemId"]: row for row in queue.model.rows() if row["rowType"] == "entry"}

    queue.setExpanded(job_id, True)
    rows = entries()
    assert (rows["v1"]["canPauseItem"], rows["v1"]["canFirstItem"], rows["v1"]["canRetryItem"]) == (True, True, False)
    assert (rows["v2"]["canRetryItem"], rows["v3"]["canRetryItem"], rows["v2"]["canPauseItem"]) == (True, True, False)

    queue.pauseEntry(job_id, "v4")
    assert (entries()["v4"]["statusText"], entries()["v4"]["canResumeItem"]) == ("Paused", True)
    queue.firstEntry(job_id, "v5")
    queue.firstEntry(job_id, "v1")  # the latest asked goes first
    assert [job["id"] for job in context.store.jobs()][0] == job_id  # first among the waiting downloads
    queue.retryEntry(job_id, "v3")
    assert context.store.job(job_id)["skip_ids_json"] == "[]"
    controls = queue._controls(job_id)
    assert (controls.held, controls.first, controls.retry) == (("v4",), (1, 5), ("v3",))
    assert queue._controls(job_id).retry == ()  # handed over once
    assert other in [job["id"] for job in context.store.jobs()]

    # An ended list is queued again for a video resumed in it.
    context.store.update_job(job_id, state="done")
    queue.resumeEntry(job_id, "v4")
    assert context.store.job(job_id)["state"] == "queued" and entries()["v4"]["statusText"] == "Waiting"


def test_download_first_puts_a_waiting_download_next(qapp, queue, context):
    queue.pauseAll()
    queue.addLinks("https://fake.test/ok?a=1\nhttps://fake.test/ok?a=2\nhttps://fake.test/ok?a=3", "video")
    first, second, third = (job["id"] for job in context.store.jobs())
    queue._sync_model()
    shown = {row["jobId"]: row["canFirst"] for row in queue.model.rows()}
    assert shown == {first: False, second: True, third: True}
    queue.downloadFirst(third)
    assert [job["id"] for job in context.store.jobs()] == [third, first, second]


def test_a_running_list_hears_what_was_asked_of_its_videos(qapp, queue, context, tmp_path):
    """Pause and Download first restart its run at once; Resume and Try again wait for the run to end."""
    from gfgmd.controllers.queue_ctrl import _Running
    queue.pauseAll()
    items = [{"id": f"v{n}", "title": f"V{n}", "index": n, "url": f"https://www.youtube.com/watch?v=v{n}"}
             for n in range(1, 4)]
    assert queue.addJob("https://www.youtube.com/playlist?list=PLabcdefghijklmnop", {"kind": "video"}, items,
                        "A list", "", 0)
    job_id = context.store.jobs()[0]["id"]
    context.store.update_job(job_id, state="running")
    executor = JobExecutor(JobSpec("u", Source("playlist", "PL"), DownloadOptions(),
                                   RunPaths(tmp_path, tmp_path / "a.txt", tmp_path / "j", tmp_path / "c")),
                           lambda: TOOLS)
    asked: list[tuple] = []
    executor.replan = lambda restart, number=0, url="": asked.append((restart, number))  # type: ignore[method-assign]
    running = _Running(job_id, "archive", "youtube", False, "")
    running.executor = executor
    queue._running[job_id] = running
    try:
        queue.pauseEntry(job_id, "v2")
        queue.resumeEntry(job_id, "v2")
        queue.firstEntry(job_id, "v3")
        assert asked == [(True, 2), (False, 2), (True, 3)]
        assert context.store.job(job_id)["state"] == "running"  # never queued again while it runs
    finally:
        del queue._running[job_id]


def test_save_to_vault_off_keeps_one_download_in_the_folders(qapp, queue, context):
    settings = load_settings()
    settings["downloads"].update(vault="a1", vault_name="Personal", vault_pin="fp")
    save_settings(settings)
    assert queue.addLinksWith("https://fake.test/in", {"kind": "video"}) == 1
    assert queue.addLinksWith("https://fake.test/out", {"kind": "video", "vault": "", "vault_pin": ""}) == 1
    vaults = {job["url"]: json.loads(job["options_json"])["vault"] for job in context.store.jobs()}
    assert vaults == {"https://fake.test/in": "a1", "https://fake.test/out": ""}


def test_a_download_bound_for_a_vault_is_sealed_and_kept_out_of_the_library(qapp, queue, context):
    """With "Save new downloads in a vault", the saved file goes to gfgLock's sealer, not the Library."""
    settings = load_settings()
    settings["downloads"].update(vault="a1", vault_name="Personal", vault_pin="fp")
    settings["notifications"] = {"enabled": True}
    save_settings(settings)
    sealed = []
    queue._vault_sealer.seal = sealed.append
    posted = []
    queue._notifier.posted.connect(lambda title, body, has_file: posted.append((title, body, has_file)))
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"] and sealed and posted)
    title, body, has_file = posted[0]
    assert title == "Download finished" and body.startswith("Vault download") and "Clip" not in body and not has_file
    assert "Clip" not in queue.summary
    batch = sealed[0]
    assert (batch.vault, batch.pin, batch.vault_name, batch.into) == ("a1", "fp", "Personal", "Videos")
    assert batch.files[0].name == "Clip (720p).mp4"
    assert "vault-staging" in batch.files[0].parts  # staged privately, never in the Videos folder
    assert not (Path(context.download_root()) / "Clip (720p).mp4").exists()
    assert context.store.history() == []
    # Its archive stays in the job's folder (removed with the job), never beside the staged files.
    job = context.store.jobs()[0]
    assert queue._job_archive(job) == str(context.job_dir(job["id"]) / VAULT_ARCHIVE)
    assert not (Path(job["output_root"]) / ".archives").exists()
    # The list says only that the vault has a download, and forgets it once gfgLock has the file.
    row = queue.model.get(0)
    assert queue.model.rowCount() == 1 and queue.jobCount == 0
    assert (row["rowType"], row["title"], row["url"], row["thumbnail"]) == ("vault", "Personal", "", "")
    assert "Clip" not in str(row) and "fake.test" not in str(row)
    context.store.update_job(job["id"], thumbnail="https://fake.test/clip.jpg")
    context.thumbnails_dir.mkdir(parents=True, exist_ok=True)
    picture = cache_file(context.thumbnails_dir, "https://fake.test/clip.jpg")
    picture.write_bytes(b"x")
    queue._vaultReport.emit("Saved 1 file into the vault Personal.", batch, True)
    assert context.store.jobs() == [] and queue.model.rowCount() == 0
    assert not picture.exists()


def _library_file(context, root: Path, name: str, **values) -> int:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    return context.store.add_history(str(path), title=path.stem, output_root=str(root), **{"kind": "video", **values})


def test_moving_picked_files_to_a_vault_forgets_those_that_went_in(queue, context, tmp_path):
    """Whatever stayed behind keeps its record; a list's folder and its place in Downloads go with its last file."""
    settings = load_settings()
    settings["downloads"].update(vault="a1", vault_name="Personal", vault_pin="fp")
    save_settings(settings)
    root = tmp_path / "Videos"
    clip = _library_file(context, root, "Clip.mp4", thumbnail="https://fake.test/clip.jpg")
    (root / "Clip.en.srt").write_text("x")
    (root / "Clip.mp3").write_text("a song of the same name, which wasn't picked")
    first = _library_file(context, root, "Talks/One.mp4", group_title="Channel · Talks", group_key="t")
    song = _library_file(context, root, "Song.mp3", kind="audio")
    context.thumbnails_dir.mkdir(parents=True, exist_ok=True)
    picture = cache_file(context.thumbnails_dir, "https://fake.test/clip.jpg")
    picture.write_bytes(b"x")
    sealed: list = []
    queue._vault_sealer.seal = sealed.append
    queue.moveToVault([clip, first, song], "a1", "Personal")
    assert [f.name for batch in sealed for beside in batch.beside.values() for f in beside] == ["Clip.en.srt"]
    assert {(b.into, tuple(f.name for f in b.files), b.pin) for b in sealed} == {
        ("Videos", ("Clip.mp4",), "fp"), ("Videos/Channel/Talks", ("One.mp4",), "fp"),
        ("Music", ("Song.mp3",), "fp")}
    for batch in sealed:
        kept = batch.into == "Music"
        for file in batch.files:
            file.unlink()  # the song only by accident: it isn't in the vault, so it isn't forgotten
            if not kept:
                batch.gone.add(file)
        queue._vaultReport.emit("", batch, not kept)
    assert [record["id"] for record in context.store.history()] == [song]
    assert not picture.exists() and not (root / "Talks").exists() and root.exists()
    (root / "Song.mp3").write_bytes(b"x")
    queue.moveToVault([song], "b2", "Other")
    assert sealed[-1].pin == ""  # the pinned key is the downloads' vault's


def test_moving_a_download_to_a_vault_takes_it_off_the_list(qapp, queue, context):
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"])
    job = context.store.jobs()[0]
    assert queue.pickedFlags([job["id"]])["hasFiles"] and queue.pickedFlags([job["id"]])["hasVideos"]
    sealed: list = []
    queue._vault_sealer.seal = sealed.append
    queue.moveJobsToVault([job["id"]], "a1", "Personal")
    assert moving_note().is_file()
    for file in sealed[0].files:
        file.unlink()
        sealed[0].gone.add(file)
    queue._vaultReport.emit("", sealed[0], True)
    assert context.store.jobs() == [] and context.store.history() == [] and queue.model.rowCount() == 0
    assert not moving_note().exists()


def test_a_move_that_ended_after_the_app_closed_is_settled_at_the_next_start(queue, context, tmp_path):
    went, stayed = (_library_file(context, tmp_path / "Videos", name) for name in ("Went.mp4", "Stayed.mp4"))
    queue._vault_sealer.seal = lambda _batch: None
    queue.moveToVault([went, stayed], "a1", "Personal")
    (tmp_path / "Videos" / "Went.mp4").unlink()
    queue._moving = {}  # as a new start has it
    queue._finish_moves()
    assert [record["id"] for record in context.store.history()] == [stayed]
    assert not moving_note().exists()


def test_an_already_downloaded_row_stands_for_the_librarys_file(qapp, queue, context):
    """Its menu acts on that file, and one that is there comes before a deleted one of the type asked for."""
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"])
    record = context.store.history()[0]
    queue.addJob("https://fake.test/ok", {"kind": "video"}, [], "", "", 0.0)
    assert wait_for(qapp, lambda: states(context) == ["done", "done"])
    again = next(job["id"] for job in context.store.jobs() if job["id"] != record["job_id"])
    assert queue.savedIds([again]) == [record["id"]]
    other = _library_file(context, Path(record["filepath"]).parent, "Clip.mkv", video_id=record["video_id"], site=record["site"],
                          url=record["url"])
    Path(record["filepath"]).unlink()
    context.store.set_missing([record["id"]], True)
    assert queue._existing_file(context.store.job(again), [record["video_id"]], there=False)["id"] == other


def test_a_vault_download_whose_files_stayed_behind_stays_in_the_list(qapp, queue, context):
    """When gfgLock takes no files, the row is the way to them; the next start forgets it once they are gone."""
    settings = load_settings()
    settings["downloads"].update(vault="a1", vault_name="Personal", vault_pin="fp")
    save_settings(settings)
    queue._vault_sealer.seal = lambda batch: queue._vaultReport.emit("It needs gfgLock.", batch, False)
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"])
    queue._drop_sealed_left()
    assert states(context) == ["done"]
    for left in Path(context.store.jobs()[0]["output_root"]).rglob("*.mp4"):
        left.unlink()
    queue._drop_sealed_left()
    assert context.store.jobs() == []


def _vault_job(context, vault: str, title: str, state: str = "paused", **fields) -> int:
    job_id = context.store.add_job(f"https://fake.test/{title}", "video", title, "fake", {"kind": "video", "vault": vault}, "",
                                   title=title, thumbnail=f"https://img.fake.test/{title}")
    context.store.update_job(job_id, state=state, **fields)
    return job_id


def _shown(queue) -> list[tuple[str, str]]:
    return [(row["rowType"], row["title"]) for row in queue.model.rows()]


def test_a_locked_vaults_downloads_are_not_in_the_list(queue, context):
    """Its row stands for them, without a word on what they are, until the vault is unlocked here."""
    secret = _vault_job(context, "a1", "Secret", state="failed", message="Secret isn't available", action="open_browser")
    _vault_job(context, "b2", "Other")
    _vault_job(context, "", "Plain")
    hidden = []
    queue.vaultsHidden.connect(lambda: hidden.append(True))
    queue.set_vaults({"a1": "Personal", "b2": "Work"}, set())
    assert _shown(queue) == [("vault", "Personal"), ("vault", "Work"), ("job", "Plain")]
    rows = str(queue.model.rows())
    assert "Secret" not in rows and "Other" not in rows and queue.jobCount == 1
    assert "1 needs attention" in queue.model.get(0)["detail"]
    queue.set_vaults({"a1": "Personal", "b2": "Work"}, {"a1"})
    assert _shown(queue) == [("vault", "Personal"), ("job", "Secret"), ("vault", "Work"), ("job", "Plain")]
    row = queue.model.get(1)
    assert row["inVault"] and row["thumbnail"] == "https://img.fake.test/Secret" and not row["canRedownload"]
    assert not hidden and queue.model.get(0)["expanded"] and queue.vaultJobs("a1") == [secret]
    queue.set_vaults({"a1": "Personal", "b2": "Work"}, set())
    assert "Secret" not in str(queue.model.rows()) and hidden == [True]


def test_a_download_for_a_vault_leaves_no_thumbnail_on_the_disk(queue, context):
    """Download options cached it; other downloads keep theirs."""
    shown = [f"https://img.fake.test/{name}.jpg" for name in ("vault", "plain")]
    kept = [cache_file(context.thumbnails_dir, url) for url in shown]
    for path in kept:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"picture")
    queue.pauseAll()
    for url, vault in zip(shown, ("a1", ""), strict=True):
        queue._add("https://fake.test/v", Source("video", "v", "fake", ""), DownloadOptions(vault=vault, vault_pin="f" * 32 if vault else ""),
                   thumbnail=url)
    assert [path.exists() for path in kept] == [False, True]


def test_a_vaults_downloads_move_among_themselves(queue, context):
    first, plain, second = _vault_job(context, "a1", "One"), _vault_job(context, "", "Plain"), _vault_job(context, "a1", "Two")
    queue.set_vaults({"a1": "Personal"}, {"a1"})
    assert _shown(queue) == [("vault", "Personal"), ("job", "One"), ("job", "Two"), ("job", "Plain")]
    assert [row["canMoveUp"] for row in queue.model.rows() if row["rowType"] == "job"] == [False, True, False]
    queue.move(second, -1)
    assert _shown(queue)[1:3] == [("job", "Two"), ("job", "One")]
    queue.move(plain, 1)  # nothing outside the vault to pass
    assert [job["id"] for job in context.store.jobs()][-1] in (plain, first)
    assert _shown(queue)[-1] == ("job", "Plain")


def test_a_locked_vaults_downloads_can_be_paused_resumed_and_removed(queue, context):
    queue.pauseAll()
    waiting, failed = _vault_job(context, "a1", "One", state="queued"), _vault_job(context, "a1", "Two", state="failed")
    plain = _vault_job(context, "", "Plain", state="queued")
    queue.set_vaults({"a1": "Personal"}, set())
    queue.applyToVault("pause", "a1")
    assert [context.store.job(job)["state"] for job in (waiting, failed, plain)] == ["paused", "failed", "queued"]
    row = queue.model.get(queue.model.row_of(vault_key("a1")))
    assert row["canResume"] and row["canRetry"] and not row["canPause"]
    queue.applyToVault("resume", "a1")
    queue.applyToVault("retry", "a1")
    assert [context.store.job(job)["state"] for job in (waiting, failed)] == ["queued", "queued"]
    queue.applyToVault("remove", "a1")  # only by its ids, after the question
    assert len(queue.vaultJobs("a1")) == 2
    queue.applyToJobs("remove", queue.vaultJobs("a1"))
    assert _shown(queue) == [("job", "Plain")]


def test_a_vaults_total_counts_what_is_saved_and_never_goes_back(queue, context):
    one, two = _vault_job(context, "a1", "One"), _vault_job(context, "a1", "Two")
    queue.set_vaults({"a1": "Personal"}, set())
    queue._furthest.update({one: 1.0, two: 0.5})
    queue._sync_model()
    row = queue.model.get(0)
    assert (row["progress"], row["itemText"]) == (0.75, "0 of 2 saved")
    context.store.update_job(one, state="done", files_done=1)
    queue._sealing[one] = 0
    assert queue._drop_sealed(one)
    queue._sync_model()
    row = queue.model.get(0)
    assert (row["progress"], row["itemText"], row["statusText"]) == (0.75, "1 of 2 saved", "Paused")
    queue.remove(two, False)
    assert queue.model.rowCount() == 0
    _vault_job(context, "a1", "Three")
    queue._sync_model()
    assert queue.model.get(0)["itemText"] == ""  # a new card counts anew


def test_a_vault_row_says_how_its_downloads_are_doing():
    def row(*states: str, saved: int = 0, left: int = 0, speed: float = 0.0) -> dict:
        jobs = [{"id": number, "state": state} for number, state in enumerate(states)]
        return vault_row("a1", "Personal", jobs, saved, {0: 0.5}, left, speed, False)
    running = row("running", "queued", saved=2, speed=2 * 1024 * 1024)
    assert (running["statusText"], running["itemText"], running["detail"]) == ("Downloading", "2 of 4 saved", "62%  ·  2.0 MB/s")
    assert row("queued")["statusText"] == "Waiting" and row("failed", "needs_auth")["detail"].endswith("2 need attention")
    assert row("done")["statusText"] == "Saving to the vault" and row("done", left=1)["statusText"] == "Not finished"
    assert row("cancelled")["statusText"] == "Cancelled" and row("cancelled")["detail"] == ""


def test_save_as_auto_queues_each_link_as_its_own_kind_and_pictures_forces_pictures(queue, monkeypatch):
    seen = []
    monkeypatch.setattr(queue, "_queue_links",
                        lambda text, options, scope="": seen.append((options.kind, text)) or len(text.split()))
    pasted = "https://fake.test/ok\nhttps://site.test/p.JPG\nhttps://music.youtube.com/watch?v=dQw4w9WgXcQ"
    assert queue.addLinks(pasted, "auto") == 3
    assert sorted(seen) == [("audio", "https://music.youtube.com/watch?v=dQw4w9WgXcQ"),
                            ("photo", "https://site.test/p.JPG"), ("video", "https://fake.test/ok")]
    seen.clear()
    assert queue.addLinks("https://x.com/a/status/1", "photo") == 1
    assert seen == [("photo", "https://x.com/a/status/1")]


# ── Videos from the Browser page ──────────────────────────────────────────

def page_info(scenario: str, **more) -> dict:
    """A video's details as the Browser page finds them (the fake yt-dlp goes by the link in them)."""
    return {"id": "a1b2c3d4e5", "title": "Secret film", "webpage_url": f"https://fake.test/{scenario}",
            "formats": [{"format_id": "hls", "url": "https://cdn.fake.test/m.m3u8?token=signed", "height": 1080,
                         "cookies": "session=hidden"}], **more}


def traces(folder: Path, *words: str) -> list[str]:
    """The files below a folder that hold any of these words, in their names or their bytes."""
    found = []
    for path in folder.rglob("*"):
        data = path.read_bytes() if path.is_file() else b""
        if any(word in path.name or word.encode() in data for word in words):
            found.append(path.name)
    return found


def test_a_pages_video_downloads_and_keeps_its_page_link(qapp, queue, context, tmp_path):
    page = "https://videos.fake.test/watch/7"
    assert queue.add_page_video(page_info("ok"), page, {"kind": "video", "max_height": 720})
    job = context.store.jobs()[0]
    assert (job["origin"], job["url"], job["title"], job["site"]) == ("page", page, "Secret film", "videos.fake.test")
    assert wait_for(qapp, lambda: states(context) == ["done"])
    assert len(context.store.history()) == 1 and not queue._page_videos
    assert not traces(tmp_path / "local", "signed", "hidden")  # its addresses and session are in no file


def test_a_pages_video_that_ran_out_goes_on_once_its_page_is_opened_again(qapp, queue, context):
    page = "https://fake.test/watch/7"
    assert queue.add_page_video(page_info("refused"), page, {"kind": "video"})
    assert wait_for(qapp, lambda: states(context) == ["failed"])
    row = queue.model.get(0)
    assert (row["action"], row["canRetry"], row["url"]) == ("open_browser", True, page)
    assert queue.add_page_video(page_info("ok"), page, {"kind": "video"})  # the same video, found again
    assert wait_for(qapp, lambda: states(context) == ["done"])
    assert len(context.store.jobs()) == 1


def test_a_pages_video_waiting_across_a_restart_asks_for_its_page(qapp, queue, context):
    queue.pauseAll()
    queue.add_page_video(page_info("ok"), "https://fake.test/watch/7", {"kind": "video"})
    assert queue.add_page_video(page_info("ok"), "https://fake.test/watch/7", {"kind": "video"})
    assert len(context.store.jobs()) == 1  # already in the list
    queue._page_videos.clear()  # as after a restart
    queue.resumeAll()
    assert wait_for(qapp, lambda: states(context) == ["failed"])
    assert context.store.jobs()[0]["error_key"] == "page_expired"


def test_a_private_download_leaves_only_its_file(qapp, queue, context, tmp_path):
    """Its title and page show while it is in memory; the library, the logs, and the app's folders hold
    neither, during the download and after it."""
    settings = load_settings()
    settings["notifications"] = {"enabled": True}
    save_settings(settings)
    posted = []
    queue._notifier.posted.connect(lambda title, body, has_file: posted.append((title, body, has_file)))
    page = "https://private.fake.test/watch/7"
    assert queue.add_page_video(page_info("ok"), page, {"kind": "video"}, private=True)
    row = queue.model.get(0)
    assert (row["title"], row["site"], row["url"], row["thumbnail"]) == ("Secret film", "Incognito", "", "")
    job = context.store.jobs()[0]
    assert (job["title"], job["url"], job["thumbnail"], job["site"]) == ("Private download", "", "", "incognito")
    assert json.loads(job["options_json"])["lyrics_online"] is False  # a search would send the title away
    assert wait_for(qapp, lambda: states(context) == ["done"] and posted)
    record = context.store.history()[0]
    assert Path(record["filepath"]).is_file() and record["title"] == Path(record["filepath"]).stem
    assert (record["url"], record["site"], record["video_id"], record["thumbnail"], record["uploader"]) == ("",) * 5
    assert posted == [("Download finished", "Private download\n1 video saved", False)]
    row = queue.model.get(0)
    assert row["title"] == "Private download" and not (row["canRedownload"] or row["canRetry"] or row["canResume"])
    assert not queue._page_videos and not list(context.run_root.glob("private-*"))
    assert not list((tmp_path / "Downloads" / ".incomplete").glob("*")) and not list((tmp_path / "Downloads").glob(".archives/*"))
    context.store._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert not traces(tmp_path / "local", "Secret film", "private.fake.test", "signed", "hidden")


def test_a_private_download_that_fails_or_is_removed_keeps_nothing(qapp, queue, context, tmp_path):
    queue.add_page_video(page_info("refused"), "https://fake.test/w", {"kind": "video"}, private=True)
    assert wait_for(qapp, lambda: states(context) == ["failed"])
    row = queue.model.get(0)
    assert (row["title"], row["action"], row["canRetry"]) == ("Private download", "", False)
    assert not queue._page_videos and not list(context.run_root.glob("private-*"))
    queue.pauseAll()
    queue.add_page_video(page_info("ok"), "https://fake.test/w", {"kind": "video"}, private=True)
    queue.remove(context.store.jobs()[1]["id"], False)
    assert len(context.store.jobs()) == 1 and not queue._page_videos


def test_private_downloads_do_not_outlive_the_app(qapp, queue, context, tmp_path):
    """One left unfinished by a crash goes at the next start, with its partial files and notes."""
    queue.pauseAll()
    queue.add_page_video(page_info("ok"), "https://fake.test/w", {"kind": "video"}, private=True)
    job = context.store.jobs()[0]
    partial = Path(job["output_root"]) / ".incomplete" / f"private-{job['id']}" / "Secret film.mp4.part"
    notes = context.run_root / f"private-{job['id']}" / "files.jsonl"
    for path in (partial, notes):
        path.parent.mkdir(parents=True)
        path.write_text("Secret film")
    again = QueueController(context, ToolManager(context), Notifier(lambda: None, lambda path: None))
    assert context.store.jobs() == [] and not partial.parent.exists() and not notes.parent.exists()
    again.shutdown()


def test_a_download_that_ends_on_a_full_drive_is_recorded_once_there_is_room(qapp, queue, context, monkeypatch):
    monkeypatch.setattr(queue_ctrl, "RECORD_AGAIN_MS", 100)
    record, refused, said = context.store.add_history, [], []
    queue.notice.connect(said.append)

    def full(filepath, **fields):
        if len(refused) < 3:
            refused.append(filepath)
            error = sqlite3.OperationalError("database or disk is full")
            error.sqlite_errorcode = sqlite3.SQLITE_FULL
            context.store.on_trouble(error)
            raise error
        return record(filepath, **fields)
    monkeypatch.setattr(context.store, "add_history", full)
    queue.addLinks("https://fake.test/ok", "video")
    assert wait_for(qapp, lambda: states(context) == ["done"])
    assert len(refused) == 3 and [row["filepath"] for row in context.store.history()] == [refused[0]]
    assert queue.busy is False
    assert said.count("The drive with the app's data is full. Free up some space.") == 1
