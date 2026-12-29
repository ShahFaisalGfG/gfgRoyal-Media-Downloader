"""The extension's setup from the app: choose a browser, then the steps for it, or why it failed."""

import pytest

from gfgmd.controllers.extension_ctrl import ExtensionController
from gfgmd.services import extension_setup
from gfgmd.services.browsers import Browser
from gfgmd.services.extension_setup import ExtensionError
from tests.controllers.test_signins_ctrl import wait_for

EDGE = Browser("edge", "Microsoft Edge", "msedge.exe")


def test_setup_and_failure(qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[Browser] = []
    monkeypatch.setattr(extension_setup, "supported_browsers", lambda: [EDGE])
    monkeypatch.setattr(extension_setup, "open_extensions_page", opened.append)
    monkeypatch.setattr(extension_setup, "connect", lambda browser: None)
    ctrl = ExtensionController()
    ctrl.begin()
    assert wait_for(qapp, lambda: ctrl.property("browsers"))
    assert ctrl.property("browsers") == [{"code": "edge", "label": "Microsoft Edge"}]
    ctrl.install("edge")
    assert wait_for(qapp, lambda: ctrl.property("browserName"))
    assert ctrl.property("address") == "edge://extensions" and opened == [EDGE]

    def fail(browser: Browser) -> None:
        raise ExtensionError("The extension's files are missing.")
    monkeypatch.setattr(extension_setup, "connect", fail)
    ctrl.install("edge")
    assert wait_for(qapp, lambda: ctrl.property("error"))
    assert ctrl.property("browserName") == "" and "missing" in ctrl.property("error") and opened == [EDGE]
    ctrl.shutdown()
