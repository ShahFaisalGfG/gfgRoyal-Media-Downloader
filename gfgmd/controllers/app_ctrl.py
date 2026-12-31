# app_ctrl.py - app-wide controller: theme, app information, screens, files, and the clipboard

from __future__ import annotations

import os

from PySide6.QtCore import Property, QObject, QPoint, QRect, QStandardPaths, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QSystemTrayIcon

from gfgmd.config.defaults import AppInfo, UpdateInfo
from gfgmd.core import passwords
from gfgmd.core.sources import as_link, check_url
from gfgmd.system import FILE_MANAGER, ON_WINDOWS, SYSTEM_NAME, TRASH, desktop
from gfgmd.utils.logging import write_log
from gfgmd.utils.settings import load_settings, take_read_error

_SETTINGS_RESET = "Your preferences file couldn't be read, so the defaults are in use."


def select_in_folder(path: str) -> bool:
    """Open the file manager with the file selected; True when it was asked to."""
    if not os.path.exists(path):
        return False
    try:
        desktop.show_in_folder(path)
        return True
    except OSError as error:
        write_log(f"Could not show {path} in its folder: {error}", "critical")
        return False


def open_path(path: str) -> bool:
    """Open a file or folder with its default program."""
    if not path or not os.path.exists(path):
        return False
    try:
        desktop.open_path(path)
        return True
    except OSError as error:
        write_log(f"Could not open {path}: {error}", "critical")
        return False


