# desktop_linux.py - the Linux side of gfgmd.system.desktop: D-Bus, and systemd's inhibitors

from __future__ import annotations

import errno
import glob
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSocketNotifier, Qt
from PySide6.QtDBus import QDBusConnection, QDBusMessage
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

assert sys.platform != "win32"  # tells pyright whose code this is

from gfgmd.system.linux import program_environment, start_program
from gfgmd.utils.logging import write_log

_FILE_MANAGER = "org.freedesktop.FileManager1"
_PORTAL = "org.freedesktop.portal.Desktop"
_ANSWER_MS = 500
_FILE_MANAGER_MS = 10_000
_PRINT_SECONDS = 20
_POWER = {"sleep": "suspend", "hibernate": "hibernate", "shutdown": "poweroff"}


# ── Files ─────────────────────────────────────────────────────────────

def prepare_app() -> None:
    """The Browser's pages are drawn in the app's own windows, for which both have to share OpenGL."""
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGL)


def open_path(path: str) -> None:
    """Open a file, a folder, or a web address with its usual program."""
    opener = shutil.which("xdg-open")
    if opener is None:
        raise FileNotFoundError(errno.ENOENT, "xdg-open isn't installed")
    start_program([opener, path])


def show_in_folder(path: str) -> None:
    """Open the file manager with the file selected, or just its folder where the file manager can't."""
    if not QDBusConnection.sessionBus().isConnected():
        raise OSError(errno.ENOTCONN, "there is no desktop to ask")

    def ask() -> None:
        call = QDBusMessage.createMethodCall(_FILE_MANAGER, "/org/freedesktop/FileManager1", _FILE_MANAGER, "ShowItems")
        call.setArguments([[Path(path).absolute().as_uri()], ""])
        answer = QDBusConnection.sessionBus().call(call, timeout=_FILE_MANAGER_MS)
        if answer.type() == QDBusMessage.MessageType.ErrorMessage:
            try:
                open_path(os.path.dirname(path))
            except OSError as error:
                write_log(f"Could not open the file manager: {error}", "critical")

    # The first call starts the file manager, which can take seconds.
    threading.Thread(target=ask, name="show-in-folder", daemon=True).start()


def print_file(path: str) -> None:
    """Print a text file on the default printer."""
    try:
        done = subprocess.run(["lp", "--", path], env=program_environment(), capture_output=True, timeout=_PRINT_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise OSError(errno.ETIMEDOUT, "the printer didn't answer") from error
    if done.returncode:
        raise OSError(errno.ENODEV, done.stderr.decode(errors="replace").strip())


# ── What the user set ─────────────────────────────────────────────────

def system_theme() -> str:
    """The desktop's light or dark preference; light when it has none."""
    app = QGuiApplication.instance()
    if not isinstance(app, QGuiApplication):
        return "light"
    return "dark" if app.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"


def animations_on() -> bool:
    """False when the user turned the desktop's animations off."""
    call = QDBusMessage.createMethodCall(_PORTAL, "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Settings",
                                         "ReadOne")
    call.setArguments(["org.gnome.desktop.interface", "enable-animations"])
    answer = QDBusConnection.sessionBus().call(call, timeout=_ANSWER_MS)
    values = answer.arguments() if answer.type() == QDBusMessage.MessageType.ReplyMessage else []
    return not (values and values[0] is False)


def caps_lock_on() -> bool:
    """Whether a keyboard's Caps Lock light is on: neither Qt nor Wayland tells a program the key's state."""
    for light in glob.glob("/sys/class/leds/*::capslock/brightness"):
        try:
            if Path(light).read_text(encoding="ascii").strip() not in ("", "0"):
                return True
        except OSError:
            continue
    return False


# ── Sleep, and the end of the session ─────────────────────────────────

class _Inhibitor:
    """Holds sleep back while it is on: systemd-inhibit does so as long as the program it runs, which here
    ends with this process's end of a pipe, however this process ends."""

    def __init__(self, why: str) -> None:
        self._options = ["--what=idle:sleep", "--mode=block", "--who=gfgRoyal Media Downloader", f"--why={why}"]
        self._program: subprocess.Popen | None = None

    def take(self) -> None:
        helper = shutil.which("systemd-inhibit")
        if self._program is None and helper is not None:
            try:
                self._program = subprocess.Popen([helper, *self._options, "cat"], env=program_environment(),
                                                 start_new_session=True, stdin=subprocess.PIPE,
                                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as error:
                write_log(f"Sleep can't be held back: {error}", "critical")

    def release(self) -> None:
        program, self._program = self._program, None
        if program is not None:
            if program.stdin is not None:
                program.stdin.close()
            threading.Thread(target=program.wait, name="inhibitor", daemon=True).start()


_downloads = _Inhibitor("Downloads are running")


def keep_awake(on: bool) -> None:
    """Stop the PC from sleeping, or let it again."""
    if on:
        _downloads.take()
    else:
        _downloads.release()


def perform_power(action: str) -> None:
    """Sleep, hibernate, or shut the PC down, as systemd allows this user."""
    _downloads.release()  # or it would hold back the sleep that is asked for here
    done = subprocess.run(["systemctl", _POWER[action]], env=program_environment(), capture_output=True, check=False)
    if done.returncode:
        raise OSError(errno.EPERM, done.stderr.decode(errors="replace").strip())


class QuitSignals:
    """Closes the app the usual way, downloads kept, when the system asks it to end (signing out, shutting
    down, Ctrl+C). Python runs a signal's handler only between its own steps, which an idle window never
    takes, so the signal also writes to a socket that Qt watches."""

    _SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)

    def __init__(self, quit_app: Callable[[], None]) -> None:
        self._quit = quit_app
        self._ours, self._theirs = socket.socketpair()
        for end in (self._ours, self._theirs):
            end.setblocking(False)
        self._before = [(number, signal.signal(number, lambda *_: None)) for number in self._SIGNALS]
        signal.set_wakeup_fd(self._theirs.fileno(), warn_on_full_buffer=False)
        self._watch = QSocketNotifier(self._ours.fileno(), QSocketNotifier.Type.Read)
        self._watch.activated.connect(self._arrived)

    def _arrived(self) -> None:
        try:
            came = self._ours.recv(64)
        except BlockingIOError:
            return
        if any(number in came for number in self._SIGNALS):
            self._quit()

    def close(self) -> None:
        self._watch.setEnabled(False)
        signal.set_wakeup_fd(-1)
        for number, handler in self._before:
            signal.signal(number, handler)
        self._ours.close()
        self._theirs.close()
