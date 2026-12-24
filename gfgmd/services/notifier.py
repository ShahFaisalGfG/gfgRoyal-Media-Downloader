# notifier.py - desktop notifications, shown by the window's NotificationCard
#
# The card sits at the bottom-right of the screen the window is on, above other windows, even while
# the window is closed to the tray. A click on it brings the window forward; Show in folder shows
# the saved file when one is attached.

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, Signal, Slot

from gfgmd.config.defaults import AppInfo
from gfgmd.utils.settings import load_settings, save_settings


class Notifier(QObject):
    """Sends notifications to the window's card; the latest one decides what Show in folder shows."""

    # A notification for the card: its heading, its text, and whether it has a file to show.
    posted = Signal(str, str, bool)

    def __init__(self, show_window: Callable[[], None], reveal: Callable[[str], object],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._show_window = show_window
        self._reveal = reveal
        self._path = ""

    def tell_once_in_tray(self) -> None:
        """The first time the window closes to the tray, say the app goes on running there."""
        settings = load_settings()
        tray = settings.setdefault("tray", {})
        if tray.get("told_running") or not settings.get("notifications", {}).get("enabled", True):
            return
        tray["told_running"] = True
        save_settings(settings)
        self.notify(f"{AppInfo.APP_NAME} is still running",
                    "Downloads and subscription checks go on in the tray. Right-click its icon to quit.")

    def notify(self, title: str, body: str, path: str = "") -> None:
        """Show a notification; `path` is the file its Show in folder button shows."""
        self._path = path
        self.posted.emit(title, body, bool(path))

    @Slot()
    def showFile(self) -> None:
        """Show the latest notification's file in File Explorer."""
        if self._path:
            self._reveal(self._path)

    @Slot()
    def showWindow(self) -> None:
        """Bring the window forward (a click on the card)."""
        self._show_window()
