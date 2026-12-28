"""The download tools: what the window says about installs, update checks, and missing programs."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from gfgmd.controllers import tools_ctrl
from gfgmd.controllers.tools_ctrl import ToolsController
from gfgmd.core.tool_install import ToolDownloadError, ToolInstallCancelled, ToolStartError, ToolVerifyError, packages
from gfgmd.core.tools import ToolsMissing
from gfgmd.services import tool_manager
from gfgmd.services.tool_manager import ToolManager


class FakeManager:
    """Stands in for ToolManager: reports missing programs, and installs or fails as told."""

    def __init__(self, missing: tuple[str, ...] = (), failure: BaseException | None = None,
                 check_failure: BaseException | None = None, extras: tuple[str, ...] = (),
                 extras_fail: tuple[str, ...] = (), unreached: tuple[str, ...] = ()) -> None:
        self._missing = list(missing)
        self._extras = list(extras)
        self.extras_fail = extras_fail
        self.unreached = list(unreached)
        self.asked: list[list[str]] = []
        self.failure = failure
        self.check_failure = check_failure
        self.tools_root = Path(".")
        self.is_metered = False
        self.checks = 0

    def hold_updates(self) -> bool:
        return self.is_metered

    def missing(self) -> list[str]:
        return list(self._missing)

    def missing_extras(self) -> list[str]:
        return list(self._extras)

    def status(self) -> list[dict]:
        return []

    def install(self, names, progress, cancel) -> list[str]:
        self.asked.append(list(names))
        progress("Deno: Downloading", 5, 10)
        if self.failure is not None:
            raise self.failure
        self._missing = []
        self._extras = [name for name in self._extras if name in self.extras_fail]
        return [name for name in names if name not in self.extras_fail] or ["deno"]

    def check_updates(self) -> list[str]:
        self.checks += 1
        if self.check_failure is not None:
            raise self.check_failure
        return ["yt-dlp", "ffmpeg"]


def settle(qapp, controller: ToolsController, timeout: float = 10.0) -> None:
    """Let the background task finish and its result reach the controller."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if not controller.busy and controller._runner.active == 0:
            return
        time.sleep(0.01)
    raise AssertionError("the tools task didn't finish")


@pytest.fixture
def make(qapp):
    made: list[ToolsController] = []

    def build(manager: FakeManager) -> tuple[ToolsController, list[str]]:
        controller = ToolsController(manager)  # type: ignore[arg-type]
        notices: list[str] = []
        controller.notice.connect(notices.append)
        made.append(controller)
        return controller, notices

    yield build
    for controller in made:
        controller.shutdown()


@pytest.mark.parametrize("failure, text", [
    (ToolDownloadError("https://github.com/x/SUMS answered HTTP 403"), tools_ctrl.INSTALL_OFFLINE),
    (ToolVerifyError("The download doesn't match its published checksum, so it was deleted"),
     tools_ctrl.INSTALL_UNSAFE),
    (ToolStartError("deno.exe from Deno didn't run on this PC", "Deno"),
     "Deno didn't start on this PC. Your antivirus may have blocked it."),
    (PermissionError(13, "Access is denied", r"C:\tools\.staging\deno"), tools_ctrl.INSTALL_SAVE),
    (RuntimeError("a bug"), tools_ctrl.INSTALL_FAILED),
])
def test_a_failed_install_says_what_to_do_not_what_broke(qapp, make, failure, text):
    controller, notices = make(FakeManager(missing=("deno",), failure=failure))
    controller.installMissing()
    settle(qapp, controller)
    assert controller.stage == text and notices == [text]
    assert str(failure) not in text


def test_an_install_the_closing_app_stops_needs_no_toast(qapp, make):
    controller, notices = make(FakeManager(missing=("deno",), failure=ToolInstallCancelled("Download cancelled")))
    controller.installMissing()
    settle(qapp, controller)
    assert controller.stage == tools_ctrl.INSTALL_STOPPED and notices == []


def test_a_finished_install_says_the_tools_are_ready(qapp, make):
    controller, notices = make(FakeManager(missing=("deno",)))
    ready: list[bool] = []
    controller.toolsReady.connect(lambda: ready.append(True))
    controller.installMissing()
    settle(qapp, controller)
    assert controller.stage == "The download tools are ready." and ready == [True] and notices == []


