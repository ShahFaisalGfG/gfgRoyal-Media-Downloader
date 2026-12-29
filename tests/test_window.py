"""The main window as the user has it: what its buttons open, and what shows on which page."""

import re
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "gfgmd" / "qml"
sys.path.insert(0, str(ROOT / "scripts"))

from render_screenshots import Renderer  # noqa: E402

# A window's or a popup's own functions: one of the same name in QML hides them from every caller.
_OWN = {"show", "hide", "close", "open", "raise", "lower", "requestActivate", "showNormal", "showMaximized"}


@pytest.fixture(scope="module")
def renderer(qapp, tmp_path_factory):
    QQuickStyle.setStyle("GfgmdStyle")
    with pytest.MonkeyPatch.context() as patch:
        from gfgmd.utils import paths
        patch.setattr(paths, "_data_dir", None)
        patch.setattr(paths, "_local_dir", None)
        renderer = Renderer(tmp_path_factory.mktemp("window"), "dark")
        yield renderer
        renderer.close()


def item(renderer: Renderer, kind: str, text: str = "") -> QQuickItem:
    """The first shown item of a QML type, with a text when one is given."""
    waiting = [renderer.window.contentItem()]
    while waiting:
        at = waiting.pop(0)
        if at.metaObject().className().startswith(f"{kind}_QMLTYPE") and at.isVisible() and (not text or at.property("text") == text):
            return at
        waiting.extend(at.childItems())
    raise AssertionError(f"no {kind} {text}")


def test_the_settings_button_opens_preferences(renderer):
    preferences = "mainWin._preferencesShown"
    assert not renderer.run_js(preferences)
    # Looked up after the window has settled: on a busy PC the sidebar still moves until then.
    button = item(renderer, "NavPaneItem", "Preferences")
    place = button.mapToScene(QPointF(button.width() / 2, button.height() / 2))
    QTest.mouseClick(renderer.window, Qt.MouseButton.LeftButton, pos=QPoint(int(place.x()), int(place.y())))
    ends = time.monotonic() + 60
    while not (shown := renderer.run_js(preferences)) and time.monotonic() < ends:
        pass  # run_js lets the window work
    assert shown
    renderer.run_js("mainWin._preferences.close()")
    renderer.run_js('mainWin.openPreferences("Network")')
    assert renderer.run_js(preferences)
    renderer.run_js("mainWin._preferences.close()")


def test_the_window_builds_every_page_and_preferences_by_itself(renderer):
    """What isn't on screen at the start is built after the window's first picture."""
    main = (QML / "main.qml").read_text(encoding="utf-8")
    later = re.findall(r"LaterLoader \{.*?source: \"([^\"]+)\"\s*allowed: mainWin\.buildRest", main, re.DOTALL)
    assert later == ["pages/LibraryPage.qml", "pages/SubscriptionsPage.qml", "pages/SignInsPage.qml",
                     "pages/VaultsPage.qml", "PreferencesWindow.qml"]
    component = QQmlComponent(renderer.engine)
    component.setData(b'import QtQuick\nimport "components"\nLaterLoader { source: "components/Icon.qml" }',
                      QUrl.fromLocalFile(str(QML / "Later.qml")))
    loader = component.create()
    assert loader is not None, component.errorString()
    assert loader.property("item") is None
    loader.setProperty("allowed", True)
    ends = time.monotonic() + 60
    while loader.property("item") is None and time.monotonic() < ends:
        QTest.qWait(10)
    assert loader.property("item") is not None
    loader.deleteLater()


def test_the_tabs_are_in_the_title_bar_and_the_footer_only_with_downloads(renderer):
    renderer.run_js("mainWin.page = 0")
    assert renderer.run_js("runBar.visible") and not renderer.run_js("tabStrip.visible")
    assert renderer.run_js("runBar.mapToItem(null, 0, 0).x") >= renderer.run_js("navPane.width")  # beside the pane
    renderer.run_js("mainWin.page = mainWin.browserPage")
    assert renderer.run_js("tabStrip.visible") and not renderer.run_js("runBar.visible")
    assert renderer.run_js("tabStrip.mapToItem(null, 0, 0).y + tabStrip.height") <= 41
    assert renderer.run_js("tabStrip.width - tabStrip.clickedWidth") >= 56  # left to drag the window by
    renderer.run_js("mainWin.page = 0")


