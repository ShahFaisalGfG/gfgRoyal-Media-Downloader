"""Drives the Browser's engine on Linux against pages of its own; test_webengine.py runs it in a process of its own,
because Chromium stays loaded and takes its switches only once. Prints a line for each check that fails."""

import http.server
import json
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gfgmd.core.block_engine import BLOCKED, PageRules
from gfgmd.services import browser_engine
from gfgmd.services.page_blocker import Blocking
from gfgmd.services.web_page import WebViewEvents, page_script
from gfgmd.system.desktop import prepare_app
from gfgmd.utils.helpers import resource_path

WINDOW = b"""import QtQuick; import QtQuick.Window
Window { width: 1000; height: 700; visible: true
  WindowContainer { objectName: "area"; anchors.fill: parent; window: null }
  Rectangle { objectName: "over"; width: 60; height: 60; color: "#00ff00" } }"""
ADS = """<div class="ad" id="box">ad</div><div id="late"></div>
<script src="http://ads.test:PORT/ad.js" onload="window.script='loaded'" onerror="window.script='error'"></script>
<script src="http://ads.test:PORT/other.js" onload="window.other='loaded'" onerror="window.other='error'"></script>
<img src="http://ads.test:PORT/ad.gif" onload="window.picture='loaded'" onerror="window.picture='error'">
<iframe src="http://ads.test:PORT/adframe"></iframe>
<script>setTimeout(() => { document.getElementById('late').className = 'ad' }, 200)</script>"""
PAGES = {
    "/a": "<!doctype html><title>Page A</title><video src='/clip.mp4'></video><iframe src='http://frame.test:PORT/inner'></iframe>" + ADS
          + "<a id=other target=_blank href='/other'>other</a> <a id=file href='/file.mp4' download>file</a> <button id=full"
            " onclick='document.body.requestFullscreen()'>full</button><script>setTimeout(() => history.pushState({}, '', '/a/later'), 300)</script>",
    "/inner": "<!doctype html><title>Inner</title>" + ADS + "<script>fetch('/main/master.m3u8')</script>",
    "/set": "<title>Set</title><script>localStorage.setItem('k', 'v')</script>",
    "/show": "<script>document.title = `${localStorage.getItem('k')} ${document.cookie}`</script>",
}
STATE = "[window.script, window.real, window.other, window.picture, getComputedStyle(document.getElementById('box') || document.body).display, " \
        "getComputedStyle(document.getElementById('late') || document.body).display, location.pathname]"

asked: list[tuple[str, str, str]] = []  # the host, the path, and the User-Agent
port = 0
failed = False


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_args: Any) -> None: ...

    def do_GET(self) -> None:  # noqa: N802 - the library's name
        path = urlsplit(self.path).path
        asked.append((str(self.headers["Host"]).partition(":")[0], path, str(self.headers["User-Agent"])))
        body, kind = PAGES.get(path, "<title>B</title>b").replace("PORT", str(port)).encode(), "text/html"
        if path.endswith(".js"):
            body, kind = b"window.real = 1", "text/javascript"
        self.send_response(302 if path == "/go" else 200)
        if path == "/go":
            self.send_header("Location", f"http://second.test:{port}/b")
        if path == "/set":
            self.send_header("Set-Cookie", "sid=abc; Path=/; HttpOnly; Max-Age=9999")
        if path.endswith(".mp4"):
            body, kind = b"x" * 64, "video/mp4"
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass


class Lists:
    """A server of ads, whose script has a stand-in."""

    def check(self, url: str, _page: str, kind: str, _method: str) -> str:
        if "ads.test" not in url:
            return ""
        return "data:text/javascript;base64,d2luZG93LnN0b29kID0gMQ==" if url.endswith("/ad.js") else BLOCKED

    def page(self, url: str) -> PageRules:
        return PageRules((".sponsor",), "window.siteScript = 1;", True) if "site.test" in url else PageRules(general=True)

    def hide(self, classes: list[str], _ids: list[str], _spared: tuple[str, ...]) -> list[str]:
        return [".ad"] if "ad" in classes else []


def check(name: str, passed: object, seen: object = "") -> None:
    global failed
    if not passed:
        failed = True
        print(f"FAILED {name}: {seen}", flush=True)


def wait(ms: int, until: Callable[[], object] = lambda: False) -> bool:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end and not until():
        loop = QEventLoop()
        QTimer.singleShot(15, loop.quit)
        loop.exec()
    return bool(until())


