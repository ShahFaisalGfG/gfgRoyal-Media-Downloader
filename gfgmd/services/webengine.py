# webengine.py - Qt WebEngine, the Browser's engine on Linux, behind the same classes as webview2.py
#
# Its pages are items in QML's scene (qml/engine/WebPage.qml), and it runs in the app's own process, with Chromium's
# helpers beside it. Importing this loads Chromium, so browser_engine.py waits with that for the first browser.
# Everything here runs on the GUI thread, the checks of every request included.

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import re
import secrets
import sys
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import shiboken6
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QLocale, QMetaObject, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QColor
from PySide6.QtNetwork import QNetworkCookie, QNetworkProxy, QNetworkProxyFactory
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtWebEngineCore import (QWebEngineGlobalSettings, QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor,
                                     QWebEngineUrlRequestJob, QWebEngineUrlScheme, QWebEngineUrlSchemeHandler)
from PySide6.QtWebEngineQuick import QQuickWebEngineProfile

from gfgmd.core.block_engine import BLOCKED
from gfgmd.core.page_media import Cookie
from gfgmd.services.page_blocker import NOTHING, Blocking, hiding_script, origin_of
from gfgmd.services.web_page import WebViewError, WebViewEvents, page_script
from gfgmd.utils.helpers import resource_path
from gfgmd.utils.logging import write_log

_NO_START = "The browser couldn't start."
_NO_SANDBOX = "This system blocks the Browser's sandbox. Install the app's .deb package, which allows it."
_ROOT = "The Browser doesn't open for the root account. Start the app as an ordinary user."
_ENGINE = "gfgmd/qml/engine"

# What a blocked file is replaced with comes from an address of this scheme, which no page's rules keep out.
_STAND_IN = b"stand-in"
_EMPTY = {"image": ("image/gif", b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,"
                                 b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"),
          "subdocument": ("text/html", b"<!doctype html>")}

_Type = QWebEngineUrlRequestInfo.ResourceType
# How filter lists name what a page asks for; anything else is "other".
_KINDS = {
    _Type.ResourceTypeSubFrame: "subdocument", _Type.ResourceTypeNavigationPreloadSubFrame: "subdocument",
    _Type.ResourceTypeStylesheet: "stylesheet", _Type.ResourceTypeScript: "script", _Type.ResourceTypeImage: "image",
    _Type.ResourceTypeFavicon: "image", _Type.ResourceTypeFontResource: "font", _Type.ResourceTypeObject: "object",
    _Type.ResourceTypePluginResource: "object", _Type.ResourceTypeMedia: "media", _Type.ResourceTypeWorker: "script",
    _Type.ResourceTypeSharedWorker: "script", _Type.ResourceTypeServiceWorker: "script",
    _Type.ResourceTypeXhr: "xmlhttprequest", _Type.ResourceTypePing: "ping", _Type.ResourceTypeCspReport: "csp_report",
    _Type.ResourceTypeWebSocket: "websocket",
}
_WHOLE_PAGES = (_Type.ResourceTypeMainFrame, _Type.ResourceTypeNavigationPreloadMainFrame)

_LOAD_STARTED, _LOAD_STOPPED, _LOAD_SUCCEEDED, _LOAD_FAILED = range(4)
_NAME_NOT_RESOLVED = -105
_MOST_SITES = 40  # whose scripts a profile keeps ready
_COOKIES_MS = 1500  # how long a new profile takes to tell its cookies
_CLOSED_MS = 400  # and an ended one to let go of its files

# Begins what the app's scripts say in the console, so that no page can speak for them.
_SPEAKING = "const log = console.log.bind(console);"


# ── Starting ─────────────────────────────────────────────────────────────────

def _register_scheme() -> None:
    scheme = QWebEngineUrlScheme(_STAND_IN)
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Path)
    flags = QWebEngineUrlScheme.Flag
    scheme.setFlags(flags.SecureScheme | flags.CorsEnabled | flags.ContentSecurityPolicyIgnored | flags.FetchApiAllowed)
    QWebEngineUrlScheme.registerScheme(scheme)


