# extension_ctrl.py - setting up the companion extension: the choice of browser and the steps left to the user

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication

from gfgmd.controllers.app_ctrl import open_path
from gfgmd.services import extension_setup
from gfgmd.services.browsers import Browser
from gfgmd.services.tasks import TaskRunner


class ExtensionController(QObject):
    """Exposes the browsers that take the extension, and its setup, to QML."""

    browsersChanged = Signal()
    stateChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._runner = TaskRunner(1, self)
        self._browsers: list[Browser] = []
        self._busy = False
        self._error = ""
        self._ready: Browser | None = None

    @Property(list, notify=browsersChanged)
    def browsers(self) -> list[dict[str, Any]]:
        """The installed browsers the extension works in, the default one first."""
        return [{"code": browser.key, "label": browser.label} for browser in self._browsers]

    @Property(bool, notify=stateChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(str, notify=stateChanged)
    def error(self) -> str:
        """Why the setup didn't go through."""
        return self._error

    @Property(str, notify=stateChanged)
    def browserName(self) -> str:
        """The browser that was set up, "" before that."""
        return self._ready.label if self._ready else ""

    @Property(str, notify=stateChanged)
    def address(self) -> str:
        """That browser's extensions page."""
        return extension_setup.extensions_page(self._ready) if self._ready else ""

    @Property(str, notify=stateChanged)
    def folder(self) -> str:
        """The folder to load in the browser."""
        return str(extension_setup.extension_dir())

    @Slot()
    def begin(self) -> None:
        """Start over: forget the last setup and look for browsers again."""
        self._set(busy=True)
        self._runner.start(extension_setup.supported_browsers, on_done=self._found, on_error=self._failed)

    @Slot(str)
    def install(self, key: str) -> None:
        """Connect a browser to the app and open its extensions page."""
        browser = next((item for item in self._browsers if item.key == key), None)
        if browser is None or self._busy:
            return

        def work() -> Browser:
            extension_setup.connect(browser)
            extension_setup.open_extensions_page(browser)
            return browser
        self._set(busy=True)
        self._runner.start(work, on_done=lambda done: self._set(ready=done), on_error=self._failed)

    def refresh_files(self) -> None:
        """Bring an extension set up by an earlier version of the app up to date."""
        self._runner.start(extension_setup.refresh_files)

    @Slot(str)
    def copyText(self, text: str) -> None:
        """Put an address or a folder on the clipboard."""
        QGuiApplication.clipboard().setText(text)

    @Slot()
    def showFolder(self) -> None:
        """Open the extension's folder in the file manager."""
        open_path(str(extension_setup.extension_dir()))

    def _found(self, found: list[Browser]) -> None:
        self._browsers = found
        self.browsersChanged.emit()
        self._set()

    def _failed(self, message: str) -> None:
        self._set(error=message)

    def _set(self, busy: bool = False, error: str = "", ready: Browser | None = None) -> None:
        self._busy, self._error, self._ready = busy, error, ready
        self.stateChanged.emit()

    def shutdown(self) -> None:
        """Let a running setup finish."""
        self._runner.shutdown(5000)