class Page:
    """A page and what it has told."""

    def __init__(self, browser: Any, area: Any) -> None:
        self.told: list[tuple[Any, ...]] = []
        self.requests: list[tuple[Any, ...]] = []

        def note(name: str) -> Callable[..., None]:
            return lambda *values: self.told.append((name, *values))

        names = ("ready", "failed", "crashed", "address", "title", "history", "started", "finished", "unresolved", "fullscreen",
                 "new_window", "file_offered")
        self.view = browser.open(area, WebViewEvents(**{name: note(name) for name in names},  # type: ignore[arg-type]
                                                     response=lambda *values: self.requests.append(values)))
        check("a page starts", wait(5000, lambda: ("ready",) in self.told), self.told)
        self.view.set_bounds(0, 0, 1000, 700)
        self.view.set_visible(True)

    def all(self, name: str) -> list[tuple[Any, ...]]:
        return [values[1:] for values in self.told if values[0] == name]

    def go(self, address: str, more: int = 0) -> None:
        self.told.clear()
        self.requests.clear()
        self.view.navigate(address)
        wait(15_000, lambda: self.all("finished"))
        wait(more)

    def ask(self, script: str) -> list[Any]:
        got: list[list[str]] = []
        self.view.ask_frames(script, got.append)
        wait(5000, lambda: got)
        return [json.loads(text) for text in got[0]] if got else []


def look(page: Page, name: str = "a") -> tuple[list[Any], list[Any]]:
    """What became of the ads on the page and in its frame, once both have settled."""
    wait(8000, lambda: all(len([x for x in states if x[2]]) == 2 for states in [page.ask(STATE)]))
    wait(500)
    states = page.ask(STATE)
    return states[0], next((state for state in states if state[-1] == "/inner"), [None] * 7)