def test_every_icon_is_in_the_middle_of_its_button(renderer):
    """Font icons and drawn ones (Incognito's) alike."""
    renderer.run_js("mainWin.page = mainWin.browserPage")
    waiting, seen = [renderer.window.contentItem()], []
    while waiting:
        at = waiting.pop(0)
        if not at.isVisible():
            continue
        waiting.extend(at.childItems())
        if at.metaObject().className().startswith("AppButton_QMLTYPE") and at.property("_iconOnly"):
            row = at.property("contentItem")
            icon = next(child for child in row.childItems() if child.isVisible() and child.width() > 0)
            middle = icon.mapToItem(at, QPointF(icon.width() / 2, icon.height() / 2))
            assert abs(middle.x() - at.width() / 2) <= 1 and abs(middle.y() - at.height() / 2) <= 1, at.property("toolTipText")
            seen.append(at.property("toolTipText"))
    assert "Incognito" in seen and len(seen) > 5
    renderer.run_js("mainWin.page = 0")


def test_the_pane_stays_folded_or_open_on_every_page(renderer):
    width, height = renderer.window.width(), renderer.window.height()
    renderer.resize(1200, 800)
    for fold in (False, True):
        renderer.run_js(f"navPane.foldRequested({str(fold).lower()})")
        for page in ("0", "mainWin.browserPage", "2", "mainWin.browserPage", "0"):
            renderer.run_js(f"mainWin.page = {page}")
            assert renderer.run_js("navPane.compact") is fold
        assert renderer.run_js('prefsController.value("sidebar.folded")') is fold  # and after a restart
    renderer.run_js("navPane.foldRequested(false)")
    renderer.resize(width, height)


def test_only_a_tooltip_that_says_more_than_the_control_shows(renderer):
    renderer.run_js("mainWin.page = mainWin.browserPage")

    def shows(control: QQuickItem) -> bool:
        place = control.mapToScene(QPointF(control.width() / 2, control.height() / 2))
        QTest.mouseMove(renderer.window, QPoint(int(place.x()), int(place.y())))
        QTest.qWait(700)
        return bool(renderer.run_js("ToolTip.toolTip.visible"))

    def button(name: str) -> QQuickItem:
        waiting = [renderer.window.contentItem()]
        while waiting:
            at = waiting.pop(0)
            if at.isVisible() and str(at.property("toolTipText") or "").startswith(name):
                return at
            waiting.extend(at.childItems())
        raise AssertionError(f"no button {name}")

    assert not shows(item(renderer, "NavPaneItem", "Library"))
    assert not shows(button("History"))
    assert shows(button("Ads and trackers are blocked"))  # the shield's state, which its color alone doesn't say
    QTest.mouseMove(renderer.window, QPoint(600, 500))
    renderer.run_js("mainWin.page = 0")


def test_a_tooltip_keeps_its_kind_of_window_while_it_shows(renderer):
    """Changed while open, Qt leaves its window behind, which takes the clicks on what it covers."""
    kind = "Number(clipboardOffer.popupType)"
    renderer.run_js("clipboardOffer.offer('https://site.test/a')")
    before = renderer.run_js(kind)
    renderer.run_js("Theme.overWebPage = true")
    assert renderer.run_js(kind) == before
    renderer.run_js("clipboardOffer.close()")
    QTest.qWait(400)
    assert renderer.run_js(kind) != before
    renderer.run_js("Theme.overWebPage = false")
    assert renderer.run_js(kind) == before


def test_the_sidebar_brings_a_page_back_from_the_big_player_and_from_a_panel(renderer):
    width, height = renderer.window.width(), renderer.window.height()
    browser_page = renderer.run_js("mainWin.browserPage")
    for chosen, clicked in ((0, browser_page), (browser_page, browser_page), (2, 2)):
        renderer.run_js(f"mainWin.page = {chosen}")
        renderer.run_js("audioBar.expanded = true")
        renderer.run_js(f"navPane.selected({clicked})")
        assert renderer.run_js("audioBar.expanded") is False and renderer.run_js("mainWin.page") == clicked
    renderer.resize(840, 700)
    renderer.run_js(f"mainWin.page = {browser_page}")
    renderer.run_js("browser.historyOpen = true")
    assert renderer.run_js("browser._panelShown")
    renderer.run_js(f"navPane.selected({browser_page})")
    assert not renderer.run_js("browser._panelShown")
    renderer.run_js("mainWin.page = 0")
    renderer.resize(width, height)


def test_no_window_or_popup_hides_its_own_functions():
    for path in sorted((ROOT / "gfgmd" / "qml").rglob("*.qml")):
        if path.name == "NotificationCard.qml":  # its show(heading, ...) is the only way it opens
            continue
        text = path.read_text(encoding="utf-8")
        root = re.search(r"^(\w+) \{", text, re.MULTILINE)
        if root and re.search(r"Window|Dialog|Menu|Popup", root.group(1)):
            named = set(re.findall(r"^    function (\w+)\(", text, re.MULTILINE))
            assert not named & _OWN, f"{path.name}: {named & _OWN}"