def test_an_update_check_that_cant_connect_says_so(qapp, make):
    controller, _notices = make(FakeManager(check_failure=ToolDownloadError("Couldn't reach GitHub: [Errno 11001]")))
    controller.checkUpdates()
    settle(qapp, controller)
    assert controller.stage == tools_ctrl.CHECK_OFFLINE


def test_an_update_check_names_the_programs(qapp, make):
    controller, _notices = make(FakeManager())
    controller.checkUpdates()
    settle(qapp, controller)
    assert controller.stage == "New versions are available: yt-dlp, FFmpeg. Click Update tools."


def test_one_button_checks_then_updates_only_what_is_newer(qapp, make):
    """Preferences > Tools: Download tools while anything is missing, Check for updates otherwise, and
    Update tools once a check found newer versions, which installs only those."""
    missing, _ = make(FakeManager(extras=("spotdl",)))
    assert (missing.actionText, missing.actionPrimary) == ("Download tools", True)
    manager = FakeManager()
    controller, _ = make(manager)
    assert (controller.actionText, controller.actionIcon, controller.actionPrimary) == ("Check for updates", "sync", False)
    controller.act()
    assert (controller.actionText, controller.actionEnabled) == ("Checking...", False)
    settle(qapp, controller)
    assert (controller.actionText, controller.actionPrimary) == ("Update tools", True) and manager.checks == 1
    controller.act()
    settle(qapp, controller)
    assert manager.asked == [["yt-dlp", "ffmpeg"]] and controller.actionText == "Check for updates"


def test_partly_missing_tools_are_told_apart_from_a_first_run(qapp, make):
    first_run, _ = make(FakeManager(missing=("yt-dlp", "ffmpeg", "ffprobe", "deno")))
    assert not first_run.ready and not first_run.partlyMissing
    damaged, _ = make(FakeManager(missing=("ffprobe",)))
    assert not damaged.ready and damaged.partlyMissing


def test_a_first_run_gets_the_extras_too_and_a_failed_extra_leaves_the_app_ready(qapp, make):
    """gallery-dl and spotDL come with the first download; one that fails is named, and downloads still work."""
    manager = FakeManager(missing=("yt-dlp", "deno"), extras=("gallery-dl", "spotdl"), extras_fail=("spotdl",))
    controller, notices = make(manager)
    assert "gallery-dl (saving pictures from posts) and spotDL" in controller.extrasNote
    controller.installMissing()
    settle(qapp, controller)
    assert manager.asked == [["yt-dlp", "deno", "gallery-dl", "spotdl"]]
    failed = "spotDL (reading long Spotify playlists) couldn't be installed. Click Download tools to try again."
    assert controller.stage == "The download tools are ready. " + failed and notices == [failed]
    assert controller.ready and controller.extrasNote.startswith("spotDL (reading long Spotify playlists) is not installed")


def test_a_missing_extra_alone_is_installed_on_its_own(qapp, make):
    manager = FakeManager(extras=("gallery-dl",))
    controller, _notices = make(manager)
    assert controller.ready
    controller.installMissing()
    settle(qapp, controller)
    assert manager.asked == [["gallery-dl"]] and controller.extrasNote == ""


@pytest.fixture
def automatic(make, monkeypatch):
    """A controller that downloads what is missing on its own, as in the running app."""
    monkeypatch.setattr(tools_ctrl.sys, "platform", "win32")
    monkeypatch.setattr(tools_ctrl.QNetworkInformation, "loadDefaultBackend", lambda: False)

    def build(manager: FakeManager) -> tuple[ToolsController, list[str]]:
        controller, notices = make(manager)
        controller.start()
        return controller, notices

    return build


def test_missing_tools_download_without_being_asked(qapp, automatic):
    manager = FakeManager(missing=("yt-dlp", "deno"), extras=("spotdl",))
    controller, notices = automatic(manager)
    assert controller.busy and not hasattr(controller, "cancel")
    settle(qapp, controller)
    assert manager.asked == [["yt-dlp", "deno", "spotdl"]] and controller.ready and notices == []
    controller._get_missing()
    assert not controller.busy  # nothing is missing any more