_register_scheme()  # has to happen before the first profile


def _is_root() -> bool:
    return sys.platform != "win32" and os.geteuid() == 0


def has_sandbox() -> bool:
    """Whether Chromium can lock its pages in: some systems, Ubuntu among them, allow that only to programs they
    know, and Chromium ends the whole app without it. Tried as Chromium does, in a process of its own."""
    if sys.platform == "win32":
        return True
    if os.environ.get("QTWEBENGINE_DISABLE_SANDBOX") == "1" or "--no-sandbox" in os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", ""):
        return True
    if _is_root():
        return False  # Chromium refuses to start
    user_space, process_space = 0x10000000, 0x20000000
    libc = ctypes.CDLL(None, use_errno=True)
    maps = f"0 {os.getuid()} 1".encode()
    child = os.fork()
    if not child:
        status = 1
        try:
            if libc.unshare(user_space | process_space) == 0:
                for name, text in ((b"setgroups", b"deny"), (b"uid_map", maps)):
                    handle = os.open(b"/proc/self/" + name, os.O_WRONLY)
                    os.write(handle, text)
                    os.close(handle)
                status = 0 if libc.chroot(b"/proc/self/fdinfo") == 0 else 1
        finally:
            os._exit(status)
    return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0


def _set_network(proxy: str, dns: str) -> None:
    """The proxy ("" for the system's) and the DNS server ("" for the system's), which the whole process shares."""
    if proxy:
        parts = urlsplit(proxy)
        kind = QNetworkProxy.ProxyType.Socks5Proxy if parts.scheme.startswith("socks") else QNetworkProxy.ProxyType.HttpProxy
        QNetworkProxy.setApplicationProxy(QNetworkProxy(kind, parts.hostname or "", parts.port or (
            1080 if parts.scheme.startswith("socks") else 443 if parts.scheme == "https" else 80)))
    else:
        QNetworkProxyFactory.setUseSystemConfiguration(True)
    mode = QWebEngineGlobalSettings.DnsMode()
    mode.secureMode = (QWebEngineGlobalSettings.SecureDnsMode.SecureOnly if dns
                       else QWebEngineGlobalSettings.SecureDnsMode.SystemOnly)
    mode.serverTemplates = dns.split() if dns else []
    if not QWebEngineGlobalSettings.setDnsMode(mode) and dns:
        raise WebViewError("The Browser couldn't be set to use the DNS server in Preferences.")


