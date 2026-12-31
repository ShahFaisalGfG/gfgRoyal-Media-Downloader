"""Analyze, library, subscriptions, sign-ins, preferences, and tools controllers."""

import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from gfgmd.controllers import subscriptions_ctrl
from gfgmd.controllers.analyze_ctrl import AnalyzeController, _Read
from gfgmd.controllers.library_ctrl import LibraryController
from gfgmd.controllers.prefs_ctrl import PrefsController
from gfgmd.controllers.queue_ctrl import QueueController
from gfgmd.controllers.signins_ctrl import SignInsController
from gfgmd.controllers.subscriptions_ctrl import SubscriptionsController
from gfgmd.core import analyze as analyze_module
from gfgmd.core import describe as describe_module
from gfgmd.core.archive import archive_path, read_archive_ids
from gfgmd.core.auth import Cookie, format_netscape
from gfgmd.core.options import DownloadOptions
from gfgmd.core.runner import run_to_completion
from gfgmd.core.sources import Source, source_from_url
from gfgmd.core.tools import ToolSet
from gfgmd.services.context import AppContext
from gfgmd.services import recycle as recycle_module
from gfgmd.services.notifier import Notifier
from gfgmd.services.tool_manager import ToolManager
from gfgmd.system import TRASH
from gfgmd.utils.settings import get_default_settings, load_settings, save_settings

TOOLS = ToolSet("FAKE-YT-DLP", "ffmpeg", "ffprobe", "deno")
FUTURE = int(time.time()) + 86400 * 30


@pytest.fixture
def context(tmp_path: Path, monkeypatch) -> AppContext:
    context = AppContext(tmp_path / "local")
    monkeypatch.setattr(context, "tools", lambda: TOOLS)
    settings = get_default_settings()
    settings["downloads"]["folder"] = str(tmp_path / "Downloads")
    settings["notifications"]["enabled"] = False
    save_settings(settings)
    yield context
    context.close()


@pytest.fixture
def paused_queue(qapp, context):
    notifier = Notifier(lambda: None, lambda path: None)
    queue = QueueController(context, ToolManager(context), notifier)
    queue.pauseAll()  # nothing runs: these tests look at what gets queued
    yield queue
    queue.shutdown()


def fake_runner(prefix):
    def run(command, on_line, stop=None, env=None, cwd=None, max_line_bytes=1024 * 1024, feed=b""):
        return run_to_completion(prefix + command[1:], on_line, stop, max_line_bytes=max_line_bytes, feed=feed)
    return run


def wait_for(qapp, condition, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


# ── Analyze ───────────────────────────────────────────────────────────────

def test_analyze_then_queue_a_subset(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    controller = AnalyzeController(context, paused_queue)
    with patch.object(analyze_module, "run_to_completion", fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])):
        controller.analyze("https://www.youtube.com/playlist?list=PLfake")
        assert controller.hasResult and controller.isPlaylist  # a list's choices show while its videos arrive
        assert wait_for(qapp, lambda: controller.ready)
    assert controller.title == "Fake List" and controller.isPlaylist and controller.entries.totalCount == 2
    controller.entries.toggle(1)  # keep only the first video
    assert controller.addToQueue({"kind": "audio", "audio_format": "mp3"})
    job = context.store.jobs()[0]
    options = json.loads(job["options_json"])
    assert (options["kind"], options["items"]) == ("audio", "1")
    assert [item["item_id"] for item in context.store.job_items(job["id"])] == ["aaaaaaaaaaa"]
    assert controller.hasResult is False
    controller.shutdown()


def test_the_videos_picked_from_a_mix_download_by_their_links(qapp, context, paused_queue):
    """YouTube makes a mix up anew at each read, so a place in it may hold another video by then."""
    url = "https://www.youtube.com/watch?v=aaaaaaaaaaa&list=RDaaaaaaaaaaa&start_radio=1"
    picked = [{"id": "bbbbbbbbbbb", "title": "Second", "index": 2, "url": "https://www.youtube.com/watch?v=bbbbbbbbbbb&list=RDx"},
              {"id": "ddddddddddd", "title": "Fourth", "index": 4, "url": "https://www.youtube.com/watch?v=ddddddddddd"}]
    assert paused_queue.addJob(url, {"kind": "video", "items": "2,4"}, picked, "My Mix - Song", "", 0.0)
    job = context.store.jobs()[0]
    assert job["batch"] and job["folder"] == "My Mix - Song" and json.loads(job["options_json"])["items"] == ""
    assert [(item["idx"], item["url"]) for item in context.store.job_items(job["id"])] == [
        (1, "https://www.youtube.com/watch?v=bbbbbbbbbbb"), (2, "https://www.youtube.com/watch?v=ddddddddddd")]


def test_a_download_starts_from_what_download_options_read(qapp, context, paused_queue):
    """The queue uses the details kept from the read, else what the site serves to everyone; signed in, only the first."""
    from gfgmd.core.command import Auth
    from gfgmd.core.sources import source_from_url
    source, link = source_from_url("https://v.redd.it/abc"), "https://v.redd.it/abc"
    asked = []

    class Pages:
        def text(self, url):
            asked.append(url)

        def size(self, url):
            return 0
    paused_queue._pages = Pages()
    assert paused_queue._known_details((link, 0), source, None) is None and len(asked) == 1
    assert paused_queue._known_details((link, 3), source, Auth(cookies_file="c.txt")) is None and len(asked) == 1
    info = {"id": "abc", "formats": [{"format_id": "1"}]}
    context.details.keep((link, 0), info)
    assert paused_queue._known_details((link, 0), source, None) is info and len(asked) == 1


