# page_place_linux.py - where the Browser page draws its web pages on Linux: an item of the app's own window
#
# Qt WebEngine's pages are items in QML's scene, so menus and panels lie over them, and the keyboard and the app's
# shortcuts work as anywhere else in the window. Only a fullscreen video gets a window of its own.

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent, QWindow
from PySide6.QtQuick import QQuickItem, QQuickWindow

if TYPE_CHECKING:
    from gfgmd.services.webengine import WebView


class _FullWindow(QQuickWindow):
    """The window a fullscreen video fills its screen in; Escape or closing it leaves fullscreen."""

    leaving = Signal()

    def event(self, event: QEvent) -> bool:
        escape = event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent) and event.key() == Qt.Key.Key_Escape
        if escape or event.type() == QEvent.Type.Close and self.isVisible():
            event.setAccepted(escape)
            self.leaving.emit()
            return True
        return super().event(event)


class PagePlace(QObject):
    """The item of the pages, and the window a fullscreen video gets."""

    moved = Signal()  # the pages have to be laid out again
    leaving = Signal()  # the fullscreen window was asked to close
    keyboardCame = Signal()  # never here: a page's item gets the keyboard itself

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._area: QQuickItem | None = None
        self._full: _FullWindow | None = None
        self._root: QWindow | None = None

    @property
    def window(self) -> QWindow | None:
        """No window: QML gives the pages an item (use_area)."""
        return None

    @property
    def target(self) -> QQuickItem | None:
        """What a browser opens its pages in; None before QML has given it."""
        return self._area

    @property
    def full(self) -> bool:
        """Whether a video fills the screen."""
        return self._full is not None

    def use_area(self, area: QObject) -> None:
        """QML's item for the pages."""
        assert isinstance(area, QQuickItem)
        self._area = area
        for moved in (area.widthChanged, area.heightChanged, area.visibleChanged):
            moved.connect(self.moved)

    def attach_window(self, root: QWindow) -> None:
        """The app's own window."""
        self._root = root

    def cover(self, _width: int) -> None:
        """What the app draws over a page needs no room made for it."""

    def lay_out(self, view: WebView, in_front: bool, full: bool) -> None:
        """Fill the item with the page in front, and hide any other."""
        place = self._full if full else self._area
        if not in_front or place is None:
            view.set_visible(False)
            return
        view.set_bounds(0, 0, round(place.width()), round(place.height()))
        view.set_visible(True)  # an item in a hidden one is hidden with it

    def fill_screen(self, view: WebView, title: str) -> None:
        """Give a page's video the whole screen, in a window of its own, so that the app's stays as it is."""
        window = self._full = _FullWindow()
        window.setColor(Qt.GlobalColor.black)
        window.setTitle(title)
        if self._root is not None:
            window.setScreen(self._root.screen())
            window.setGeometry(self._root.screen().geometry())
        window.leaving.connect(self.leaving)
        for moved in (window.widthChanged, window.heightChanged):
            moved.connect(self.moved)
        view.move_to(window.contentItem())
        window.showFullScreen()

    def leave_screen(self, view: WebView | None) -> None:
        """Put the page back in its place."""
        window, self._full = self._full, None
        if window is None:
            return
        if view is not None and self._area is not None:
            view.move_to(self._area)
            self.moved.emit()
        window.hide()
        QTimer.singleShot(0, window, window.deleteLater)
        if self._root is not None:
            self._root.requestActivate()

    def take_keyboard(self) -> None:
        """Take the keyboard back from the page, for the app's own controls."""
        for page in self._area.childItems() if self._area is not None else ():
            page.setFocus(False)
