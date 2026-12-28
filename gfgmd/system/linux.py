# linux.py - the Linux side of gfgmd.system (the standard library only)

from __future__ import annotations

import errno
import os
import re
import select
import stat
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

assert sys.platform != "win32"  # tells pyright whose code this is

_PRIVATE = 0o700
_RUNTIME = "gfgRoyal-Media-Downloader"
# What user-dirs.dirs calls the user's own folders.
_USER_DIRS = {"Videos": "XDG_VIDEOS_DIR", "Music": "XDG_MUSIC_DIR", "Pictures": "XDG_PICTURES_DIR"}
_USER_DIR = re.compile(r'^\s*(XDG_\w+_DIR)\s*=\s*"(.*)"\s*$')


# ── Folders ───────────────────────────────────────────────────────────

def private_folder(folder: str) -> str:
    """Make a folder closed to other accounts, or close the one that is there."""
    os.makedirs(folder, mode=_PRIVATE, exist_ok=True)
    if stat.S_IMODE(os.stat(folder).st_mode) & 0o077:
        os.chmod(folder, _PRIVATE)
    return folder


def xdg_folder(variable: str, *default: str) -> str:
    """One of the desktop's standard folders; a relative path in the variable is ignored, as its rules say."""
    value = os.environ.get(variable, "")
    return value if os.path.isabs(value) else os.path.join(os.path.expanduser("~"), *default)


def settings_folder(app: str) -> str:
    """The app's folder in ~/.config."""
    return os.path.join(xdg_folder("XDG_CONFIG_HOME", ".config"), app)


def local_folder(app: str) -> str:
    """The app's folder in ~/.local/share, for the library, the tools, and sign-ins."""
    return os.path.join(xdg_folder("XDG_DATA_HOME", ".local", "share"), app)


def known_folder(name: str) -> str:
    """The user's Videos, Music, or Pictures folder, as the desktop names it in the user's language; else ~/<name>."""
    home = os.path.expanduser("~")
    try:
        with open(os.path.join(xdg_folder("XDG_CONFIG_HOME", ".config"), "user-dirs.dirs"), encoding="utf-8") as reader:
            entries = {found[1]: found[2] for line in reader if (found := _USER_DIR.match(line))}
    except (OSError, UnicodeDecodeError):
        entries = {}
    folder = entries.get(_USER_DIRS[name], "").replace("$HOME", home, 1)
    # A folder that was taken away is set to the home folder itself.
    return folder if os.path.isabs(folder) and os.path.normpath(folder) != os.path.normpath(home) else os.path.join(home, name)


def runtime_folder() -> str:
    """This user's folder for what lives only while the PC is on: the window's socket and locks."""
    base = os.environ.get("XDG_RUNTIME_DIR", "")
    if os.path.isabs(base) and os.path.isdir(base) and os.stat(base).st_uid == os.geteuid():
        return private_folder(os.path.join(base, _RUNTIME))
    folder = os.path.join(tempfile.gettempdir(), f"{_RUNTIME}-{os.geteuid()}")
    try:
        os.mkdir(folder, _PRIVATE)
    except FileExistsError:
        about = os.lstat(folder)
        # Anyone can make a folder of this name in /tmp.
        if not stat.S_ISDIR(about.st_mode) or about.st_uid != os.geteuid() or about.st_mode & 0o077:
            raise PermissionError(errno.EACCES, "the folder belongs to someone else", folder) from None
    return folder


def skip_indexing(folder: str) -> None:
    """Keep GNOME's file search out of a folder (KDE's leaves folders starting with a dot out)."""
    with open(os.path.join(folder, ".trackerignore"), "a", encoding="ascii"):
        pass


# ── Files ─────────────────────────────────────────────────────────────

def to_trash(paths: list[str]) -> None:
    """Move files and folders to the trash; OSError at the first that can't be moved.

    https://specifications.freedesktop.org/trash-spec: the trash of a drive is on that drive, so nothing
    is copied.
    """
    for path in paths:
        # The folder without links in its path: that is where the drive's trash belongs.
        _to_trash(Path(os.path.realpath(os.path.dirname(os.path.abspath(path)))) / os.path.basename(os.path.abspath(path)))