def test_offline_the_tools_are_offered_and_download_once_the_pc_is_back_online(qapp, automatic):
    manager = FakeManager(missing=("deno",), failure=ToolDownloadError("Couldn't reach github.com"))
    controller, notices = automatic(manager)
    settle(qapp, controller)
    assert controller.stage == tools_ctrl.INSTALL_OFFLINE and controller._retry.isActive() and notices == []
    # Later tries show nothing until something arrives.
    manager.failure = None
    online = tools_ctrl.QNetworkInformation.Reachability
    controller._connection_changed(online.Disconnected)
    assert len(manager.asked) == 1
    controller._connection_changed(online.Online)
    assert not controller._retry.isActive()
    settle(qapp, controller)
    assert len(manager.asked) == 2 and controller.ready


def test_a_quiet_try_leaves_the_offer_and_its_button_as_they_are(qapp, make, monkeypatch):
    monkeypatch.setattr(tools_ctrl.sys, "platform", "win32")
    controller, _ = make(FakeManager(missing=("deno",)))
    held = threading.Event()
    monkeypatch.setattr(controller._manager, "install", lambda names, progress, cancel: held.wait(10) and names)
    controller._stage = tools_ctrl.INSTALL_OFFLINE
    controller._install(["deno"], asked=False, quiet=True)
    assert not controller.busy and controller.actionEnabled and controller.stage == tools_ctrl.INSTALL_OFFLINE
    controller.installMissing()  # Download tools shows the try under way
    assert controller.busy
    held.set()
    settle(qapp, controller)


def test_a_blocked_tool_says_why_and_is_tried_again_but_other_sources_are_left_alone(qapp, automatic, monkeypatch):
    blocked, _ = automatic(FakeManager(missing=("deno",), failure=ToolStartError("didn't run", "Deno")))
    settle(qapp, blocked)
    assert blocked._retry.isActive() and not blocked.busy and "antivirus" in blocked.stage
    monkeypatch.setattr(tools_ctrl, "load_settings", lambda: {"tools": {"source": "path"}})
    own = FakeManager(missing=("deno",))
    automatic(own)
    assert own.asked == []  # the user keeps the programs somewhere else


@pytest.mark.parametrize("unreached, longest", [(("gallery-dl",), tools_ctrl.LONGEST_RETRY_MS), ((), tools_ctrl.DAILY_MS)])
def test_a_failed_extra_is_tried_again_and_never_offered(qapp, automatic, unreached, longest):
    """Whatever went wrong, the app gets it by itself: Downloads shows progress and asks nothing, and each
    wait is twice as long as the last up to a limit."""
    manager = FakeManager(extras=("gallery-dl",), extras_fail=("gallery-dl",), unreached=unreached)
    controller, notices = automatic(manager)
    assert controller.busy and controller.gettingExtras
    settle(qapp, controller)
    assert controller.ready and controller._retry.isActive() and not controller.gettingExtras and notices == []
    first = controller._retry.interval()
    controller._get_missing(quiet=True)
    settle(qapp, controller)
    assert controller._retry.interval() == 2 * first
    controller._retry_ms = longest
    controller._get_missing(quiet=True)
    settle(qapp, controller)
    assert controller._retry_ms == longest
    manager.extras_fail, manager.unreached = (), []
    controller._get_missing(quiet=True)
    settle(qapp, controller)
    assert not controller._retry.isActive() and controller._retry_ms == tools_ctrl.RETRY_MS and controller.extrasNote == ""


def test_the_download_size_counts_what_is_missing(qapp, make):
    def size(*tools: str) -> str:
        return f"about {sum(package.approx_mb for package in packages() if package.tool in tools):,} MB"

    assert make(FakeManager(extras=("gallery-dl", "spotdl")))[0].downloadSize == size("gallery-dl", "spotdl")
    first_run, _ = make(FakeManager(missing=("yt-dlp", "deno"), extras=("spotdl",)))
    assert first_run.downloadSize == size("yt-dlp", "deno", "spotdl") and not first_run.gettingExtras