class _StandIns(QWebEngineUrlSchemeHandler):
    """Gives pages what a blocked file is replaced with, so that they go on as if it had come."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._files: dict[str, tuple[str, bytes]] = {}

    def address(self, kind: str, content: bytes) -> QUrl:
        """Where a replacement is found."""
        name = hashlib.sha256(kind.encode() + content).hexdigest()[:24]
        self._files[name] = kind, content
        return QUrl(f"{_STAND_IN.decode()}:{name}")

    def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:  # noqa: N802 - Qt's name
        kind, content = self._files.get(job.requestUrl().path(), ("", b""))
        if not kind:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        asker = job.initiator()
        allowed = origin_of(asker.toString()) if asker.scheme() in ("https", "http") else "*"
        job.setAdditionalResponseHeaders({QByteArray(b"Access-Control-Allow-Origin"): QByteArray(allowed.encode())})
        body = QBuffer(job)
        body.setData(content)
        body.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(kind.encode(), body)


class _Requests(QWebEngineUrlRequestInterceptor):
    """Hears of every request of a profile before it leaves."""

    def __init__(self, heard: Callable[[QWebEngineUrlRequestInfo], None], parent: QObject) -> None:
        super().__init__(parent)
        self._heard = heard

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:  # noqa: N802 - Qt's name
        self._heard(info)


# ── The browser ──────────────────────────────────────────────────────────────

class Browser:
    """One browser, with its profile in a folder of its own, for any number of pages.

    A `private` one keeps everything in memory. `proxy` is "scheme://server:port", and `dns` a server as Chromium's
    settings write it, which is then the only one asked ("" for both: the system's own). `exited` says when the
    profile's files are free again, after close().
    """

    process = 0  # it has none of its own

    def __init__(self, profile: Path, private: bool, exited: Callable[[], None] = lambda: None, proxy: str = "",
                 dns: str = "") -> None:
        if not has_sandbox():
            raise WebViewError(_ROOT if _is_root() else _NO_SANDBOX)
        _set_network(proxy, dns)
        self._exited = exited
        self._views: list[WebView] = []
        self._closed = False
        self.word = secrets.token_hex(16)
        self.profile = QQuickWebEngineProfile()  # in memory only
        if not private:
            # Its folder before anything is kept: named at once, it would begin in a folder of Qt's choosing.
            profile.mkdir(parents=True, exist_ok=True)
            self.profile.setPersistentStoragePath(str(profile))
            self.profile.setCachePath(str(profile / "cache"))
            self.profile.setStorageName(profile.name)
            self.profile.setOffTheRecord(False)
            self.profile.setPersistentCookiesPolicy(QQuickWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        # Qt's own User-Agent names Qt: without that it is Chromium's.
        self.user_agent = re.sub(r"QtWebEngine/\S+ ", "", self.profile.httpUserAgent())
        self.profile.setHttpUserAgent(self.user_agent)
        self.profile.setHttpAcceptLanguage(",".join(QLocale.system().uiLanguages()))
        self._stand_ins = _StandIns(self.profile)
        self.profile.installUrlSchemeHandler(_STAND_IN, self._stand_ins)
        self._requests = _Requests(self._asked, self.profile)
        self.profile.setUrlRequestInterceptor(self._requests)
        self._helper: QObject | None = None  # WebProfile.qml
        self._blocking: Blocking | None = None
        self._sites: OrderedDict[str, bool] = OrderedDict()  # looked up already, and whether there is a script for it
        self._cookies: dict[tuple[str, str, str], QNetworkCookie] = {}
        self._cookies_told = QTimer(self.profile)
        self._cookies_told.setSingleShot(True)
        self._cookies_told.setInterval(_COOKIES_MS)
        store = self.profile.cookieStore()
        store.cookieAdded.connect(self._cookie_added)
        store.cookieRemoved.connect(self._cookie_removed)
        store.loadAllCookies()
        self._cookies_told.start()

    def open(self, place: QQuickItem | None, events: WebViewEvents) -> WebView:
        """A new page in an item of the app's."""
        context = QQmlEngine.contextForObject(place) if place is not None else None
        if place is None or context is None or self._closed:
            raise WebViewError(_NO_START)
        engine = context.engine()
        if self._helper is None:
            self._helper = _make(engine, "WebProfile.qml", {"profile": self.profile})
            self._helper.setParent(self.profile)
            self._helper.fileOffered.connect(self._file_offered)  # type: ignore[attr-defined]
            self._put_general_scripts()
        item = _make(engine, "WebPage.qml", {"profile": self.profile})
        assert isinstance(item, QQuickItem)
        view = WebView(self, item, place, events)
        self._views.append(view)
        return view

    # ── Its scripts ──────────────────────────────────────────────────────────

    def _put_general_scripts(self) -> None:
        """page.js in the page's own world, and beside it the script that hides ads."""
        word = json.dumps(self.word)
        self._put("page", f"(() => {{ {_SPEAKING} if (window === window.top) log({word} + 'o');"
                          f" ({page_script()})(text => log({word} + 't' + text)); }})()", True)
        self._put("hide", hiding_script(f"(() => {{ {_SPEAKING} return (...told) => log({word} + 'h' + JSON.stringify(told)); }})()"),
                  False)

    def _put(self, name: str, code: str, in_page: bool) -> None:
        self._helper.put(name, code, in_page)  # type: ignore[union-attr]

    def prepare(self, address: str) -> None:
        """A page or a frame is about to open: have what the lists hold for its site run there. The profile keeps
        it, because a page's own scripts can come too late for a page that gets a process of its own."""
        origin = origin_of(address)
        if self._blocking is None or not origin or self._helper is None:
            return
        if origin in self._sites:
            self._sites.move_to_end(origin)
            return
        code = self._blocking.script(address)
        self._sites[origin] = bool(code)
        if code:
            self._put(origin, code, True)
        if sum(self._sites.values()) > _MOST_SITES or len(self._sites) > 10 * _MOST_SITES:
            oldest, has_script = self._sites.popitem(last=False)
            if has_script:
                self._helper.drop(oldest)  # type: ignore[attr-defined]

    def block_with(self, blocking: Blocking | None) -> None:
        """Block with these lists and allowed sites from now on; None for nothing."""
        for origin, has_script in self._sites.items():
            if has_script and self._helper is not None:
                self._helper.drop(origin)  # type: ignore[attr-defined]
        self._sites.clear()
        self._blocking = blocking

    def hidden(self, told: str, origin: str, page: str) -> str:
        """What is hidden in a frame (Blocking.hidden)."""
        return self._blocking.hidden(told, origin, page) if self._blocking is not None else NOTHING

    # ── What its pages ask for ───────────────────────────────────────────────

    def _asked(self, info: QWebEngineUrlRequestInfo) -> None:
        """A request: stop it, give the page a stand-in, or let it pass and tell the page's tab."""
        address = _address(info.requestUrl())
        if not address.startswith(("https://", "http://", "wss://", "ws://")):
            return
        whole = info.resourceType() in _WHOLE_PAGES
        page = _address(info.firstPartyUrl())
        if not whole and self._blocking is not None:
            kind = _KINDS.get(info.resourceType(), "other")
            answer = self._blocking.answer(address, page, kind, bytes(info.requestMethod().data()).decode("latin-1"))
            if answer:
                self._replace(info, answer, kind)
                return
        asked = {bytes(name.data()).lower(): bytes(value.data()).decode("latin-1") for name, value in info.httpHeaders().items()}
        for view in list(self._views):
            if view.asks(address if whole else page, whole):
                view.tell_request(address, asked.get(b"referer", ""), asked.get(b"origin", ""))

    def _replace(self, info: QWebEngineUrlRequestInfo, answer: str, kind: str) -> None:
        if answer != BLOCKED:
            about, _comma, content = answer.removeprefix("data:").partition(",")
            info.redirect(self._stand_ins.address(about.partition(";")[0], base64.b64decode(content)))
        elif kind in _EMPTY:  # nothing there, rather than the mark of a missing picture or an error page in a frame
            info.redirect(self._stand_ins.address(*_EMPTY[kind]))
        else:
            info.block(True)

    def _file_offered(self, page: QQuickItem | None, address: str, kind: str) -> None:
        view = next((view for view in self._views if view.shows(page)), None)
        if view is not None:
            view.events.file_offered(address, kind)

    # ── Its cookies ──────────────────────────────────────────────────────────

    def _cookie_added(self, cookie: QNetworkCookie) -> None:
        cookie = QNetworkCookie(cookie)  # the one given lasts only as long as this call
        self._cookies[_name_of(cookie)] = cookie

    def _cookie_removed(self, cookie: QNetworkCookie) -> None:
        self._cookies.pop(_name_of(cookie), None)

    def with_cookies(self, run: Callable[[dict[tuple[str, str, str], QNetworkCookie]], None]) -> None:
        """run(all cookies), once a new profile has told them."""
        if self._cookies_told.isActive():
            QTimer.singleShot(self._cookies_told.remainingTime() + 1, self.profile, lambda: run(dict(self._cookies)))
        else:
            run(dict(self._cookies))

    def forget_cookie(self, cookie: QNetworkCookie) -> None:
        self.profile.cookieStore().deleteCookie(cookie)
        self._cookies.pop(_name_of(cookie), None)

    # ── Ending ───────────────────────────────────────────────────────────────

    def forget(self, view: WebView) -> None:
        """A page has closed."""
        if view in self._views:
            self._views.remove(view)

    def close(self) -> None:
        """End every page and the profile. `exited` follows once its files are free."""
        if self._closed:
            return
        self._closed = True
        self._blocking = None
        for view in list(self._views):
            view.close()
        self._helper = None
        QTimer.singleShot(0, self._delete)  # not within an event of its own

    def _delete(self) -> None:
        if shiboken6.isValid(self.profile):
            WebView.delete_closed()  # its pages have to go first
            shiboken6.delete(self.profile)
            QTimer.singleShot(_CLOSED_MS, self._exited)

    def wait_closed(self, _seconds: float) -> None:
        """At quit, when no timer runs anymore: end it now."""
        for view in list(self._views):
            view.close()
        self._delete()


# ── A page ───────────────────────────────────────────────────────────────────

class WebView:
    """One web page in an item of the app's. Nothing works until events.ready has been called."""

    _closing: list[QQuickItem] = []

    def __init__(self, browser: Browser, item: QQuickItem, place: QQuickItem, events: WebViewEvents) -> None:
        self._browser = browser
        self._item: QQuickItem | None = item
        self.events = events
        self._opening = ""  # the address on its way, until its page is there
        self._new = False  # the next address told is a new page's
        self._answers: dict[int, tuple[list[str], int, Callable[[list[str]], None]]] = {}
        self._asked = 0
        item.setParentItem(place)
        item.setVisible(False)
        page: Any = item
        page.said.connect(self._on_said)
        page.answered.connect(self._on_answered)
        page.navigating.connect(self._on_navigating)
        page.loaded.connect(self._on_loaded)
        page.windowAsked.connect(lambda address, clicked, behind: self.events.new_window(address, clicked, clicked and behind))
        page.filled.connect(lambda on: self.events.fullscreen(on))
        page.stopped.connect(lambda: self.events.crashed(False))
        page.urlChanged.connect(self._on_address)
        page.titleChanged.connect(self._on_title)
        page.canGoBackChanged.connect(self._on_history)
        page.canGoForwardChanged.connect(self._on_history)
        page.recentlyAudibleChanged.connect(lambda *_sounds: self.events.sounded(self.sounds))
        QTimer.singleShot(0, item, lambda: self.events.ready())

    # ── What the page does ───────────────────────────────────────────────────

    def _on_navigating(self, address: str, whole: bool) -> None:
        self._browser.prepare(address)
        if whole:
            self._opening = address

    def _on_loaded(self, status: int, address: str, code: int) -> None:
        if status == _LOAD_STARTED:
            self._new = True
            self._opening = self._opening or address
            self.events.started(address)
            return
        if self._new and status == _LOAD_SUCCEEDED:  # a page without scripts, such as a PDF
            self._arrive()
        self._opening = ""
        self._new = False
        self.events.finished(status == _LOAD_SUCCEEDED)
        if status == _LOAD_FAILED and code == _NAME_NOT_RESOLVED:
            self.events.unresolved()

    def _arrive(self) -> None:
        """Another page has taken the last one's place."""
        self._opening = ""
        self._new = False
        self.events.address(self.address, True)
        self._on_title()

    def _on_address(self) -> None:
        if not self._new and not self._opening and self._item is not None:
            self.events.address(self.address, False)

    def _on_title(self) -> None:
        if self._item is not None and not self._new:
            self.events.title(str(self._item.property("title")))

    def _on_history(self) -> None:
        if self._item is not None:
            self.events.history(bool(self._item.property("canGoBack")), bool(self._item.property("canGoForward")))

    def _on_said(self, text: str) -> None:
        """Something was written to the page's console; only the app's scripts know the word."""
        if not text.startswith(self._browser.word):
            return
        kind, told = text[len(self._browser.word)], text[len(self._browser.word) + 1:]
        if kind == "o":
            self._arrive()
        elif kind == "t":
            self.events.said(told)
        elif kind == "h":
            frame, origin, names = json.loads(told)
            found = self._browser.hidden(names, origin, self.address)
            if found:
                self._call("runInFrames", f"window.blockAnswer && blockAnswer({json.dumps(frame)}, {json.dumps(found)})")

    @property
    def address(self) -> str:
        """The address of the page, or of the one that is on its way."""
        return _address(self._item.property("url")) if self._item is not None else ""

    def shows(self, item: QQuickItem | None) -> bool:
        """Whether this is the page of an item."""
        return item is not None and item is self._item

    def asks(self, page: str, whole: bool) -> bool:
        """Whether a request is this page's: Qt tells only the page's address with it, or for a new page its own."""
        return bool(page) and page == (self._opening if whole else self.address)

    def tell_request(self, address: str, referer: str, origin: str) -> None:
        """The page asked for a file. Qt doesn't tell of the answer, so its status and type stay open."""
        self.events.response(address, 0, "", referer, origin)

    # ── What the app asks of it ──────────────────────────────────────────────

    def _call(self, name: str, *values: Any) -> Any:
        return getattr(self._item, name)(*values) if self._item is not None else None

    def navigate(self, address: str) -> bool:
        """Open an address; False when it isn't one."""
        url = QUrl(address)
        if self._item is None or not url.isValid() or not url.scheme():
            return False
        if self.address == _address(url):
            self.reload()
        else:
            self._opening = _address(url)
            self._item.setProperty("url", url)
        return True

    def back(self) -> None:
        self._invoke("goBack")

    def forward(self) -> None:
        self._invoke("goForward")

    def reload(self) -> None:
        self._invoke("reload")

    def stop(self) -> None:
        self._invoke("stop")

    def _invoke(self, name: str) -> None:
        if self._item is not None:
            QMetaObject.invokeMethod(self._item, name)

    def run(self, script: str) -> None:
        """Run a script in the page, without its result."""
        self._call("run", script)

    def ask_frames(self, script: str, answer: Callable[[list[str]], None]) -> None:
        """Run a script in the page and each of its frames; answer(their results as JSON text)."""
        self._asked += 1
        asked = self._asked
        self._answers[asked] = [], 0, answer
        frames = int(self._call("askFrames", asked, script) or 0)
        if not frames:
            del self._answers[asked]
            answer([])
        elif asked in self._answers:
            self._answers[asked] = self._answers[asked][0], frames, answer

    def _on_answered(self, asked: int, text: str) -> None:
        if asked not in self._answers:
            return
        results, frames, answer = self._answers[asked]
        results.append(text)
        if len(results) == frames:
            del self._answers[asked]
            answer(results)

    def cookies(self, address: str, answer: Callable[[list[Cookie]], None]) -> None:
        """answer(the cookies the browser would send to an address, or with "" all its profile holds)."""
        self._browser.with_cookies(lambda cookies: answer(
            [cookie for cookie in map(_read_cookie, cookies.values()) if not address or _is_sent(cookie, address)]))

    def forget_cookies(self, meant: Callable[[Cookie], bool], done: Callable[[], None]) -> None:
        """Delete the profile's cookies that are `meant`."""
        def told(cookies: dict[tuple[str, str, str], QNetworkCookie]) -> None:
            for cookie in cookies.values():
                if meant(_read_cookie(cookie)):
                    self._browser.forget_cookie(cookie)
            done()

        self._browser.with_cookies(told)

    def clear_data(self, _done: Callable[[bool], None]) -> bool:
        """False: Qt forgets cookies and the cache, but no site's own data. The browser has to end for that."""
        return False

    def set_bounds(self, x: int, y: int, width: int, height: int) -> None:
        """Place the page in its item."""
        if self._item is not None:
            self._item.setX(x)
            self._item.setY(y)
            self._item.setWidth(width)
            self._item.setHeight(height)

    def set_visible(self, visible: bool) -> None:
        """Show or hide the page; a hidden one plays on but stops drawing."""
        if self._item is not None:
            self._item.setVisible(visible)

    def moved(self) -> None:
        """The app's window moved, which an item in it needn't be told."""

    def set_background(self, red: int, green: int, blue: int) -> None:
        """The colour shown until a page draws its own."""
        if self._item is not None:
            self._item.setProperty("backgroundColor", QColor(red, green, blue))

    def set_dark(self, dark: bool) -> None:
        """Darken the pages of sites that have no dark look; which look sites are asked for is the desktop's choice."""
        self._call("turnDark", dark)

    def set_muted(self, muted: bool) -> None:
        if self._item is not None:
            self._item.setProperty("audioMuted", muted)

    def focus(self, tab: int = 0) -> None:
        """Give the page the keyboard: where it was, or its first (1) or last (-1) control, as Tab does."""
        if self._item is not None:
            reasons = Qt.FocusReason
            self._item.forceActiveFocus(reasons.TabFocusReason if tab > 0 else reasons.BacktabFocusReason if tab < 0
                                        else reasons.OtherFocusReason)

    def move_to(self, place: QQuickItem) -> None:
        """Show the page in another item (a fullscreen video's window)."""
        if self._item is not None:
            self._item.setParentItem(place)

    @property
    def user_agent(self) -> str:
        """The User-Agent its pages see."""
        return self._browser.user_agent

    @property
    def sounds(self) -> bool:
        """Whether the page is making sound."""
        return self._item is not None and bool(self._item.property("recentlyAudible"))

    def close(self) -> None:
        """End the page."""
        item, self._item = self._item, None
        if item is None:
            return
        self._browser.forget(self)
        self._answers.clear()
        item.setVisible(False)
        self._closing.append(item)
        QTimer.singleShot(0, WebView.delete_closed)  # not within an event of its own

    @classmethod
    def delete_closed(cls) -> None:
        """Delete the items of closed pages."""
        closing, cls._closing = cls._closing, []
        for item in closing:
            if shiboken6.isValid(item):
                shiboken6.delete(item)


def _make(engine: QQmlEngine, name: str, properties: dict[str, Any]) -> QObject:
    """An object from one of the engine's QML files."""
    component = QQmlComponent(engine, QUrl.fromLocalFile(resource_path(f"{_ENGINE}/{name}")))
    made = component.createWithInitialProperties(properties)
    if made is None:
        write_log(f"The Browser's {name} doesn't load: {component.errorString()}", "critical")
        raise WebViewError(_NO_START)
    QQmlEngine.setObjectOwnership(made, QQmlEngine.ObjectOwnership.CppOwnership)
    component.setParent(made)  # Python would delete the two together
    return made


def _address(url: QUrl) -> str:
    return bytes(url.toEncoded().data()).decode("ascii", "replace")


def _name_of(cookie: QNetworkCookie) -> tuple[str, str, str]:
    return bytes(cookie.name().data()).decode("latin-1"), cookie.domain(), cookie.path()


def _read_cookie(cookie: QNetworkCookie) -> Cookie:
    name, domain, path = _name_of(cookie)
    expires = -1 if cookie.isSessionCookie() else cookie.expirationDate().toSecsSinceEpoch()
    return Cookie(name, bytes(cookie.value().data()).decode("latin-1"), domain, path or "/", cookie.isSecure(), expires)


def _is_sent(cookie: Cookie, address: str) -> bool:
    """Whether a request to an address carries a cookie."""
    parts = urlsplit(address)
    host, domain = parts.hostname or "", cookie.domain.lstrip(".")
    here = host == domain or cookie.domain.startswith(".") and host.endswith(f".{domain}")
    path = parts.path or "/"
    within = path == cookie.path or path.startswith(cookie.path.rstrip("/") + "/")
    return here and within and (parts.scheme == "https" or not cookie.secure)
