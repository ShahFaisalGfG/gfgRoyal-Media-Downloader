"""Setting up the companion extension: which browsers are offered, and what connecting one writes."""

import json
import sys
from pathlib import Path

import pytest

from gfgmd.services import browsers, companion, extension_setup
from gfgmd.services.browsers import Browser
from gfgmd.services.companion import ALLOWED_ORIGINS, APP_RECORD, HOST_NAME
from gfgmd.services.extension_setup import ExtensionError, connect, extension_dir, prepare_files, refresh_files
from gfgmd.system import PROGRAM_ENDING

CHROME = Browser("chrome", "Google Chrome", "chrome.exe")
EDGE = Browser("edge", "Microsoft Edge", "msedge.exe")

if sys.platform == "win32":
    import winreg

    from gfgmd.services import browsers_windows

    TEST_KEY = r"Software\GfgmdExtensionTests"

    def registered(browser: Browser) -> str:
        """The host's manifest as this browser finds it, or ""."""
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, browsers_windows.host_key(browser.key, HOST_NAME)) as key:
                return Path(winreg.QueryValueEx(key, "")[0]).read_text(encoding="utf-8")
        except OSError:
            return ""

    def delete_tree(key: str) -> None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                names = [winreg.EnumKey(handle, index) for index in range(winreg.QueryInfoKey(handle)[0])]
        except FileNotFoundError:
            return
        for name in names:
            delete_tree(rf"{key}\{name}")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)

    @pytest.fixture
    def own_corner(monkeypatch: pytest.MonkeyPatch):
        """A private corner of the registry in place of the browsers' own keys."""
        monkeypatch.setattr(browsers_windows, "_HOSTS", {
            name: key.replace("Software", TEST_KEY, 1) for name, key in browsers_windows._HOSTS.items()})
        yield
        delete_tree(TEST_KEY)
else:
    from gfgmd.services import browsers_linux

    def registered(browser: Browser) -> str:
        """The host's manifest as this browser finds it, or ""."""
        file = Path(browsers_linux.host_file(browser.key, HOST_NAME))
        return file.read_text(encoding="utf-8") if file.exists() else ""

    @pytest.fixture
    def own_corner(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """A settings folder of the test's own in place of the browsers'."""
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, own_corner) -> Path:
    """A built extension, set up only in the test's own place."""
    folder = tmp_path / "built"
    (folder / "icon").mkdir(parents=True)
    (folder / "manifest.json").write_text("{}", encoding="utf-8")
    (folder / "icon" / "16.png").write_bytes(b"icon")
    monkeypatch.setattr(extension_setup, "built_extension", lambda: folder)
    return folder


def test_the_default_browser_comes_first_and_firefox_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(browsers, "installed", lambda: [
        (key, key.title(), f"/browsers/{key}", "firefox" if key == "firefox" else "chromium")
        for key in ("chrome", "edge", "vivaldi", "opera", "operagx", "firefox")])
    monkeypatch.setattr(extension_setup, "default_browser_key", lambda: "opera")
    found = extension_setup.supported_browsers()
    assert [browser.key for browser in found] == ["opera", "chrome", "edge", "vivaldi", "operagx"]


def test_connecting_reaches_only_the_chosen_browser(built: Path) -> None:
    connect(EDGE)
    assert (extension_dir() / "icon" / "16.png").read_bytes() == b"icon"
    manifest = json.loads(registered(EDGE))
    assert manifest["name"] == HOST_NAME and manifest["allowed_origins"] == list(ALLOWED_ORIGINS)
    assert Path(manifest["path"]).is_file()
    assert registered(CHROME) == ""


def test_an_update_replaces_the_extension_only_where_it_was_set_up(built: Path) -> None:
    refresh_files()
    assert not extension_dir().exists()
    connect(EDGE)
    (extension_dir() / "old.js").touch()
    (built / "manifest.json").write_text('{"version": "9"}', encoding="utf-8")
    refresh_files()
    assert "9" in (extension_dir() / "manifest.json").read_text(encoding="utf-8")
    assert not (extension_dir() / "old.js").exists()


def test_a_portable_copy_keeps_the_connector_and_says_which_app_to_start(built: Path, tmp_path: Path,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    app = tmp_path / "portable" / f"gfgRoyal-Media-Downloader_9_portable{PROGRAM_ENDING}"
    inside = tmp_path / "unpacked"
    inside.mkdir()
    (inside / extension_setup._HOST_EXE).write_bytes(b"host")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app))
    monkeypatch.setattr(extension_setup, "resource_path", lambda name: str(inside / name))
    host = Path(json.loads(prepare_files().read_text(encoding="utf-8"))["path"])
    assert host.read_bytes() == b"host" and (host.parent / APP_RECORD).is_file()
    monkeypatch.setattr(sys, "executable", str(host))
    assert companion._app_exe() == str(app)


def test_an_installed_apps_own_connector_is_used(built: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / extension_setup._HOST_EXE).touch()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / f"gfgRoyal-Media-Downloader{PROGRAM_ENDING}"))
    assert json.loads(prepare_files().read_text(encoding="utf-8"))["path"] == str(tmp_path / extension_setup._HOST_EXE)
    monkeypatch.setattr(sys, "executable", str(tmp_path / extension_setup._HOST_EXE))
    assert companion._app_exe() == str(tmp_path / f"gfgRoyal-Media-Downloader{PROGRAM_ENDING}")


def test_a_full_drive_is_told_in_words(built: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full() -> Path:
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(extension_setup, "prepare_files", full)
    with pytest.raises(ExtensionError, match="set up: No space left on device"):
        connect(EDGE)
    assert registered(EDGE) == ""


def test_the_page_opens_in_the_chosen_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[list[str]] = []
    monkeypatch.setattr(extension_setup, "start_program", started.append)
    extension_setup.open_extensions_page(EDGE)
    assert started == [["msedge.exe", "edge://extensions"]]