class AppController(QObject):
    """Exposes app-wide state and actions to QML."""

    themeChanged = Signal(str)
    animationsChanged = Signal()
    # A start-up or background message for the user; the window shows it as a toast.
    notice = Signal(str)
    # A downloadable link was copied (Preferences > Watch the clipboard); the window offers it.
    clipboardLink = Signal(str)
    # Emitted by the window when closing it left the app running in the tray.
    closedToTray = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        raw = load_settings().get("theme", "system")
        self._theme = desktop.system_theme() if raw == "system" else raw
        self._preview = ""
        self._animations = desktop.animations_on()
        self._desktop_notices = desktop.desktop_notices(self)

    # ── Properties ──────────────────────────────────────────────────────────

    @Property(str, notify=themeChanged)
    def currentTheme(self) -> str:
        """The resolved theme name ("light" or "dark")."""
        return self._theme

    @Property(bool, notify=animationsChanged)
    def animations(self) -> bool:
        """False while the user has turned the system's animations off (Theme.motion follows it)."""
        return self._animations

    @Property(QObject, constant=True)
    def desktopNotices(self) -> QObject | None:
        """The desktop's own notifications, which NotificationCard.qml uses on Linux; None on Windows."""
        return self._desktop_notices

    @Property(bool, constant=True)
    def onWindows(self) -> bool:
        """True on Windows, for what only one system has."""
        return ON_WINDOWS

    @Property(str, constant=True)
    def systemName(self) -> str:
        """The system as messages name it."""
        return SYSTEM_NAME

    @Property(QUrl, constant=True)
    def documentsFolder(self) -> QUrl:
        """Where the file and folder pickers begin, in place of the app's own folder."""
        return self.pickerFolder("")

    @Property(str, constant=True)
    def fileManager(self) -> str:
        """The system's file manager as messages name it."""
        return FILE_MANAGER

    @Property(str, constant=True)
    def trashName(self) -> str:
        """Where deleted files go."""
        return TRASH

    @Property(str, constant=True)
    def appVersion(self) -> str:
        return AppInfo.APP_VERSION

    @Property(str, constant=True)
    def appName(self) -> str:
        return AppInfo.APP_NAME

    @Property(str, constant=True)
    def appDescription(self) -> str:
        return AppInfo.APP_DESCRIPTION

    @Property(str, constant=True)
    def appAuthor(self) -> str:
        return AppInfo.APP_AUTHOR

    @Property(str, constant=True)
    def privacyUrl(self) -> str:
        """The privacy policy on the project's site."""
        return UpdateInfo.PRIVACY_URL

    @Property(str, constant=True)
    def licensesUrl(self) -> str:
        """The licences of the app and the software it includes."""
        return UpdateInfo.LICENSES_URL

    @Property(str, constant=True)
    def issuesUrl(self) -> str:
        """Where to report a problem."""
        return UpdateInfo.ISSUES_URL

    @Property(bool, constant=True)
    def trayAvailable(self) -> bool:
        """True when a system tray exists, so the window can close to it."""
        return QSystemTrayIcon.isSystemTrayAvailable()

    # ── Slots ──────────────────────────────────────────────────────────────

    @Slot()
    def detectTheme(self) -> None:
        """Re-detect the theme and the system's animation setting (when a window regains focus),
        and say which changed."""
        raw = self._preview or load_settings().get("theme", "system")
        self._set_theme(desktop.system_theme() if raw == "system" else raw)
        animations = desktop.animations_on()
        if animations != self._animations:
            self._animations = animations
            self.animationsChanged.emit()

    @Slot(str)
    def previewTheme(self, theme: str) -> None:
        """Show a theme choice while Preferences is open."""
        self._preview = theme
        self.detectTheme()

    @Slot()
    def endPreview(self) -> None:
        """Go back to the saved theme after Preferences closes."""
        self._preview = ""
        self.detectTheme()

    @Slot(int, int, result=QRect)
    def availableGeometry(self, x: int, y: int) -> QRect:
        """The area windows may use (no taskbar) on the screen at (x, y), else the primary screen."""
        screen = QGuiApplication.screenAt(QPoint(x, y)) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    @Slot(str, result=bool)
    def openPath(self, path: str) -> bool:
        """Open a file or folder with its default program."""
        if open_path(path):
            return True
        self.notice.emit("That file or folder no longer exists.")
        return False

    @Slot(str, result=bool)
    def revealFile(self, path: str) -> bool:
        """Show a file selected in the file manager (its folder when selecting isn't possible)."""
        if select_in_folder(path) or open_path(os.path.dirname(path)):
            return True
        self.notice.emit("That file or folder no longer exists.")
        return False

    @Slot(str)
    def openUrl(self, url: str) -> None:
        """Open a web page in the default browser (http and https only)."""
        if url.startswith(("https://", "http://")):
            try:
                desktop.open_path(url)
            except OSError as error:
                write_log(f"Could not open a web page: {error}", "critical")
                self.notice.emit("No web browser opened. Set a default browser, then try again.")

    @Slot(str)
    def copyText(self, text: str) -> None:
        """Put text on the clipboard."""
        QGuiApplication.clipboard().setText(text)

    @Slot(result=str)
    def clipboardText(self) -> str:
        """The clipboard's text (for Paste)."""
        return QGuiApplication.clipboard().text()

    @Slot(str, result=bool)
    def validLink(self, text: str) -> bool:
        """True when the text is a web link by its form ("youtu.be/..." typed bare counts); nothing is fetched."""
        try:
            check_url(as_link(text))
        except ValueError:
            return False
        return True

    @Slot(str, result=QUrl)
    def pickerFolder(self, folder: str) -> QUrl:
        """Where the picker for this folder begins: in it, or in the nearest one above that is there."""
        while folder and not os.path.isdir(folder):
            above = os.path.dirname(folder)
            folder = above if above != folder else ""
        return QUrl.fromLocalFile(folder or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))

    @Slot(str, result=str)
    def localPath(self, url: str) -> str:
        """A file:// URL from a dialog or a drop as a local path ("" for anything else)."""
        qurl = QUrl(url)
        return qurl.toLocalFile() if qurl.isLocalFile() else ""

    @Slot(str, result=str)
    def readTextFile(self, url: str) -> str:
        """The text of a small local file chosen by the user (a link list or cookies file), at most 4 MB."""
        path = self.localPath(url) or url
        try:
            if os.path.getsize(path) > 4 * 1024 * 1024:
                self.notice.emit("That file is too large.")
                return ""
            with open(path, encoding="utf-8-sig", errors="replace") as handle:
                return handle.read()
        except OSError as error:
            write_log(f"Could not read {path}: {error}", "critical")
            self.notice.emit("That file couldn't be read.")
            return ""

    @Slot(str, str, result=bool)
    def writeTextFile(self, url: str, text: str) -> bool:
        """Save text to a file the user chose in a Save dialog."""
        path = self.localPath(url) or url
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
        except OSError as error:
            write_log(f"Could not write {path}: {error}", "critical")
            self.notice.emit("That file couldn't be saved.")
            return False
        self.notice.emit(f"Saved {os.path.basename(path)}.")
        return True

    @Slot(str, result=int)
    def passwordStrength(self, password: str) -> int:
        """0 empty, 1 very weak, 2 weak, 3 fair, 4 good, 5 strong (core/passwords.py)."""
        return passwords.strength(password)

    @Slot(result=bool)
    def capsLockOn(self) -> bool:
        """True while Caps Lock is on, for the hint under a password field."""
        return desktop.caps_lock_on()

    def show_notices(self, *notices: str) -> None:
        """Show the start-up notices as one toast, adding one when the preferences file reset."""
        if take_read_error():
            notices = (*notices, _SETTINGS_RESET)
        text = " ".join(notice for notice in notices if notice)
        if text:
            self.notice.emit(text)

    def _set_theme(self, theme: str) -> None:
        if theme != self._theme:
            self._theme = theme
            self.themeChanged.emit(theme)
