# test_system_linux.py - the Linux side: folders, the trash, browsers, starting at sign-in, and finding gfgLock

import json
import os
import sys
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("Linux only", allow_module_level=True)

from gfgmd.services import autostart_linux, browsers_linux, gfglock_linux
from gfgmd.system import linux


@pytest.fixture
def home(monkeypatch, tmp_path) -> Path:
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    return folder


def program(folder: Path, name: str, text: str = "#!/bin/sh\n") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / name
    file.write_text(text)
    file.chmod(0o755)
    return file


def test_the_users_folders_follow_the_desktops_names(home) -> None:
    (home / ".config").mkdir()
    (home / ".config" / "user-dirs.dirs").write_text(
        '# comment\nXDG_VIDEOS_DIR="$HOME/Vid\u00e9os"\nXDG_MUSIC_DIR="$HOME/"\nXDG_PICTURES_DIR="/data/Pics"\n', encoding="utf-8")
    assert linux.known_folder("Videos") == str(home / "Vid\u00e9os")
    assert linux.known_folder("Music") == str(home / "Music")  # a folder that was taken away
    assert linux.known_folder("Pictures") == "/data/Pics"


def test_a_file_goes_to_the_trash_with_its_note(home, tmp_path) -> None:
    for text in ("one", "two"):
        source = tmp_path / "A clip 50%.mp4"
        source.write_text(text)
        linux.to_trash([str(source)])
        assert not source.exists()
    trash = home / ".local" / "share" / "Trash"
    assert sorted(path.read_text() for path in (trash / "files").iterdir()) == ["one", "two"]
    note = (trash / "info" / "A clip 50%.mp4.trashinfo").read_text()
    assert note.startswith("[Trash Info]\nPath=") and "/A%20clip%2050%25.mp4\nDeletionDate=20" in note


def test_a_file_that_cant_be_moved_leaves_no_note(home, tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        linux.to_trash([str(tmp_path / "gone.mp4")])
    assert not list(home.rglob("*.trashinfo"))


def test_starting_at_sign_in_is_one_entry_that_the_desktop_can_disable(home) -> None:
    command = ("/home/a b/gfgmd $x.AppImage", "--background")
    assert not autostart_linux.is_on("gfgRoyal Media Downloader", command)
    autostart_linux.turn_on("gfgRoyal Media Downloader", command)
    entry = home / ".config" / "autostart" / "gfgRoyal-Media-Downloader.desktop"
    assert 'Exec="/home/a b/gfgmd \\\\$x.AppImage" --background\n' in entry.read_text()
    assert autostart_linux.is_on("gfgRoyal Media Downloader", command)
    assert not autostart_linux.is_on("gfgRoyal Media Downloader", ("/elsewhere", "--background"))  # the AppImage moved
    entry.write_text(entry.read_text() + "Hidden=true\n")
    assert not autostart_linux.is_on("gfgRoyal Media Downloader", command)
    autostart_linux.turn_off("gfgRoyal Media Downloader")
    autostart_linux.turn_off("gfgRoyal Media Downloader")
    assert not entry.exists()


def test_a_browser_from_a_snap_is_left_out(home, tmp_path, monkeypatch) -> None:
    tools = tmp_path / "bin"
    program(tools, "google-chrome")
    program(tools, "firefox", "#!/bin/sh\nexec /snap/bin/firefox \"$@\"\n")
    monkeypatch.setenv("PATH", str(tools))
    assert [(key, path) for key, _label, path, _engine in browsers_linux.installed()] == [("chrome", str(tools / "google-chrome"))]


def test_an_extension_reaches_the_app_through_the_browsers_own_folder(home, tmp_path) -> None:
    manifest = tmp_path / "host.json"
    manifest.write_text(json.dumps({"name": "com.example"}))
    browsers_linux.add_host("brave", "com.example", str(manifest))
    placed = home / ".config" / "BraveSoftware" / "Brave-Browser" / "NativeMessagingHosts" / "com.example.json"
    assert json.loads(placed.read_text()) == {"name": "com.example"}


def test_gfglocks_appimage_is_found_by_its_note(home, tmp_path) -> None:
    assert gfglock_linux.installed() == []
    image = program(tmp_path, "gfgLock 3.AppImage")
    note = home / ".local" / "share" / "gfgLock" / "program"
    note.parent.mkdir(parents=True)
    note.write_text(str(image))
    assert gfglock_linux.installed() == [(str(image), "cli")]
    image.unlink()
    assert gfglock_linux.installed() == []


def test_programs_dont_look_in_this_apps_libraries(monkeypatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEI")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/usr/local/lib")
    monkeypatch.setenv("APPIMAGE", "/a.AppImage")
    linux.restore_environment()
    assert os.environ["LD_LIBRARY_PATH"] == "/usr/local/lib" and "LD_LIBRARY_PATH_ORIG" not in os.environ
    assert "APPIMAGE" not in linux.program_environment()