def test_ffprobe_is_shown_as_part_of_ffmpeg():
    row = {"version": "n7.1", "path": "C:/tools/x.exe", "canRollBack": False}
    rows = [{**row, "name": "yt-dlp", "label": "yt-dlp", "origin": "managed"},
            {**row, "name": "ffmpeg", "label": "FFmpeg", "origin": "managed"},
            {**row, "name": "ffprobe", "label": "FFmpeg", "origin": "managed"},
            {**row, "name": "deno", "label": "Deno", "origin": "path"}]
    assert [r["name"] for r in tools_ctrl._merge_ffprobe(rows)] == ["yt-dlp", "ffmpeg", "deno"]
    rows[2] = {**rows[2], "origin": "missing", "version": "", "path": ""}
    ffmpeg = next(r for r in tools_ctrl._merge_ffprobe(rows) if r["name"] == "ffmpeg")
    assert ffmpeg["origin"] == "missing" and ffmpeg["version"] == ""


def test_missing_tools_are_described_without_program_names():
    error = ToolsMissing(["yt-dlp", "ffprobe"])
    assert str(error) == "The download tools aren't installed yet." and error.missing == ["yt-dlp", "ffprobe"]


def test_a_failed_extra_doesnt_stop_the_required_tools(tmp_path, monkeypatch):
    """ToolManager logs an extra that fails and installs the rest; a required program's failure stops it."""
    done: list[str] = []

    def fake_install(package, root, progress, cancel, channel="stable"):
        if package.tool in ("gallery-dl", "deno") and package.tool in failing:
            raise ToolDownloadError(f"{package.label} is unreachable")
        done.append(package.tool)
        return {}

    monkeypatch.setattr(tool_manager, "install", fake_install)
    monkeypatch.setattr(tool_manager, "remove_unused", lambda root: None)
    manager = ToolManager(SimpleNamespace(settings=lambda: {}, tools_root=tmp_path))  # type: ignore[arg-type]
    failing = {"gallery-dl"}
    assert manager.install(["yt-dlp", "gallery-dl", "spotdl"], lambda *args: None, threading.Event()) == ["yt-dlp", "spotdl"]
    assert manager.unreached == ["gallery-dl"]
    failing = {"deno"}
    with pytest.raises(ToolDownloadError):
        manager.install(["deno", "gallery-dl"], lambda *args: None, threading.Event())


class TestUpdateCheck:
    @pytest.fixture
    def manager(self, tmp_path, monkeypatch) -> ToolManager:
        monkeypatch.setattr(tool_manager, "managed_tools",
                            lambda root: {"yt-dlp": "a", "ffmpeg": "b", "ffprobe": "c", "deno": "d"})
        return ToolManager(SimpleNamespace(settings=lambda: {}, tools_root=tmp_path))  # type: ignore[arg-type]

    def test_offline_is_an_error_not_up_to_date(self, manager, monkeypatch):
        def offline(package, root):
            raise ToolDownloadError("Couldn't reach GitHub: getaddrinfo failed")

        monkeypatch.setattr(tool_manager, "update_available", offline)
        with pytest.raises(ToolDownloadError):
            manager.check_updates()

    def test_one_reachable_program_is_enough(self, manager, monkeypatch):
        def some(package, root):
            if package.tool == "deno":
                raise ToolDownloadError("Couldn't reach GitHub: timed out")
            return package.tool == "yt-dlp"

        monkeypatch.setattr(tool_manager, "update_available", some)
        assert manager.check_updates() == ["yt-dlp"]


def test_automatic_tool_updates_wait_on_a_metered_connection(qapp, make):
    """Nothing is checked or downloaded on its own while metered; it looks again in half an hour, and
    Update tools still installs at once."""
    manager = FakeManager()
    manager.is_metered = True
    controller, _notices = make(manager)
    controller._auto_update()
    assert manager.checks == 0 and controller.stage == tools_ctrl.METERED_WAIT
    assert controller._daily.interval() == tools_ctrl.METERED_RETRY_MS
    controller.updateAll()
    settle(qapp, controller)
    assert controller.stage == "The download tools are ready."
    manager.is_metered = False
    controller._auto_update()
    settle(qapp, controller)
    assert manager.checks == 1 and controller._daily.interval() == tools_ctrl.DAILY_MS


