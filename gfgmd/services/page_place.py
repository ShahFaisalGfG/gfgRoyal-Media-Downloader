# page_place.py - where the Browser page draws its web pages on Windows: a window of their own
#
# WebView2 draws into a window, which QML places with a WindowContainer and which lies over everything QML draws
# there. So what the app shows over a page is cut out of it, and the keyboard goes back and forth between two
# windows. page_place_linux.py is the other side: pages there are items like any other.

from __future__ import annotations

import ctypes
import sys
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QRegion, QWindow

if TYPE_CHECKING:
    from gfgmd.services.webview2 import WebView


assert sys.platform == "win32"  # its other side is page_place_linux.py


class _FullWindow(QWindow):
    """The window a fullscreen video fills its screen in; closing it leaves fullscreen."""

    leaving = Signal()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Close and self.isVisible():
            event.ignore()
            self.leaving.emit()
            return True
        return super().event(event)


class PagePlace(QObject):
    """The window of the pages, and the one a fullscreen video gets."""

    moved = Signal()  # the pages have to be laid out again
    leaving = Signal()  # the fullscreen window was asked to close
    keyboardCame = Signal()  # Windows gave the keyboard to the page's window rather than the page

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._host: QWindow | None = None
        self._full: _FullWindow | None = None
        self._root: QWindow | None = None
        self._cover = 0

    @property
    def window(self) -> QWindow:
        """The window the pages are drawn in, for QML's WindowContainer."""
        if self._host is None:
            self._host = QWindow()
            self._host.setFlags(Qt.WindowType.FramelessWindowHint)
            for moved in (self._host.widthChanged, self._host.heightChanged, self._host.visibleChanged,
                          self._host.screenChanged):
                moved.connect(self._window_moved)
        return self._host

    @property
    def target(self) -> int:
        """What a browser opens its pages in."""
        return int(self.window.winId())

    @property
    def full(self) -> bool:
        """Whether a video fills the screen."""
        return self._full is not None

    def use_area(self, _area: QObject) -> None:
        """QML's item for the pages: the WindowContainer, which has `window` already."""

    def attach_window(self, root: QWindow) -> None:
        """The app's own window."""
        self._root = root
        QGuiApplication.instance().focusWindowChanged.connect(self._focus_moved)  # type: ignore[union-attr]

    def _window_moved(self, *_moved: Any) -> None:
        self.cover(self._cover)
        self.moved.emit()

    def cover(self, width: int) -> None:
        """Cut what the app draws over the right side out of the window, which would hide it; the page keeps its size."""
        self._cover = width
        host = self.window
        shown = QRegion(0, 0, max(host.width() - width, 1), host.height()) if width else QRegion()
        if host.mask() != shown:
            host.setMask(shown)

    def lay_out(self, view: WebView, in_front: bool, full: bool) -> None:
        """Fill the window with the page in front, in Windows' own pixels, and hide any other."""
        window = self._full if full else self._host
        if not in_front or window is None:
            view.set_visible(False)
            return
        ratio = window.devicePixelRatio()
        view.set_bounds(0, 0, round(window.width() * ratio), round(window.height() * ratio))
        view.set_visible(window.isVisible())

    def fill_screen(self, view: WebView, title: str) -> None:
        """Give a page's video the whole screen, in a window of its own, so that the app's stays as it is."""
        window = self._full = _FullWindow()
        window.setFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        window.setTitle(title)
        screen = (self._root or self.window).screen()
        window.setScreen(screen)
        window.setGeometry(screen.geometry())
        window.leaving.connect(self.leaving)
        for moved in (window.widthChanged, window.heightChanged, window.visibleChanged):
            moved.connect(self._window_moved)
        view.move_to(int(window.winId()))
        window.showFullScreen()

    def leave_screen(self, view: WebView | None) -> None:
        """Put the page back in its place."""
        window, self._full = self._full, None
        if window is None:
            return
        if view is not None:
            view.move_to(self.target)
            self.moved.emit()
        window.hide()
        window.deleteLater()
        if self._root is not None:
            self._root.requestActivate()

    # ── The keyboard ──────────────────────────────────────────────────────

    def take_keyboard(self) -> None:
        """Take the keyboard back from the page, for the app's own controls."""
        if self._root is not None:
            ctypes.windll.user32.SetFocus(ctypes.c_void_p(int(self._root.winId())))

    def _focus_moved(self, window: QWindow | None) -> None:
        """Pass the keyboard on when Windows gives it to the page's window rather than the page (Alt+Tab).
        A click in the page moves it there by itself, and moving it again would undo the click: a
        player's full screen button is refused then. So this waits until the click has arrived."""
        if window is not None and window in (self._host, self._full):
            QTimer.singleShot(0, self, lambda: self._pass_keyboard(window))

    def _pass_keyboard(self, window: QWindow) -> None:
        if window in (self._host, self._full) and _keyboard_window() == int(window.winId()):
            self.keyboardCame.emit()


def _keyboard_window() -> int:
    """The window of this app that Windows sends the keys to (0 for another program's)."""
    get_focus = ctypes.windll.user32.GetFocus
    get_focus.restype = ctypes.c_void_p
    return get_focus() or 0