def main() -> None:
    global port
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    root = Path(tempfile.mkdtemp())
    prepare_app()
    app = QApplication(sys.argv[:1])
    engine = QQmlEngine()
    engine.addImportPath(resource_path("gfgmd/qml"))
    component = QQmlComponent(engine)
    component.setData(WINDOW, QUrl())
    window = component.create()
    assert isinstance(window, QQuickWindow), component.errorString()
    place: Any = browser_engine.PagePlace()
    place.use_area(window.findChild(QQuickItem, "area"))
    place.attach_window(window)
    exits: list[str] = []
    site = f"http://www.site.test:{port}"
    browser: Any = browser_engine.make_browser(root / "normal", False, lambda: exits.append("normal"))
    page = Page(browser, place.target)
    place.moved.connect(lambda: place.lay_out(page.view, True, place.full))

    # A page and what it tells
    page.go(f"{site}/a", 800)
    check("addresses", page.all("address") == [(f"{site}/a", True), (f"{site}/a/later", False)], page.told)
    check("title", page.all("title")[-1:] == [("Page A",)], page.told)
    check("one start and one end", (len(page.all("started")), page.all("finished")) == (1, [(True,)]), page.told)
    lists = [values for values in page.requests if values[0].endswith("master.m3u8")]
    check("requests of frames, with their page", lists and lists[0][3].startswith("http://frame.test"), page.requests)
    check("the User-Agent is Chromium's", all("Qt" not in agent and "Chrome/" in agent for _, _, agent in asked), asked[:1])
    check("page.js answers", any(isinstance(told, dict) and told.get("players") for told in page.ask(f"({page_script()})()(true)")))
    # The app's own things are drawn over the page
    check("drawn under the app's things", window.grabWindow().pixelColor(20, 20).name() == "#00ff00")

    # Blocking
    top, inner = look(page)
    check("nothing is blocked without lists", top[:2] == ["loaded", 1] and top[4] == "block", top)
    browser.block_with(Blocking(Lists(), ()))  # type: ignore[arg-type]
    begun = len(asked)
    page.go(f"{site}/a")
    top, inner = look(page)
    for where, state in (("page", top), ("frame", inner)):
        check(f"a stand-in in the {where}", state[0] == "loaded" and not state[1], state)
        check(f"other scripts stopped in the {where}", state[2] == "error", state)
        check(f"an empty picture in the {where}", state[3] == "loaded", state)
        check(f"ads hidden in the {where}", state[4:6] == ["none", "none"], state)
    check("no request reached the ads", not any(host == "ads.test" for host, _, _ in asked[begun:]), asked[begun:])
    browser.block_with(Blocking(Lists(), ("site.test",)))  # type: ignore[arg-type]
    page.go(f"{site}/a")
    for state in look(page):
        check("an allowed site keeps its ads", state[:2] == ["loaded", 1] and state[4] == "block", state)
    browser.block_with(Blocking(Lists(), ()))  # type: ignore[arg-type]
    for _ in range(4):
        page.go(f"{site}/b")
        check("a site's script is always there", page.ask("window.siteScript")[:1] == [1])
        page.go(f"http://other.test:{port}/b")
        check("and only there", page.ask("window.siteScript")[:1] == [None])

    # Going places
    page.go("http://nowhere.invalid/")
    check("a name nobody has", page.all("unresolved") and page.all("finished") == [(False,)], page.told)
    page.go(f"{site}/go")
    check("a redirect is one page", page.all("address") == [(f"http://second.test:{port}/b", True)], page.told)
    page.told.clear()
    page.view.back()
    check("back", wait(5000, lambda: page.all("address")), page.told)
    page.go("mailto:someone@site.test", 300)
    check("no other programs", not page.all("address"), page.told)

    # Clicks
    def click(name: str, modifier: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
        page.told.clear()
        x, y = page.ask(f"(b => b ? [b.x + b.width / 2, b.y + b.height / 2] : null)"
                        f"(document.getElementById('{name}')?.getBoundingClientRect())")[0]
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, modifier, QPoint(int(x), int(y)))

    page.go(f"{site}/a", 600)
    click("other")
    check("a new window", wait(3000, lambda: page.all("new_window")) and page.all("new_window") == [(f"{site}/other", True, False)], page.told)
    click("other", Qt.KeyboardModifier.ControlModifier)
    check("a tab behind", wait(3000, lambda: page.all("new_window")) and page.all("new_window") == [(f"{site}/other", True, True)], page.told)
    click("file")
    check("a file", wait(3000, lambda: page.all("file_offered")) and page.all("file_offered") == [(f"{site}/file.mp4", "video/mp4")], page.told)
    click("full")
    check("fullscreen", wait(3000, lambda: page.all("fullscreen") == [(True,)]), page.told)
    asks: list[int] = []
    place.leaving.connect(lambda: asks.append(1))
    place.fill_screen(page.view, "Page A")
    wait(300)
    QTest.keyClick(place._full, Qt.Key.Key_Escape)
    check("Escape asks to leave", asks == [1])
    page.view.run("document.exitFullscreen()")
    check("fullscreen ends", wait(3000, lambda: page.all("fullscreen") == [(True,), (False,)]), page.told)
    place.leave_screen(page.view)
    check("the page is back", page.view._item.parentItem() is place.target and page.view._item.width() == 1000)
    page.view.focus(1)
    check("the page has the keyboard", page.view._item.hasFocus())
    place.take_keyboard()
    check("the app has it back", not page.view._item.hasFocus())

    # Cookies and what a profile keeps
    page.go(f"{site}/set")
    jar: list[Any] = []
    page.view.cookies("", jar.extend)
    check("cookies", wait(4000, lambda: jar) and any((c.name, c.value, c.domain) == ("sid", "abc", "www.site.test") and c.expires > 0 for c in jar), jar)
    for address, count in ((f"{site}/x", 1), (f"http://other.test:{port}/", 0)):
        jar = []
        page.view.cookies(address, jar.extend)
        check(f"cookies for {address}", len(jar) == count, jar)
    done: list[int] = []
    page.view.forget_cookies(lambda cookie: cookie.name == "sid", lambda: done.append(1))
    jar = []
    page.view.cookies("", jar.extend)
    check("a cookie is forgotten", done and not jar, jar)
    private: Any = browser_engine.make_browser(root / "private", True, lambda: exits.append("private"))
    hidden = Page(private, place.target)
    hidden.go(f"{site}/show", 300)
    check("Incognito knows nothing", hidden.all("title")[-1:] == [("null",)], hidden.told)
    check("and writes nothing", not (root / "private").exists())
    private.close()
    check("Incognito ends", wait(5000, lambda: "private" in exits), exits)
    page.told.clear()
    page.view.navigate("chrome://kill")  # not "crash": a system that saves crash dumps tells of it much later
    check("a page's process that ends is told", wait(20_000, lambda: page.all("crashed") == [(False,)]), page.told)
    check("everything is in the profile's folder", (root / "normal" / "History").is_file()
          and not [path for path in Path.home().rglob("QtWebEngine") if path.is_dir()], list(Path.home().rglob("QtWebEngine")))
    browser.close()
    check("a browser ends", wait(5000, lambda: "normal" in exits), exits)
    shutil.rmtree(root / "normal")
    browser = browser_engine.make_browser(root / "normal", False, lambda: None)
    page = Page(browser, place.target)
    page.go(f"{site}/show", 300)
    check("its profile starts anew", page.all("title")[-1:] == [("null",)], page.told)
    browser.wait_closed(1)
    window.close()
    app.processEvents()
    shutil.rmtree(root, ignore_errors=True)
    print("FAILED" if failed else "PASSED", flush=True)


if __name__ == "__main__":
    main()