def test_yt_dlp_waits_for_an_unmetered_connection_after_a_failure(tmp_path, monkeypatch):
    """A download's automatic yt-dlp update skips a metered connection; a forced one goes ahead."""
    asked: list[str] = []
    monkeypatch.setattr(tool_manager, "managed_tools", lambda root: {"yt-dlp": "a"})
    monkeypatch.setattr(tool_manager, "update_available", lambda package, root: asked.append(package.tool) or False)
    metered = ToolManager(SimpleNamespace(settings=lambda: {}, tools_root=tmp_path),  # type: ignore[arg-type]
                          metered=lambda: True)
    assert not metered.update_ytdlp() and asked == []
    assert not metered.update_ytdlp(force=True) and asked == ["yt-dlp"]
    free = ToolManager(SimpleNamespace(settings=lambda: {}, tools_root=tmp_path),  # type: ignore[arg-type]
                       metered=lambda: False)
    assert not free.update_ytdlp() and asked == ["yt-dlp", "yt-dlp"]
    allowed = ToolManager(SimpleNamespace(settings=lambda: {"updates": {"allow_metered": True}},  # type: ignore[arg-type]
                                          tools_root=tmp_path), metered=lambda: True)
    assert metered.hold_updates() and not allowed.hold_updates()
    assert not allowed.update_ytdlp() and asked == ["yt-dlp", "yt-dlp", "yt-dlp"]


def test_managed_versions_come_from_the_manifest_and_others_run(tmp_path, monkeypatch):
    """A finished install's versions show at once: managed copies aren't started again, and a program
    from PATH is; a missing extra doesn't hide the programs that were found."""
    tools_root = tmp_path / "tools"
    for name in ("yt-dlp", "deno"):
        (tools_root / name / "v1").mkdir(parents=True)
        (tools_root / name / "v1" / f"{name}.exe").write_bytes(b"")
    (tools_root / "manifest.json").write_text(
        '{"yt-dlp": {"path": "yt-dlp/v1/yt-dlp.exe", "version": "2026.11.23"},'
        ' "deno": {"path": "deno/v1/deno.exe", "version": "2.9.8", "previous": {"path": "deno/v0/deno.exe"}}}',
        encoding="utf-8")
    ffmpeg = str(tmp_path / "bin" / "ffmpeg.exe")
    monkeypatch.setattr(tool_manager, "path_tools", lambda: {"ffmpeg": ffmpeg})
    started: list[str] = []
    monkeypatch.setattr(tool_manager, "tool_version", lambda name, path: started.append(name) or "n7.1")
    found = {**tool_manager.managed_tools(tools_root), "ffmpeg": ffmpeg}
    manager = ToolManager(SimpleNamespace(settings=lambda: {}, tools_root=tools_root,  # type: ignore[arg-type]
                                          tool_paths=lambda: found))
    rows = {row["name"]: row for row in manager.status()}
    assert started == ["ffmpeg"]
    assert (rows["yt-dlp"]["version"], rows["yt-dlp"]["origin"]) == ("2026.11.23", "managed")
    assert rows["deno"]["canRollBack"] and not rows["yt-dlp"]["canRollBack"]
    assert (rows["ffmpeg"]["version"], rows["ffmpeg"]["origin"]) == ("n7.1", "path")
    assert rows["spotdl"]["origin"] == "missing" and rows["spotdl"]["version"] == ""


def test_tool_versions_read_plainly() -> None:
    from gfgmd.controllers.tools_ctrl import plain_version
    assert plain_version("n7.1-20-g4f1f2d7c09-20241001") == "7.1"
    assert plain_version("N-117690-gb2f3fa6d76-20241001") == "from 1 Oct 2024"
    assert plain_version("2026.10.26") == "2026.10.26" and plain_version("") == ""


def test_downloads_that_fail_together_all_go_on_with_the_one_update(tmp_path, monkeypatch) -> None:
    updating, go_on, installs = threading.Event(), threading.Event(), []
    monkeypatch.setattr(tool_manager, "managed_tools", lambda root: {"yt-dlp": "a"})
    monkeypatch.setattr(tool_manager, "update_available", lambda package, root: True)
    manager = ToolManager(SimpleNamespace(settings=lambda: {}, tools_root=tmp_path),  # type: ignore[arg-type]
                          metered=lambda: False)

    def install(names, _progress, _cancel):
        installs.append(names)
        updating.set()
        go_on.wait(10)
        return names
    monkeypatch.setattr(manager, "install", install)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(manager.update_ytdlp)
        assert updating.wait(10)
        second = pool.submit(manager.update_ytdlp)
        time.sleep(0.1)
        go_on.set()
        assert first.result(10) and second.result(10)
    assert installs == [["yt-dlp"]]
    assert not manager.update_ytdlp()  # one that fails later looks again only after an hour