def _to_trash(path: Path) -> None:
    trash, base = _trash_for(path, os.lstat(path).st_dev)
    files, info = trash / "files", trash / "info"
    for folder in (files, info):
        folder.mkdir(mode=_PRIVATE, parents=True, exist_ok=True)
    shown = str(path if base is None else path.relative_to(base))
    note = (f"[Trash Info]\nPath={quote(shown, errors='surrogateescape')}\n"
            f"DeletionDate={datetime.now().isoformat(timespec='seconds')}\n")
    number = 1
    while True:
        name = path.name if number == 1 else f"{path.stem}.{number}{path.suffix}"
        try:
            # The note comes first: making it claims the name.
            with open(info / f"{name}.trashinfo", "x", encoding="utf-8") as writer:
                writer.write(note)
        except FileExistsError:
            number += 1
            continue
        break
    try:
        if os.path.lexists(files / name):
            raise FileExistsError(errno.EEXIST, "a file without a note has the name", str(files / name))
        os.rename(path, files / name)
    except OSError:
        (info / f"{name}.trashinfo").unlink(missing_ok=True)
        raise


def _trash_for(path: Path, device: int) -> tuple[Path, Path | None]:
    """The trash for a file, and the folder its note names the file from (None: by its whole path)."""
    home = Path(xdg_folder("XDG_DATA_HOME", ".local", "share"))
    home.mkdir(mode=_PRIVATE, parents=True, exist_ok=True)
    if os.stat(home).st_dev == device:
        return home / "Trash", None
    top = path.parent
    while not os.path.ismount(top):
        top = top.parent
    shared = top / ".Trash"
    try:
        about = os.lstat(shared)
        if stat.S_ISDIR(about.st_mode) and about.st_mode & stat.S_ISVTX:
            return shared / str(os.getuid()), top
    except OSError:
        pass
    return top / f".Trash-{os.getuid()}", top


# ── Processes ─────────────────────────────────────────────────────────

# What this app's packages set for its own window, and what names its AppImage.
_OWN_VARIABLES = ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH", "APPDIR", "APPIMAGE", "ARGV0", "OWD")
_LIBRARY_VARIABLES = ("LD_LIBRARY_PATH", "LD_PRELOAD")


def app_program() -> str:
    """The program that starts this app, which stays where it is: the AppImage, or the one that runs now."""
    image = os.environ.get("APPIMAGE", "")
    return image if os.environ.get("APPDIR") and os.path.isfile(image) else os.path.abspath(sys.executable)


def restore_environment() -> None:
    """At the start of a built program: take out where it found its own libraries, which every program it
    starts would look in too (PyInstaller keeps the user's own value beside it)."""
    if not getattr(sys, "frozen", False):
        return
    for name in _LIBRARY_VARIABLES:
        os.environ.pop(name, None)
        original = os.environ.pop(f"{name}_ORIG", None)
        if original:
            os.environ[name] = original


def program_environment() -> dict[str, str]:
    """The environment for a program of the system, without what is set for this app only."""
    built = getattr(sys, "frozen", False)
    return {name: value for name, value in os.environ.items() if not built or name not in _OWN_VARIABLES}


def start_program(command: list[str]) -> None:
    """Start a program that lives on without this one."""
    program = subprocess.Popen(command, env=program_environment(), start_new_session=True, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=program.wait, name="started-program", daemon=True).start()


def wait_for_exit(process: int, seconds: float) -> None:
    """Wait for a process to end, at most this long."""
    if process <= 0:
        return
    try:
        handle = os.pidfd_open(process)
    except OSError:
        return  # it has ended
    try:
        poller = select.poll()
        poller.register(handle, select.POLLIN)  # readable once the process has ended
        poller.poll(int(seconds * 1000))
    finally:
        os.close(handle)


def hold_app_marks() -> list[OSError]:
    """Nothing to hold: no installer on Linux waits for the app to close."""
    return []


def release_app_marks() -> None:
    """Nothing was held."""