def test_reading_a_video_keeps_its_details_for_the_download(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    controller = AnalyzeController(context, paused_queue)
    with patch.object(analyze_module, "run_to_completion", fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])):
        controller.analyze("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        assert wait_for(qapp, lambda: controller.complete)
    kept = context.details.get((controller.url, 0))
    assert kept is not None and kept["formats"]
    controller.shutdown()


def test_a_list_named_by_link_only_fills_in_its_videos(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    """A list yt-dlp names by link only (Dailymotion's) shows each video's ID, then its own title and
    length as they are read; the list shows its first video's picture and the uploader they share,
    and a video that couldn't be read goes to the queue without a title."""
    controller = AnalyzeController(context, paused_queue)
    runner = fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])
    with (patch.object(analyze_module, "run_to_completion", runner),
          patch.object(describe_module, "run_to_completion", runner)):
        controller.analyze("https://fake.test/untitled")
        assert wait_for(qapp, lambda: controller.ready)
        assert wait_for(qapp, lambda: controller.entries.get(0)["title"] == "Episode x96zaza")
        assert wait_for(qapp, lambda: controller.entries.get(3)["title"] == "Episode alias7")
    rows = [controller.entries.get(row) for row in range(4)]
    assert [row["title"] for row in rows] == ["Episode x96zaza", "Episode x96wx3i", "gone4", "Episode alias7"]
    assert rows[0]["durationText"] and rows[2]["durationText"] == ""
    assert (controller.title, controller.uploader) == ("x7ze26", "Fake TV")
    assert controller.thumbnail == "https://img.fake.test/x96zaza/x240"
    assert controller.addToQueue({"kind": "video"})
    job = context.store.jobs()[0]
    items = {item["item_id"]: item for item in context.store.job_items(job["id"])}
    assert (items["x96wx3i"]["title"], items["gone4"]["title"]) == ("Episode x96wx3i", "")
    assert items["x96wx3i"]["thumbnail"] == "https://img.fake.test/x96wx3i/x240" and items["x96wx3i"]["duration"] > 0
    assert job["thumbnail"] == "https://img.fake.test/x96zaza/x240"
    controller.shutdown()


def test_private_playlist_offers_sign_in_then_reads_again(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    """Signed out, a private playlist offers Sign in; signing in to that site reads the link again."""
    controller = AnalyzeController(context, paused_queue)
    real = fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])
    calls = []

    def runner(command, on_line, stop=None, env=None, cwd=None, max_line_bytes=1024 * 1024):
        calls.append(command)
        if len(calls) == 1:
            on_line("err", "ERROR: [youtube:tab] PLfake: YouTube said: The playlist does not exist.")
            return 1, False
        return real(command, on_line, stop, env, cwd, max_line_bytes)

    with patch.object(analyze_module, "run_to_completion", runner):
        controller.analyze("https://www.youtube.com/playlist?list=PLfake")
        assert wait_for(qapp, lambda: controller.errorAction == "signin")
        assert "Sign in" in controller.error
        controller.signedIn("instagram")  # another site's sign-in changes nothing
        assert len(calls) == 1
        controller.signedIn("youtube")
        assert wait_for(qapp, lambda: controller.ready)
    assert len(calls) == 2 and controller.error == ""
    controller.shutdown()


def counting_runner(prefix, calls, hold=None):
    """fake_runner that notes each command, and waits on `hold` (an Event) before running when given."""
    real = fake_runner(prefix)

    def run(command, on_line, stop=None, env=None, cwd=None, max_line_bytes=1024 * 1024):
        calls.append(command)
        if hold is not None:
            hold.wait(10)
        return real(command, on_line, stop, env, cwd, max_line_bytes)
    return run


def test_a_videos_subtitles_list_the_creators_then_automatic_then_translations(qapp, context, paused_queue,
                                                                             fake_ytdlp, tmp_path):
    controller = AnalyzeController(context, paused_queue)
    with patch.object(analyze_module, "run_to_completion", fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])):
        controller.analyze("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        assert wait_for(qapp, lambda: controller.ready)
    tracks = [(track["code"], track["kind"]) for track in controller.subtitleTracks]
    assert tracks == [("en", "creator"), ("de-DE", "creator"), ("en-orig", "automatic"), ("fr", "translated"),
                      ("ur", "translated")]
    assert controller.subtitleTracks[2]["name"] == "English (automatic)"
    controller.shutdown()


def test_a_link_read_once_opens_again_at_once(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    """Pasting reads ahead; opening Download options then, or again later, reads nothing more."""
    calls: list[list[str]] = []
    controller = AnalyzeController(context, paused_queue)
    runner = counting_runner(fake_ytdlp + ["--paths", str(tmp_path)], calls)
    with patch.object(analyze_module, "run_to_completion", runner):
        controller.prefetch("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        assert controller.title == "" and not controller.busy  # nothing shows until Download options open
        controller.analyze("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        assert wait_for(qapp, lambda: controller.ready) and controller.title == "Clip"
        controller.clear()
        controller.analyze("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        assert controller.ready and controller.title == "Clip"
    assert len(calls) == 1
    controller.shutdown()


def test_a_read_that_ends_after_another_link_opened_only_fills_the_cache(qapp, context, paused_queue, fake_ytdlp,
                                                                          tmp_path):
    hold = threading.Event()
    controller = AnalyzeController(context, paused_queue)
    runner = counting_runner(fake_ytdlp + ["--paths", str(tmp_path)], [], hold)
    with patch.object(analyze_module, "run_to_completion", runner):
        controller.analyze("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        controller.analyze("https://www.youtube.com/playlist?list=PLfake")
        hold.set()
        assert wait_for(qapp, lambda: controller.ready)
        time.sleep(0.5)
        qapp.processEvents()
        assert controller.title == "Fake List" and controller.error == "" and controller.isPlaylist
    controller.shutdown()


def test_the_quick_title_shows_while_the_details_are_read(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    hold = threading.Event()
    asked: list[str] = []

    def oembed(url):
        asked.append(url)
        return {"title": "Quick Clip", "author_name": "Channel", "thumbnail_url": "https://i.ytimg.com/vi/x/hq.jpg"}

    controller = AnalyzeController(context, paused_queue, quick_fetch=oembed)
    runner = counting_runner(fake_ytdlp + ["--paths", str(tmp_path)], [], hold)
    with patch.object(analyze_module, "run_to_completion", runner):
        controller.analyze("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        assert wait_for(qapp, lambda: controller.title == "Quick Clip")
        assert controller.busy and controller.uploader == "Channel" and controller.thumbnail.startswith("https://")
        assert asked[0].startswith("https://www.youtube.com/oembed?") and not controller.ready
        hold.set()
        assert wait_for(qapp, lambda: controller.ready) and controller.title == "Clip"
    controller.shutdown()


def test_a_link_read_in_incognito_is_remembered_nowhere(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    """The Browser page's Incognito reads a page's link without the sign-in Downloads would use for it."""
    signins = SignInsController(context)
    signins.receive_cookies("instagram", [Cookie(".instagram.com", "/", "sessionid", "s", expires=FUTURE)])
    controller, calls, link = AnalyzeController(context, paused_queue), [], "https://www.instagram.com/reel/abc/"
    runner = counting_runner(fake_ytdlp + ["--paths", str(tmp_path)], calls)
    with patch.object(analyze_module, "run_to_completion", runner):
        controller.read_private(link)
        assert wait_for(qapp, lambda: controller.ready)
        assert controller.private and (controller.link, controller.url, controller.title) == ("", "", "Clip")
        controller.addToQueue({"kind": "video"})
        job = context.store.jobs()[0]
        assert job["title"] == "Private download" and "instagram" not in json.dumps(job)
        controller.analyze(link)
        assert wait_for(qapp, lambda: len(calls) == 2 and controller.ready)  # nothing was kept from the first
    assert ["--cookies" in call for call in calls] == [False, True]
    controller.shutdown()
    signins.shutdown()


def _video_page(_url, _body):
    """YouTube's page for a 720p video."""
    def video(height, size):
        return {"mimeType": 'video/mp4; codecs="avc1"', "width": height * 16 // 9, "height": height, "contentLength": str(size)}
    details = {"playabilityStatus": {"status": "OK"},
               "videoDetails": {"videoId": "aaaaaaaaaaa", "title": "Page Clip", "lengthSeconds": "60"},
               "streamingData": {"adaptiveFormats": [video(720, 20 * 1024 * 1024), video(360, 5 * 1024 * 1024)]}}
    return f"<script>var ytInitialPlayerResponse = {json.dumps(details)};</script>"


def test_a_videos_qualities_show_before_yt_dlp_has_read_it(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    hold = threading.Event()
    controller = AnalyzeController(context, paused_queue, youtube_fetch=_video_page)
    runner = counting_runner(fake_ytdlp + ["--paths", str(tmp_path)], [], hold)
    with patch.object(analyze_module, "run_to_completion", runner):
        controller.analyze("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        assert controller.busy and not controller.ready
        assert wait_for(qapp, lambda: controller.ready)
        assert not controller.busy and controller.hasResult and not controller.complete
        assert controller.title == "Page Clip" and controller.subtitleTracks == []
        # Best is the video's own best; limits above it aren't listed.
        assert controller.heightOptions == [{"label": "Best (720p)  •  20.0 MB", "code": 0},
                                            {"label": "360p  •  5.0 MB", "code": 480}]
        hold.set()
        assert wait_for(qapp, lambda: controller.complete)
        assert controller.title == "Clip" and controller.subtitleTracks != []
    controller.shutdown()


def test_a_video_downloads_before_yt_dlp_has_read_it(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    hold = threading.Event()
    controller = AnalyzeController(context, paused_queue, youtube_fetch=_video_page)
    runner = counting_runner(fake_ytdlp + ["--paths", str(tmp_path)], [], hold)
    with patch.object(analyze_module, "run_to_completion", runner):
        controller.analyze("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        assert wait_for(qapp, lambda: controller.ready)
        assert controller.addToQueue({"kind": "video", "max_height": 480})
        job = context.store.jobs()[0]
        assert job["title"] == "Page Clip" and json.loads(job["options_json"])["max_height"] == 480
        assert not controller.hasResult
        hold.set()
        controller.shutdown()


def test_a_playlist_shows_without_waiting_for_yt_dlp(qapp, context, paused_queue):
    def listed(_url, _body):
        lockups = [{"lockupViewModel": {"contentId": f"video{i}", "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
                                        "metadata": {"lockupMetadataViewModel": {"title": {"content": f"Video {i}"}}}}}
                   for i in (1, 2, 3)]
        return json.dumps({"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [{"tabRenderer": {"content": {
            "sectionListRenderer": {"contents": [{"itemSectionRenderer": {"contents": lockups}}]}}}}]}},
            "metadata": {"playlistMetadataRenderer": {"title": "Quick list"}}})

    def never(*_args, **_kwargs):
        raise AssertionError("yt-dlp isn't needed")

    controller = AnalyzeController(context, paused_queue, youtube_fetch=listed)
    with patch.object(analyze_module, "run_to_completion", never):
        controller.analyze("https://www.youtube.com/playlist?list=PLfake")
        assert wait_for(qapp, lambda: controller.ready)
        assert controller.isPlaylist and controller.title == "Quick list" and controller.entries.totalCount == 3
        controller.entries.toggle(0)
        assert controller.addToQueue({"kind": "video"})
    job = context.store.jobs()[0]
    assert json.loads(job["options_json"])["items"] == "2:3"
    assert [item["title"] for item in context.store.job_items(job["id"])] == ["Video 2", "Video 3"]
    controller.shutdown()


def test_a_playlist_youtube_wont_list_is_read_by_yt_dlp(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    controller = AnalyzeController(context, paused_queue, youtube_fetch=lambda _url, _body: "{}")
    with patch.object(analyze_module, "run_to_completion", fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])):
        controller.analyze("https://www.youtube.com/playlist?list=PLfake")
        assert wait_for(qapp, lambda: controller.ready)
    assert controller.title == "Fake List" and controller.entries.totalCount == 2
    controller.shutdown()


def test_a_video_inside_a_playlist_reads_the_video_or_the_list(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    calls: list[list[str]] = []
    controller = AnalyzeController(context, paused_queue)
    link = "https://www.youtube.com/watch?v=aaaaaaaaaaa&list=PLfake"
    runner = counting_runner(fake_ytdlp + ["--paths", str(tmp_path)], calls)
    with patch.object(analyze_module, "run_to_completion", runner):
        controller.analyze(link)
        assert wait_for(qapp, lambda: controller.ready)
        assert (controller.inPlaylist, controller.scope, controller.title) == (True, "video", "Clip")
        assert controller.link == link  # kept as given, for switching to the playlist
        assert "--no-playlist" in calls[-1] and calls[-1][-1] == "https://www.youtube.com/watch?v=aaaaaaaaaaa"
        controller.analyze(link, "playlist")
        assert wait_for(qapp, lambda: controller.ready)
        assert (controller.scope, controller.title, controller.entries.totalCount) == ("playlist", "Fake List", 2)
        assert "--lazy-playlist" in calls[-1]
    controller.shutdown()


def test_reading_a_link_goes_through_the_proxy(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    settings = load_settings()
    settings["network"].update({"proxy": "http://127.0.0.1:8080", "force_ipv4": True})
    save_settings(settings)
    calls: list[list[str]] = []
    controller = AnalyzeController(context, paused_queue)
    runner = counting_runner(fake_ytdlp + ["--paths", str(tmp_path)], calls)
    with patch.object(analyze_module, "run_to_completion", runner):
        controller.analyze("https://www.youtube.com/watch?v=aaaaaaaaaaa")
        assert wait_for(qapp, lambda: controller.ready)
    assert "--force-ipv4" in calls[0] and calls[0][calls[0].index("--proxy") + 1] == "http://127.0.0.1:8080"
    controller.shutdown()


def test_several_links_share_one_set_of_choices(qapp, context, paused_queue):
    controller = AnalyzeController(context, paused_queue)
    controller.showLinks(["https://fake.test/ok", "https://fake.test/flaky"])
    assert (controller.linkCount, controller.title, controller.ready) == (2, "2 links", True)
    assert controller.addToQueue({"kind": "audio", "audio_format": "flac"})
    jobs = context.store.jobs()
    assert [json.loads(job["options_json"])["audio_format"] for job in jobs] == ["flac", "flac"]
    assert controller.linkCount == 0
    controller.shutdown()


def test_a_folder_is_chosen_from_the_one_in_use(qapp, tmp_path):
    from PySide6.QtCore import QUrl
    from gfgmd.controllers.app_ctrl import AppController
    app = AppController()
    assert app.pickerFolder(str(tmp_path)) == QUrl.fromLocalFile(str(tmp_path))
    assert app.pickerFolder(str(tmp_path / "not made" / "yet")) == QUrl.fromLocalFile(str(tmp_path))
    assert app.pickerFolder("") == app.documentsFolder


def test_the_link_box_knows_a_link_by_its_form(qapp):
    """The Download button inside the link box shows for these; nothing is fetched to decide."""
    from gfgmd.controllers.app_ctrl import AppController
    app = AppController()
    assert app.validLink("https://www.youtube.com/watch?v=aaaaaaaaaaa") and app.validLink("youtu.be/aaaaaaaaaaa")
    assert not app.validLink("hello there") and not app.validLink("ftp://example.com/x") and not app.validLink("")


def test_controls_stop_moving_when_the_systems_animations_are_off(qapp):
    """Theme.motion follows the system's animation setting, read again when a window regains focus."""
    from gfgmd.controllers import app_ctrl
    with patch.object(app_ctrl.desktop, "animations_on", return_value=True):
        app = app_ctrl.AppController()
    assert app.animations
    changes = []
    app.animationsChanged.connect(lambda: changes.append(app.animations))
    with patch.object(app_ctrl.desktop, "animations_on", return_value=False):
        app.detectTheme()
        app.detectTheme()
    assert changes == [False] and not app.animations


def test_analyze_reports_errors(qapp, context, paused_queue):
    controller = AnalyzeController(context, paused_queue)
    controller.analyze("ftp://nope")
    assert "https://" in controller.error
    controller.shutdown()


# ── Library ───────────────────────────────────────────────────────────────

def test_library_filters_and_recycle_bin(qapp, context, tmp_path):
    keep = tmp_path / "keep.mp4"
    keep.write_bytes(b"v")
    # The file's captions go with it; another file's lyrics ("keep.Remix" is its own song) stay.
    (tmp_path / "keep.en.srt").write_text("1", encoding="utf-8")
    (tmp_path / "keep.Remix.mp3").write_bytes(b"a")
    (tmp_path / "keep.Remix.lrc").write_text("[00:01.00]la", encoding="utf-8")
    context.store.add_history(str(keep), title="Lecture one", site="youtube", kind="video")
    context.store.add_history(str(tmp_path / "gone.mp3"), title="Song", site="soundcloud", kind="audio")
    library = LibraryController(context)
    assert library.total == 2
    # The tabs, All first, each with its count under today's search and site.
    assert [tab["label"] for tab in library.categories] == ["All 2", "Videos 1", "Audio 1", "Pictures 0", "Vaults", "Trash 0"]
    assert library.model.get(0)["facts"][0]["text"] in ("MP4", "MP3")
    library.setFilters("lecture", "", "")
    assert [tab["label"] for tab in library.categories] == ["All 1", "Videos 1", "Audio 0", "Pictures 0", "Vaults", "Trash 0"]
    assert library.total == 1 and library.model.get(0)["format"] == "MP4"
    with patch.object(recycle_module, "to_recycle_bin", return_value=True) as recycle:
        library.setFilters("", "", "")
        lecture = next(library.model.get(i) for i in range(library.model.count) if library.model.get(i)["title"] == "Lecture one")
        library.deleteFiles([lecture["historyId"]])
    recycle.assert_called_once_with([str(keep), str(tmp_path / "keep.en.srt")])
    assert library.total == 1


def test_library_keeps_a_file_that_could_not_be_moved(qapp, context, tmp_path):
    """The players let go first; a file still held elsewhere stays listed and the notice names it."""
    first, second = tmp_path / "first.mp4", tmp_path / "second.mp4"
    ids = []
    for path in (first, second):
        path.write_bytes(b"v")
        ids.append(context.store.add_history(str(path), title=path.stem, kind="video", site="youtube"))
    released: list[list[str]] = []
    library = LibraryController(context, release_files=released.append)
    notices: list[str] = []
    library.notice.connect(notices.append)

    def held_second(paths: list[str]) -> bool:
        if str(second) in paths:
            return False
        for path in paths:
            Path(path).unlink()
        return True

    with patch.object(recycle_module, "to_recycle_bin", side_effect=held_second):
        library.deleteFiles(ids)
    assert released == [[str(first), str(second)]]
    assert not first.exists() and second.exists()
    assert [record["filepath"] for record in context.store.history()] == [str(second)]
    assert notices == ["Couldn't move \"second.mp4\" to the " + TRASH + ". Close it in other programs and try again."]


def test_library_recycle_bin_removes_the_folders_it_empties(qapp, context, tmp_path):
    """A channel tab's last file takes its folder, and the channel's once its other tab goes; a file
    saved before its download folder was recorded finds today's; the download folder, and a folder
    outside every download folder, stay."""
    root = context.download_root("video")
    videos, shorts = root / "Channel" / "Videos", root / "Channel" / "Shorts"
    elsewhere = tmp_path / "Elsewhere" / "List"
    ids = {}
    for folder, name, recorded in ((videos, "A", str(root)), (shorts, "B", ""), (elsewhere, "C", "")):
        folder.mkdir(parents=True)
        path = folder / f"{name}.mp4"
        path.write_bytes(b"v")
        (folder / f"{name}.en.srt").write_text("1")
        ids[name] = context.store.add_history(str(path), title=name, kind="video", site="youtube",
                                              group_key=str(folder).casefold(), group_title=name, output_root=recorded)
    library = LibraryController(context)

    def moved_out(paths: list[str]) -> bool:
        for path in paths:
            Path(path).unlink()
        return True

    with patch.object(recycle_module, "to_recycle_bin", side_effect=moved_out):
        library.deleteFiles([ids["A"]])
        assert not videos.exists() and shorts.is_dir()  # the channel still holds its Shorts
        library.deleteFiles([ids["B"], ids["C"]])
    assert not (root / "Channel").exists() and root.is_dir()
    assert elsewhere.is_dir() and not any(elsewhere.iterdir()) and library.total == 0


def test_library_groups_a_playlists_files_in_order(qapp, context):
    """A playlist's folder is one row that opens into its files in the playlist's order; singles stand alone."""
    root = context.download_root("video")
    folder = root / "Road Trip"
    folder.mkdir(parents=True)
    paths = []
    for position, name in ((2, "Second"), (1, "First"), (3, "Third")):
        path = folder / f"{name}.mp4"
        path.write_bytes(b"v")
        paths.append(path)
        context.store.add_history(str(path), title=name, kind="video", site="youtube", position=position,
                                  group_key=str(folder).casefold(), group_title="Road Trip", finished=100.0 + position)
    single = root / "Talk.mp4"
    single.write_bytes(b"v")
    context.store.add_history(str(single), title="Talk", kind="video", site="youtube", group_key="", finished=50.0)
    library = LibraryController(context)
    rows = [library.model.get(i) for i in range(library.model.count)]
    assert [(row["rowType"], row["title"]) for row in rows] == [("group", "Road Trip"), ("file", "Talk")]
    assert rows[0]["countText"] == "3 videos" and rows[0]["fileCount"] == 3 and library.total == 4
    key = rows[0]["groupKey"]
    library.setExpanded(key, True)
    rows = [library.model.get(i) for i in range(library.model.count)]
    assert [(row["title"], row["number"], row["inGroup"]) for row in rows] == [
        ("Road Trip", 0, False), ("First", 1, True), ("Second", 2, True), ("Third", 3, True), ("Talk", 0, False)]
    assert library.groupPaths(key) == [str(folder / "First.mp4"), str(folder / "Second.mp4"), str(folder / "Third.mp4")]
    assert len(library.groupIds(key)) == 3
    # A search lists the group's matching files, open.
    library.setExpanded(key, False)
    library.setFilters("third", "", "")
    rows = [library.model.get(i) for i in range(library.model.count)]
    assert [(row["rowType"], row["title"]) for row in rows] == [("group", "Road Trip"), ("file", "Third")]


def test_the_trash_lists_what_is_gone_and_forgets_it_on_request(qapp, context):
    """Files that are gone, and only those, with their links once each by kind; a private one's name isn't shown."""
    store = context.store
    ids = [store.add_history(f"C:/x/{name}.mp3", kind=kind, title=name, url=url, thumbnail="", size=5, duration=60.0)
           for name, kind, url in (("a", "audio", "https://fake.test/a"), ("b", "audio", "https://fake.test/a"),
                                   ("c", "video", "https://fake.test/c"), ("d", "video", ""), ("e", "video", "https://fake.test/e"))]
    store.set_missing(ids[:4], True)
    library = LibraryController(context)
    assert {tab["code"]: tab["label"] for tab in library.categories}["trash"] == "Trash 3" and library.total == 1
    library.setFilters("", "trash", "")
    assert sorted(library.allIds()) == ids[:3] and library.model.get(0)["facts"]
    assert library.linksOf(ids[:4]) == {"audio": ["https://fake.test/a"], "video": ["https://fake.test/c"]}
    told = []
    library.trashChanged.connect(lambda: told.append(True))
    library.removeFromTrash(ids[:2])
    assert library.allIds() == [ids[2]] and told == [True] and store.history_record(ids[4]) is not None


def test_library_works_out_the_groups_of_older_files(qapp, context):
    """Files saved before groups (or by 1.0.0) are grouped by their folder under the download folder."""
    root = context.download_root("video")
    channel = root / "Some Channel" / "Videos"
    channel.mkdir(parents=True)
    clip, loose = channel / "Clip.mp4", root / "Loose.mp4"
    for path in (clip, loose):
        path.write_bytes(b"v")
    clip_id = context.store.add_history(str(clip), title="Clip", kind="video")
    loose_id = context.store.add_history(str(loose), title="Loose", kind="video")
    assert context.store.history_record(clip_id)["group_key"] is None
    LibraryController(context)
    assert context.store.history_record(clip_id)["group_title"] == "Some Channel · Videos"
    assert context.store.history_record(loose_id)["group_key"] == ""


def test_library_select_all_and_play_the_selection(qapp, context, tmp_path):
    """Select all takes every file the filters show; Play takes the picked files still there, newest first."""
    older, newer, gone = tmp_path / "older.mp3", tmp_path / "newer.mp4", tmp_path / "gone.mp3"
    older.write_bytes(b"a")
    newer.write_bytes(b"v")
    ids = [context.store.add_history(str(older), title="Older", kind="audio", finished=100.0),
           context.store.add_history(str(newer), title="Newer", kind="video", finished=200.0),
           context.store.add_history(str(gone), title="Gone", kind="audio", finished=300.0)]
    library = LibraryController(context)
    assert sorted(library.allIds()) == sorted(ids)
    library.setFilters("", "audio", "")
    assert sorted(library.allIds()) == sorted([ids[0], ids[2]])
    assert library.pathsOf(ids) == [str(newer), str(older)]


# ── Subscriptions ─────────────────────────────────────────────────────────

def test_subscription_starts_from_new_uploads_then_queues_them(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    subs = SubscriptionsController(context, paused_queue, Notifier(lambda: None, lambda p: None))
    url = "https://www.youtube.com/@fake/videos"
    with patch.object(subscriptions_ctrl, "run_to_completion", fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])):
        assert subs.add(url, {}, 6, False, True)
        assert wait_for(qapp, lambda: subs.model.count == 1 and "Watching" in subs.model.get(0)["resultText"])
        source = source_from_url(url)
        archive = archive_path(Path(load_settings()["downloads"]["folder"]), source,
                               DownloadOptions.from_dict(json.loads(context.store.subscriptions()[0]["options_json"])).profile)
        assert read_archive_ids(archive) == {"nnnnnnnnnn3", "nnnnnnnnnn1", "ooooooooooo"}
        assert context.store.jobs() == []  # existing uploads were only recorded
        # A later check finds nothing new until a new upload appears.
        archive.write_text("youtube nnnnnnnnnn1\nyoutube ooooooooooo\n", encoding="utf-8")
        sub_id = context.store.subscriptions()[0]["id"]
        subs.checkNow(sub_id)
        assert wait_for(qapp, lambda: context.store.jobs() != [])
    urls = sorted(job["url"] for job in context.store.jobs())
    assert urls == ["https://www.youtube.com/watch?v=nnnnnnnnnn3"]
    assert context.store.seen(sub_id) == {"nnnnnnnnnn2": "skipped", "nnnnnnnnnn3": "queued"}
    subs.shutdown()


def test_a_playlist_subscription_reads_the_whole_list(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    """Its first videos downloaded before, a playlist still learns its name, and a video at its end
    (where new ones are added) is found: playlists are read whole, not stopped at a known video."""
    from gfgmd.controllers.queue_ctrl import base_options
    subs = SubscriptionsController(context, paused_queue, Notifier(lambda: None, lambda p: None))
    url = "https://www.youtube.com/playlist?list=PLfake"
    source = source_from_url(url)
    archive = archive_path(Path(load_settings()["downloads"]["folder"]), source, base_options(load_settings()).profile)
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_text("youtube nnnnnnnnnn3\nyoutube nnnnnnnnnn1\n", encoding="utf-8")
    with patch.object(subscriptions_ctrl, "run_to_completion", fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])):
        assert subs.add(url, {}, 6, False, True)
        assert wait_for(qapp, lambda: subs.model.count == 1 and "Watching" in subs.model.get(0)["resultText"])
        assert subs.model.get(0)["title"] == "Fake Channel - Videos"  # its own name, not its link
        archive.write_text("youtube nnnnnnnnnn3\nyoutube nnnnnnnnnn1\n", encoding="utf-8")  # "ooooooooooo" is new
        subs.checkNow(context.store.subscriptions()[0]["id"])
        assert wait_for(qapp, lambda: context.store.jobs() != [])
    job = context.store.jobs()[0]
    assert job["url"] == "https://www.youtube.com/watch?v=ooooooooooo" and job["folder"] == "Fake Channel - Videos"
    subs.shutdown()


def test_importing_twice_keeps_existing_subscriptions_as_they_are(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    """A second import doesn't count a watched channel again or start it over (which would mark its new
    uploads as downloaded)."""
    subs = SubscriptionsController(context, paused_queue, Notifier(lambda: None, lambda p: None))
    notices = []
    subs.notice.connect(notices.append)
    takeout = "Channel Id,Channel Url,Channel Title\nUCfake,http://www.youtube.com/channel/UCfake,Fake\n"
    with patch.object(subscriptions_ctrl, "run_to_completion", fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])):
        assert subs.importTakeout(takeout) == 1
        assert wait_for(qapp, lambda: subs.model.count == 1 and "Watching" in subs.model.get(0)["resultText"])
        assert subs.importTakeout(takeout) == 0
    assert notices[-1] == "Subscribed to 0 channels. 1 was already in your list."
    assert len(context.store.subscriptions()) == 1
    subs.shutdown()


def test_subscription_rejects_single_videos(qapp, context, paused_queue):
    subs = SubscriptionsController(context, paused_queue, Notifier(lambda: None, lambda p: None))
    notices = []
    subs.notice.connect(notices.append)
    assert subs.add("https://youtu.be/jNQXAC9IVRw", {}, 6, False, True) is False
    assert "channel or a playlist" in notices[0]
    exported = json.loads(subs.exportJson())
    assert exported["subscriptions"] == []
    assert subs.importJson("not json") == 0
    subs.shutdown()


def test_subscribe_says_why_a_link_cant_be_used(qapp, context, paused_queue, fake_ytdlp, tmp_path):
    """Not a link, a single video, or one already watched: each is named before anything is added."""
    subs = SubscriptionsController(context, paused_queue, Notifier(lambda: None, lambda p: None))
    assert "https://" in subs.linkProblem("not-a-link")
    assert "not a single video" in subs.linkProblem("https://www.youtube.com/watch?v=jNQXAC9IVRw")
    assert subs.linkProblem("www.youtube.com/@fake/videos") == ""  # typed without https:// is fine
    with patch.object(subscriptions_ctrl, "run_to_completion", fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])):
        assert subs.add("https://www.youtube.com/@fake/videos", {}, 6, False, True)
        assert wait_for(qapp, lambda: subs.model.count == 1)
    assert subs.linkProblem("https://www.youtube.com/@fake/videos") == "You're already subscribed to this."
    subs.shutdown()  # its check thread must not outlive it and signal a deleted controller later


# ── Sign-ins ──────────────────────────────────────────────────────────────

def youtube_cookies() -> list[Cookie]:
    return [Cookie(".youtube.com", "/", "SAPISID", "s", expires=FUTURE), Cookie(".example.com", "/", "x", "y")]


def fake_check(code: int, error: str = ""):
    """A stand-in for the sign-in check's yt-dlp run: exits with `code` after printing `error`."""
    calls = []

    def run(command, on_line, stop):
        calls.append(command)
        if error:
            on_line("err", f"ERROR: {error}")
        return code, False
    run.calls = calls
    return run


def test_sign_in_from_file_and_sign_out(qapp, context, tmp_path):
    check = fake_check(0)
    signins = SignInsController(context, runner=check)
    signed = []
    signins.signedIn.connect(signed.append)
    offered = []
    signins.offerDeleteOriginal.connect(offered.append)
    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text(format_netscape(youtube_cookies()), encoding="utf-8")
    signins.importFile("youtube", str(cookie_file))
    account = context.store.account_for_site("youtube")
    assert account is not None and account["method"] == "file"
    # A YouTube sign-in is checked first by opening Watch later with the new cookies.
    assert wait_for(qapp, lambda: signed == ["youtube"])
    assert check.calls and check.calls[0][-1] == "https://www.youtube.com/playlist?list=WL"
    assert "--cookies" in check.calls[0]
    assert [c.name for c in context.vault.load(account["id"])] == ["SAPISID"]
    assert offered == [str(cookie_file)]
    row = next(signins.model.get(i) for i in range(signins.model.count) if signins.model.get(i)["siteKey"] == "youtube")
    assert row["status"] == "ok"
    signins.signOut("youtube")
    assert context.store.account_for_site("youtube") is None and not context.vault.exists(account["id"])
    signins.shutdown()


def test_companion_cookies_and_other_sites(qapp, context):
    signins = SignInsController(context)
    notices = []
    signins.notice.connect(notices.append)
    signins.receive_cookies("instagram", [Cookie(".instagram.com", "/", "csrftoken", "x")])
    assert context.store.account_for_site("instagram") is None and "no Instagram sign-in" in notices[-1]
    signins.receive_cookies("instagram", [Cookie(".instagram.com", "/", "sessionid", "x", expires=FUTURE)])
    assert context.store.account_for_site("instagram")["method"] == "extension"
    assert signins.addSite("https://media.example.org/watch/1") == "media.example.org"
    signins.useFirefox("media.example.org", "Work")
    assert context.store.account_for_site("media.example.org")["browser"] == "firefox:Work"
    signins.shutdown()


# ── Tray ──────────────────────────────────────────────────────────────────

def test_closing_to_the_tray_says_so_once(qapp, monkeypatch):
    """The first close to the tray says the app goes on running there; later closes, or with
    notifications off, say nothing."""
    shown: list[str] = []
    notifier = Notifier(lambda: None, lambda path: None)
    monkeypatch.setattr(notifier, "notify", lambda title, body, path="": shown.append(title))
    settings = get_default_settings()
    settings["notifications"]["enabled"] = False
    save_settings(settings)
    notifier.tell_once_in_tray()
    assert shown == [] and not load_settings()["tray"]["told_running"]
    settings["notifications"]["enabled"] = True
    save_settings(settings)
    notifier.tell_once_in_tray()
    notifier.tell_once_in_tray()
    assert len(shown) == 1 and "still running" in shown[0] and load_settings()["tray"]["told_running"]


# ── Preferences ───────────────────────────────────────────────────────────

def test_preferences_save(qapp, context):
    prefs = PrefsController(context)
    prefs.saveSettings({"downloads.concurrent": 2, "network.proxy": "socks5://127.0.0.1:9050"})
    assert prefs.value("downloads.concurrent") == 2 and load_settings()["network"]["proxy"].startswith("socks5")
    prefs.saveSettings({"downloads.kind": "audio", "downloads.smart_mode": False, "downloads.playlist_links": "video"})
    assert (prefs.value("downloads.kind"), prefs.value("downloads.smart_mode")) == ("audio", False)
    assert [option["code"] for option in prefs.options["playlistLinks"]] == ["ask", "video", "playlist"]
    settings = load_settings()
    settings["downloads"]["playlist_links"] = "playlist"
    save_settings(settings)  # saved elsewhere in the app, as the "video or playlist" answer is
    revision = prefs.revision
    prefs.reload()
    assert prefs.value("downloads.playlist_links") == "playlist" and prefs.revision == revision + 1
    prefs.saveSettings({"downloads.concurrent": 99})  # invalid: dropped on reload
    assert prefs.value("downloads.concurrent") == 0
    prefs.shutdown()


def test_refused_youtube_sign_in_is_marked_for_signing_in_again(qapp, context, tmp_path):
    """When YouTube won't open Watch later with the new cookies, the sign-in isn't trusted."""
    signins = SignInsController(context, runner=fake_check(1, "[youtube:tab] WL: The playlist does not exist."))
    signed, notices = [], []
    signins.signedIn.connect(signed.append)
    signins.notice.connect(notices.append)
    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text(format_netscape(youtube_cookies()), encoding="utf-8")
    signins.importFile("youtube", str(cookie_file))
    assert wait_for(qapp, lambda: any("didn't accept" in notice for notice in notices))
    assert signed == [] and context.store.account_for_site("youtube")["status"] == "expired"
    row = next(signins.model.get(i) for i in range(signins.model.count) if signins.model.get(i)["siteKey"] == "youtube")
    assert row["status"] == "expired" and row["library"] == []
    signins.shutdown()


def test_every_row_value_is_a_model_role(context, tmp_path):
    """A value missing from a model's roles never reaches QML, and a delegate requiring it isn't created."""
    from gfgmd.controllers import library_ctrl, queue_rows

    clip = tmp_path / "Clip (720p).mp4"
    clip.write_bytes(b"v")
    context.store.add_history(str(clip), title="Clip", kind="video", site="youtube")
    record = context.store.history()[0]
    assert set(library_ctrl._row(record, "YouTube")) == set(library_ctrl.ROLES)
    assert set(library_ctrl._group_row("k", [record], "YouTube", True)) == set(library_ctrl.ROLES)
    job_id = context.store.add_job("https://youtu.be/x", "playlist", "x", "youtube", {"kind": "video"}, str(tmp_path),
                                   items=[{"id": "a", "title": "A"}, {"id": "b", "title": "B"}])
    job = context.store.job(job_id)
    assert set(queue_rows.job_row(job, "YouTube", "", {}, True, "video")) == set(queue_rows.ROLES)
    item = context.store.job_items(job_id)[0]
    assert set(queue_rows.entry_row(job, item, 1, "video", "", None)) == set(queue_rows.ROLES)


# ── Download options: pictures ────────────────────────────────────────────

PICTURE_TOOLS = ToolSet("FAKE-YT-DLP", "ffmpeg", "ffprobe", "deno", gallery_dl="FAKE-GALLERY-DL")


def reading_pictures(fake_gallerydl):
    """list_pictures with the fake gallery-dl in place of the real one."""
    from gfgmd.controllers import analyze_ctrl
    from gfgmd.core.gallery import list_pictures
    runner = fake_runner(fake_gallerydl)
    return patch.object(analyze_ctrl, "list_pictures",
                        lambda spec, tools, stop=None: list_pictures(spec, tools, runner=runner, stop=stop))


def test_a_picture_link_lists_its_pictures_and_queues_them(qapp, context, paused_queue, fake_gallerydl, monkeypatch):
    monkeypatch.setattr(context, "tools", lambda: PICTURE_TOOLS)
    controller = AnalyzeController(context, paused_queue)
    with reading_pictures(fake_gallerydl):
        controller.analyze("https://imgur.com/a/album1")
        assert wait_for(qapp, lambda: controller.ready)
    assert controller.photos and not controller.isPlaylist and not controller.postPictures
    assert controller.details == "3 pictures" and controller.title == "Imgur album1"
    assert [picture["preview"] for picture in controller.pictures] == [
        "https://i.fake.test/album_01.jpg", "https://i.fake.test/album_02.png", "https://i.fake.test/album_03.gif"]
    assert controller.thumbnail == "https://i.fake.test/album_01.jpg"
    assert controller.addToQueue({"kind": "video", "max_height": 1080})
    job = context.store.jobs()[0]
    assert json.loads(job["options_json"])["kind"] == "photo" and job["title"] == "Imgur album1"
    controller.shutdown()


def test_a_post_without_a_video_lists_its_pictures(qapp, context, paused_queue, fake_ytdlp, fake_gallerydl,
                                                   tmp_path, monkeypatch):
    """yt-dlp finds no video in the post, so gallery-dl lists its pictures instead of an error."""
    monkeypatch.setattr(context, "tools", lambda: PICTURE_TOOLS)
    controller = AnalyzeController(context, paused_queue)
    with (patch.object(analyze_module, "run_to_completion", fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])),
          reading_pictures(fake_gallerydl)):
        controller.analyze("https://x.com/pictures/status/2")
        assert wait_for(qapp, lambda: controller.ready or controller.error)
    assert controller.error == "" and controller.photos and controller.details == "4 pictures"
    controller.shutdown()


def test_a_post_offers_to_save_its_pictures(qapp, context, paused_queue, fake_ytdlp, tmp_path, monkeypatch):
    controller = AnalyzeController(context, paused_queue)
    with patch.object(analyze_module, "run_to_completion", fake_runner(fake_ytdlp + ["--paths", str(tmp_path)])):
        controller.analyze("https://x.com/mixed/status/1")
        assert wait_for(qapp, lambda: controller.ready)
    assert controller.postPictures and not controller.photos
    assert controller.addToQueue({"kind": "video", "save_photos": False})
    assert json.loads(context.store.jobs()[0]["options_json"])["save_photos"] is False
    controller.shutdown()


def test_a_picture_link_without_gallery_dl_says_so(qapp, context, paused_queue):
    controller = AnalyzeController(context, paused_queue)
    controller.analyze("https://imgur.com/a/album1")
    assert wait_for(qapp, lambda: controller.error != "")
    assert controller.error.startswith("Saving pictures needs gallery-dl") and controller.errorAction == "repair_tools"
    controller.shutdown()

# ── Download options: Spotify ─────────────────────────────────────────────

def test_a_spotify_album_lists_its_songs_and_queues_the_picked_ones(qapp, context, paused_queue):
    from tests.core.test_spotify import ALBUM_ID, album_page
    from gfgmd.controllers import analyze_ctrl
    from gfgmd.core.spotify import read_page
    controller = AnalyzeController(context, paused_queue)
    with patch.object(analyze_ctrl, "read_page", lambda url: read_page(url, page=lambda _: album_page("A", "B", "C"))):
        controller.analyze(f"https://open.spotify.com/album/{ALBUM_ID}")
        assert wait_for(qapp, lambda: controller.ready)
    assert controller.songsOnly and controller.isPlaylist and controller.details == "3 songs"
    assert controller.listNote == "" and controller.entries.totalCount == 3
    controller.entries.toggle(1)  # leave out the second song
    assert controller.addToQueue({"kind": "video", "max_height": 1080})
    job = context.store.jobs()[0]
    options = json.loads(job["options_json"])
    assert (options["kind"], options["items"]) == ("audio", "1,3")
    assert context.store.job_items(job["id"]) == []  # the songs are listed as each is found on YouTube
    controller.shutdown()


def test_subscriptions_leave_spotify_and_picture_sites_out(qapp, context, paused_queue):
    subs = SubscriptionsController(context, paused_queue, Notifier(lambda: None, lambda p: None))
    for link in ("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M", "https://imgur.com/a/album1"):
        assert "can't be followed" in subs.linkProblem(link)
        assert subs.add(link, {}, 24, False, True) is False
    assert context.store.subscriptions() == []


# ── Videos from the Browser page ──────────────────────────────────────────

def test_a_video_of_unknown_quality_offers_only_its_best(qapp, context, paused_queue):
    controller = AnalyzeController(context, paused_queue)
    assert len(controller.heightOptions) > 1
    controller.show_page_video({"id": "a1b2c3d4e5", "title": "Film", "formats": [
        {"format_id": "file", "url": "https://cdn.fake.test/v.mp4", "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a"}]},
        "https://fake.test/watch/7", False)
    assert [option["code"] for option in controller.heightOptions] == [0]


def test_a_pages_video_opens_download_options_with_its_qualities(qapp, context, paused_queue):
    info = {"id": "a1b2c3d4e5", "title": "Film", "duration": 24, "thumbnail": "https://fake.test/still.jpg",
            "formats": [{"format_id": str(height), "url": "https://cdn.fake.test/v", "vcodec": "avc1", "acodec": "mp4a",
                         "height": height, "width": height * 16 // 9} for height in (720, 1080)]}
    controller = AnalyzeController(context, paused_queue)
    controller.show_page_video(info, "https://fake.test/watch/7", False)
    assert controller.ready and controller.complete and not controller.suggestsBrowser
    assert (controller.title, controller.url, controller.thumbnail) == ("Film", "https://fake.test/watch/7", info["thumbnail"])
    assert [option["code"] for option in controller.heightOptions] == [0, 720]
    assert controller.addToQueue({"kind": "video", "max_height": 720}) and not controller.hasResult
    assert context.store.jobs()[0]["origin"] == "page"
    controller.show_page_video(info, "https://fake.test/watch/7", True)
    assert (controller.private, controller.url, controller.link, controller.thumbnail) == (True, "", "", "")
    assert controller.siteLabel == "Incognito" and controller.addToQueue({"kind": "video"})
    assert [job["origin"] for job in context.store.jobs()] == ["page", "private"]
    controller.shutdown()


@pytest.mark.parametrize(("site", "heights", "limit", "error", "offered"), [
    ("videos.test", [480], 0, "", True), ("videos.test", [720], 0, "", False), ("videos.test", [720], 1080, "", True),
    ("vimeo", [480], 0, "", False), ("vimeo", [480], 1080, "", True), ("youtube", [480], 1080, "", False),
    ("videos.test", [], 0, "unsupported", True), ("videos.test", [], 0, "network", False),
    ("videos.test", [], 0, "", True), ("vimeo", [], 0, "", False),
])
def test_open_in_browser_is_offered_when_the_link_gave_too_little(qapp, context, paused_queue, site, heights, limit,
                                                                   error, offered):
    settings = load_settings()
    settings["formats"]["max_height"] = limit
    save_settings(settings)
    controller = AnalyzeController(context, paused_queue)
    result = None if error else analyze_module.Analysis("video", "Film", "generic", "", heights=heights)
    controller._current = _Read("https://videos.test/1", Source("page", "x", site), ("", 0), False,
                                finished_at=1.0, result=result, error=error, error_key=error)
    assert controller.suggestsBrowser is offered
    controller._current.url = "https://videos.test/film.mp4"
    assert result is None or heights or not controller.suggestsBrowser  # a file's own link has no page to open
    controller.shutdown()
