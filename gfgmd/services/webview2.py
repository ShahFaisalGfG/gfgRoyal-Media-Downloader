# webview2.py - Microsoft Edge WebView2, driven through its COM interfaces with ctypes
#
# Qt's own QtWebView shows a WebView2 page but tells the app nothing about the requests the page makes,
# and has no private profiles. This module calls the same runtime directly, through WebView2Loader.dll.
#
# Everything here runs on the GUI thread: WebView2 belongs to the thread that made it and answers through
# that thread's message loop, which Qt runs. The slot numbers and interface IDs are those of WebView2.h in
# the Microsoft.Web.WebView2 1.0.4443.33 package; published interfaces never change.

from __future__ import annotations

import ctypes
import json
import os
import secrets
import sys
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

from gfgmd.core.page_media import Cookie
from gfgmd.utils.helpers import resource_path
from gfgmd.utils.logging import write_log

LOADER = "gfgmd/assets/webview2/WebView2Loader.dll"
PAGE_SCRIPT = "gfgmd/assets/page.js"

_S_OK = 0
_E_NOINTERFACE = -2147467262
_E_OUTOFMEMORY = -2147024882
_RPC_E_CHANGED_MODE = -2147417850

_PTR = ctypes.c_void_p
_BOOL = wintypes.BOOL
_STR = wintypes.LPCWSTR
_OUT = ctypes.POINTER(ctypes.c_void_p)

_IUNKNOWN = "00000000-0000-0000-c000-000000000046"
_ENVIRONMENT5 = "319e423d-e0d7-4b8d-9254-ae9475de9b17"
_ENVIRONMENT10 = "ee0eb9df-6f12-46ce-b53f-3f47b9c928e0"
_CONTROLLER2 = "c979903e-d4ca-4228-92eb-47ee3fa96eab"
_VIEW_13 = "f75f09a8-667e-4983-88d6-c8773f315e84"
_VIEW_18 = "7a626017-28be-49b2-b865-3ba2b3522d90"
_SETTINGS2 = "ee9a0f68-f46c-4e32-ac23-ef8cac224d2a"
_SETTINGS4 = "cb56846c-4168-4d53-b04f-03b6d6796ff2"
_PROFILE2 = "fa740d4b-5eae-4344-a8ad-74be31925397"
_PROFILE7 = "7b4c7906-a1aa-4cb4-b723-db09f813d541"
_OPTIONS = "2fde08a8-1e9a-4766-8c05-95a9ceb9d1c5"
_OPTIONS6 = "57d29cc3-c84f-42a0-b0e2-effbd5e179de"
_FRAME2 = "7a6a5834-d185-4dbf-b63f-4a9bc43107d4"
_FRAME7 = "3598cfa2-d85d-5a9f-9228-4dde1f59ec64"

_PERMISSION_AUTOPLAY = 9
_PERMISSION_DENY = 2
_KEY_DOWN, _SYSTEM_KEY_DOWN = 0, 2
_BROWSER_EXITED, _PAGE_EXITED = 0, 1
_FOCUS_PROGRAMMATIC, _FOCUS_NEXT, _FOCUS_PREVIOUS = 0, 1, 2
_LIGHT, _DARK = 1, 2
_NAME_NOT_RESOLVED = 13
_MENU_LINE = 3
# What the runtime calls every entry an extension added to a page's menu, whatever its label is.
_EXTENSION_ITEM = "extension"
# What the runtime takes command-line switches from while it starts.
_SWITCHES = "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"
# The runtime the options need at least, as Microsoft's own code states it.
_OLDEST_RUNTIME = "100.0.1185.36"
# Ghostery reports each installation before it can be told not to, and Incognito would be one every time.
_UNREACHABLE = '--host-resolver-rules="MAP d.ghostery.com ~NOTFOUND"'


_NO_START = "The browser couldn't start."
_TOO_OLD = "Update Microsoft Edge WebView2 to use the browser."


class WebViewError(RuntimeError):
    """The browser couldn't be started; the message is plain enough to show."""


def _ignore(*_args: Any) -> None:
    return None


@dataclass
class WebViewEvents:
    """What a page tells the app; each is called on the GUI thread."""

    ready: Callable[[], None] = _ignore
    failed: Callable[[str], None] = _ignore
    crashed: Callable[[bool], None] = _ignore  # the whole browser ended (True), or only the page
    address: Callable[[str, bool], None] = _ignore  # and whether it is a new page, not a place in the same one
    title: Callable[[str], None] = _ignore
    history: Callable[[bool, bool], None] = _ignore  # whether the page can go back, and forward
    started: Callable[[str], None] = _ignore
    finished: Callable[[bool], None] = _ignore
    unresolved: Callable[[], None] = _ignore  # the page didn't open: the DNS gave no address for its site
    # Address, HTTP status, content type, and the request's own Referer and Origin.
    response: Callable[[str, int, str, str, str], None] = _ignore
    fullscreen: Callable[[bool], None] = _ignore
    new_window: Callable[[str, bool], None] = _ignore  # address, and whether a click asked for it
    file_offered: Callable[[str, str], None] = _ignore  # address and content type of a file the page would save
    key: Callable[[int], bool] = field(default=lambda _key: False)  # True when the app takes the key
    focused: Callable[[], None] = _ignore  # the page has the keyboard
    left: Callable[[bool], None] = _ignore  # Tab went past the page's last control (True), or before its first
    sounded: Callable[[bool], None] = _ignore  # the page began to make sound, or stopped
    said: Callable[[str], None] = _ignore  # what page.js tells by itself, from the page or one of its frames


# ── COM through ctypes ───────────────────────────────────────────────────────

class _Guid(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    @classmethod
    def of(cls, text: str) -> "_Guid":
        return cls.from_buffer_copy(UUID(text).bytes_le)


class _Color(ctypes.Structure):
    _fields_ = [("a", ctypes.c_ubyte), ("r", ctypes.c_ubyte), ("g", ctypes.c_ubyte), ("b", ctypes.c_ubyte)]


_prototypes: dict[tuple[Any, ...], Any] = {}


class _Com:
    """A COM pointer the app holds one reference to; release() it on the GUI thread, or use `with`."""

    __slots__ = ("ptr",)

    def __init__(self, ptr: int) -> None:
        self.ptr = ptr

    def __enter__(self) -> "_Com":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.release()

    def call(self, slot: int, types: tuple[Any, ...] = (), *args: Any) -> None:
        """Call the method in one slot of the call table; raises OSError when it reports a failure."""
        prototype = _prototypes.get(types)
        if prototype is None:
            prototype = _prototypes[types] = ctypes.WINFUNCTYPE(ctypes.HRESULT, _PTR, *types)
        table = ctypes.cast(self.ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        prototype(table[slot])(self.ptr, *args)

    def get(self, slot: int) -> "_Com":
        """The object a method returns."""
        out = ctypes.c_void_p()
        self.call(slot, (_OUT,), ctypes.byref(out))
        return _Com(out.value or 0)

    def number(self, slot: int, kind: Any = _BOOL) -> Any:
        """The number (or yes or no) a method returns."""
        out = kind()
        self.call(slot, (ctypes.POINTER(kind),), ctypes.byref(out))
        return out.value

    def text(self, slot: int, *args: str) -> str:
        """The text a method returns, with its memory given back."""
        out = ctypes.c_void_p()
        self.call(slot, (_STR,) * len(args) + (_OUT,), *args, ctypes.byref(out))
        return _take_text(out.value)

    def query(self, iid: str) -> Optional["_Com"]:
        """The object's other interface, or None when this version of the runtime hasn't got it."""
        out, guid = ctypes.c_void_p(), _Guid.of(iid)
        try:
            self.call(0, (_PTR, _OUT), ctypes.byref(guid), ctypes.byref(out))
        except OSError:
            return None
        return _Com(out.value) if out.value else None

    def add_ref(self) -> "_Com":
        """Keep a pointer that was only lent, as the arguments of an event are."""
        _count(self.ptr, 1)
        return self

    def release(self) -> None:
        ptr, self.ptr = self.ptr, 0
        if ptr:
            _count(ptr, 2)


def _count(ptr: int, slot: int) -> None:
    """AddRef (slot 1) or Release (slot 2)."""
    table = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    _COUNT(table[slot])(ptr)


def _take_text(address: Optional[int]) -> str:
    if not address:
        return ""
    try:
        return ctypes.wstring_at(address)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(ctypes.c_void_p(address))


# The app's own COM objects: one per callback given to WebView2. They all share one call table, because
# each callback interface has a single method whose arguments fit in two registers.

class _HandlerMemory(ctypes.Structure):
    _fields_ = [("table", ctypes.c_void_p)]


@dataclass
class _Handler:
    memory: _HandlerMemory
    iid: bytes
    run: Callable[[int, int], None]
    references: int = 1


_handlers: dict[int, _Handler] = {}


def _handler_query(this: int, iid: int, out: int) -> int:
    handler = _handlers.get(this)
    asked = ctypes.string_at(iid, 16)
    if handler is None or asked not in (handler.iid, UUID(_IUNKNOWN).bytes_le):
        ctypes.c_void_p.from_address(out).value = None
        return _E_NOINTERFACE
    handler.references += 1
    ctypes.c_void_p.from_address(out).value = this
    return _S_OK


def _handler_add(this: int) -> int:
    handler = _handlers.get(this)
    if handler is None:
        return 0
    handler.references += 1
    return handler.references


def _handler_release(this: int) -> int:
    handler = _handlers.get(this)
    if handler is None:
        return 0
    handler.references -= 1
    if handler.references <= 0:
        del _handlers[this]
    return max(handler.references, 0)


def _handler_invoke(this: int, first: Optional[int], second: Optional[int]) -> int:
    handler = _handlers.get(this)
    if handler is not None:
        try:
            handler.run(first or 0, second or 0)
        except Exception as error:  # an exception can't cross into WebView2; the log is where it can be read
            where = traceback.extract_tb(error.__traceback__)[-1]  # never its words, which can hold an address
            write_log(f"A browser page's event failed: {type(error).__name__} in {where.name}, line {where.lineno}", "critical")
    return _S_OK


if sys.platform == "win32":
    _COUNT = ctypes.WINFUNCTYPE(ctypes.c_ulong, _PTR)
    _OPTION = ctypes.WINFUNCTYPE(ctypes.c_long, _PTR, _PTR)
    _table_functions = (
        ctypes.WINFUNCTYPE(ctypes.c_long, _PTR, _PTR, _PTR)(_handler_query),
        _COUNT(_handler_add),
        _COUNT(_handler_release),
        ctypes.WINFUNCTYPE(ctypes.c_long, _PTR, _PTR, _PTR)(_handler_invoke),
    )
    _table = (ctypes.c_void_p * 4)(*(ctypes.cast(function, ctypes.c_void_p).value for function in _table_functions))


class _Callback:
    """Give WebView2 a Python function for the length of a `with`; WebView2 holds its own reference after."""

    def __init__(self, iid: str, run: Callable[[int, int], None]) -> None:
        memory = _HandlerMemory(ctypes.addressof(_table))
        self.address = ctypes.addressof(memory)
        _handlers[self.address] = _Handler(memory, UUID(iid).bytes_le, run)

    def __enter__(self) -> int:
        return self.address

    def __exit__(self, *_exc: object) -> None:
        _handler_release(self.address)


# The options a browser starts with: only that its pages may have extensions differs from the runtime's own.
# One object for the app's lifetime, in two interfaces, whose methods all do one of a few things.

def _give_text(text: str) -> Any:
    def give(_this: int, out: int) -> int:
        raw = (text + "\0").encode("utf-16-le")
        memory = ctypes.windll.ole32.CoTaskMemAlloc(ctypes.c_size_t(len(raw)))
        if not memory:
            return _E_OUTOFMEMORY
        ctypes.memmove(memory, raw, len(raw))
        ctypes.c_void_p.from_address(out).value = memory
        return _S_OK
    return _OPTION(give)


def _give_flag(on: bool) -> Any:
    def give(_this: int, out: int) -> int:
        _BOOL.from_address(out).value = on
        return _S_OK
    return _OPTION(give)


class _Options:
    """The COM object that turns extensions on."""

    def __init__(self) -> None:
        shared = (ctypes.WINFUNCTYPE(ctypes.c_long, _PTR, _PTR, _PTR)(self._query), _COUNT(lambda _this: 1),
                  _COUNT(lambda _this: 1))
        kept = _OPTION(lambda _this, _value: _S_OK)  # nobody sets one
        self._methods = (
            (*shared, _give_text(""), kept, _give_text(""), kept, _give_text(_OLDEST_RUNTIME), kept, _give_flag(False), kept),
            (*shared, _give_flag(True), kept))
        self._tables = tuple((ctypes.c_void_p * len(methods))(*(ctypes.cast(method, ctypes.c_void_p).value for method in methods))
                             for methods in self._methods)
        self._faces = tuple(ctypes.c_void_p(ctypes.addressof(table)) for table in self._tables)
        self.address, self._newer = (ctypes.addressof(face) for face in self._faces)

    def _query(self, _this: int, iid: int, out: int) -> int:
        asked = ctypes.string_at(iid, 16)
        face = (self.address if asked in (UUID(_OPTIONS).bytes_le, UUID(_IUNKNOWN).bytes_le)
                else self._newer if asked == UUID(_OPTIONS6).bytes_le else None)
        ctypes.c_void_p.from_address(out).value = face
        return _S_OK if face else _E_NOINTERFACE


@cache
def _options() -> _Options:
    ctypes.windll.ole32.CoTaskMemAlloc.restype = ctypes.c_void_p
    return _Options()


def _failure(code: int) -> int:
    """The HRESULT in a callback's first argument, whose upper half is undefined."""
    return ctypes.c_long(code & 0xFFFFFFFF).value


# ── The runtime ──────────────────────────────────────────────────────────────

def load_loader() -> ctypes.WinDLL:
    """Microsoft's loader, which finds and starts the installed runtime; raises WebViewError without it."""
    path = resource_path(LOADER)
    try:
        return ctypes.WinDLL(path)
    except OSError as error:
        raise WebViewError("The browser's files are missing. Install the newest version of the app.") from error


@cache
def page_script() -> str:
    """page.js, a function that both asks a page for its players and puts Download on its videos."""
    return Path(resource_path(PAGE_SCRIPT)).read_text(encoding="utf-8")


def _speaking_script(word: str) -> str:
    """page.js as every page and frame starts with it. What it says begins with `word`, which the page never sees."""
    return (f"(() => {{ const port = window.chrome && chrome.webview; if (!port) return;"
            f" const post = port.postMessage.bind(port); ({page_script()})(text => post({json.dumps(word)} + text)); }})()")


def runtime_version() -> str:
    """The installed WebView2 Runtime's version, or "" when this PC hasn't got it."""
    if sys.platform != "win32":
        return ""
    out = ctypes.c_void_p()
    try:
        failed = load_loader().GetAvailableCoreWebView2BrowserVersionString(None, ctypes.byref(out))
    except WebViewError:
        return ""
    return _take_text(out.value) if not failed else ""


@contextmanager
def _switches(proxy: str) -> Iterator[None]:
    """Start the browser with the app's switches, and its proxy ("" for Windows' own settings)."""
    before = os.environ.get(_SWITCHES)
    os.environ[_SWITCHES] = " ".join(filter(None, (before, _UNREACHABLE, proxy and f"--proxy-server={proxy}")))
    try:
        yield
    finally:
        if before is None:
            os.environ.pop(_SWITCHES, None)
        else:
            os.environ[_SWITCHES] = before


def _choose_dns(profile: Path, dns: str) -> None:
    """Put the DNS server in the profile's settings, which the browser reads as it starts."""
    path = profile / "EBWebView" / "Local State"
    try:
        state = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        state = {}  # the browser makes a damaged file anew as well
    chosen = {"mode": "secure", "templates": dns} if dns else None
    if state.get("dns_over_https") == chosen:
        return
    state.pop("dns_over_https", None)
    if chosen:
        state["dns_over_https"] = chosen
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
    except OSError as error:
        raise WebViewError("The Browser couldn't be set to use the DNS server in Preferences.") from error


class Browser:
    """One browser, with its profile in a folder of its own, for any number of pages.

    `private` opens its pages in WebView2's InPrivate mode; `proxy` is "scheme://server:port", and `dns` a server
    as Chromium's settings write it, which is then the only one asked ("" for both: Windows' own). `exited` says
    when the browser's process has let go of the profile's files: after close(), or once its last page closed.
    """

    def __init__(self, profile: Path, private: bool, exited: Callable[[], None] = _ignore, proxy: str = "",
                 dns: str = "") -> None:
        self._private = private
        self._exited = exited
        self._environment: Optional[_Com] = None
        self._views: list[WebView] = []
        self._closed = False
        self._starting = True  # until the runtime has said whether it can
        self._used = False  # a page was asked for, so a process runs
        self._process = 0
        started = ctypes.windll.ole32.CoInitializeEx(None, 2)  # single-threaded, as Qt has it already
        if started < 0 and started != _RPC_E_CHANGED_MODE:
            raise WebViewError(_NO_START)
        create = load_loader().CreateCoreWebView2EnvironmentWithOptions
        create.argtypes = [_STR, _STR, _PTR, _PTR]
        create.restype = ctypes.c_long
        profile.mkdir(parents=True, exist_ok=True)
        _choose_dns(profile, dns)
        with _switches(proxy), _Callback("4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d", self._environment_ready) as handler:
            code = create(None, str(profile), _options().address, handler)
        if code:
            raise WebViewError(_START_FAILURES.get(code & 0xFFFFFFFF, _NO_START))

    def open(self, window: int, events: WebViewEvents) -> "WebView":
        """A new page inside a window of the app."""
        view = WebView(self, window, events)
        self._views.append(view)
        if not self._starting:
            self._make(view)
        return view

    def _environment_ready(self, code: int, environment: int) -> None:
        self._starting = False
        if self._closed:
            self._exited()  # closed before its browser had started
            return
        if _failure(code) or not environment:
            self._refuse(_START_FAILURES.get(code & 0xFFFFFFFF, _NO_START))
            return
        self._environment = _Com(environment).add_ref()
        exits = self._environment.query(_ENVIRONMENT5)
        if exits is not None:
            with exits:
                _listen(exits, 12, "fa504257-a216-4911-a860-fe8825712861", self._process_exited)
        for view in list(self._views):
            self._make(view)

    def _make(self, view: "WebView") -> None:
        """Have a page made; it is told when it is there."""
        newer = self._environment.query(_ENVIRONMENT10) if self._environment is not None else None
        if newer is None:
            self._refuse(_TOO_OLD if self._environment is not None else _NO_START)
            return
        self._used = True
        with newer, newer.get(20) as options:
            options.call(6, (_BOOL,), self._private)
            with _Callback("6c4819f3-c9b7-4260-8127-c9f5bde7f68c", view.made) as handler:
                newer.call(21, (wintypes.HWND, _PTR, _PTR), view.window, options.ptr, handler)

    def _refuse(self, message: str) -> None:
        """No page can be made: say so to those that wait for one."""
        views, self._views = self._views, []
        for view in views:
            view.fail(message)

    def running(self, process: int) -> None:
        """A page has started in this process."""
        self._process = process

    def forget(self, view: "WebView") -> None:
        """A page has closed."""
        if view in self._views:
            self._views.remove(view)

    def _process_exited(self, _environment: int, args: int) -> None:
        # A page asked for while the last one's process was ending gets a process of its own.
        ended = _Com(args).number(4, ctypes.c_uint32) if args else self._process
        if any(view.process != ended for view in self._views):
            return
        self.ended()

    def ended(self) -> None:
        """The browser's process has gone."""
        environment, self._environment = self._environment, None
        if environment is not None:  # else it was told already
            environment.release()
            self._exited()

    @property
    def process(self) -> int:
        """The process that holds the profile's files (0 before it has started)."""
        return self._process

    def close(self) -> None:
        """End every page. `exited` follows once the browser's process has gone."""
        if self._closed:
            return
        self._closed = True
        for view in list(self._views):
            view.close()
        if self._used or self._starting:
            return
        environment, self._environment = self._environment, None
        if environment is not None:
            environment.release()
        self._exited()  # it never started, so no process will tell


class WebView:
    """One web page inside a window of the app. Nothing works until events.ready has been called."""

    def __init__(self, browser: Browser, window: int, events: WebViewEvents) -> None:
        self._browser = browser
        self._window = window
        self._events = events
        self._controller: Optional[_Com] = None
        self._view: Optional[_Com] = None
        self._frames: list[_Com] = []
        self._bounds = (0, 0, 0, 0)
        self._visible = True
        self._closed = False
        self._process = 0
        self._user_agent = ""
        self._word = secrets.token_hex(16)  # begins what page.js says, so that a page can't speak for it

    # ── Starting ─────────────────────────────────────────────────────────────

    def fail(self, message: str) -> None:
        """No page came of it."""
        if not self._closed:
            self._events.failed(message)

    def made(self, code: int, controller: int) -> None:
        """The browser has made the page, or couldn't."""
        if _failure(code) or not controller:
            self._browser.forget(self)
            self.fail(_NO_START)
            return
        if self._closed:  # closed while it was starting
            _Com(controller).call(24)
            return
        self._controller = _Com(controller).add_ref()
        base = self._controller.get(25)
        view = base.query(_VIEW_13)
        if view is None:
            base.release()
            self.fail(_TOO_OLD)
            return
        base.release()
        self._view = view
        self._process = view.number(37, ctypes.c_uint32)
        self._browser.running(self._process)
        self._settings()
        self._listen_to_page()
        view.call(27, (_STR, _PTR), _speaking_script(self._word), None)
        self.set_bounds(*self._bounds)
        self.set_visible(self._visible)
        self._events.ready()

    def _settings(self) -> None:
        """No developer tools, no app objects for pages, and nothing typed into forms remembered. Messages are for page.js."""
        assert self._view is not None
        with self._view.get(3) as settings:
            for slot, on in ((6, True), (10, False), (12, False), (16, False)):
                settings.call(slot, (_BOOL,), on)
            agent = settings.query(_SETTINGS2)
            if agent is not None:
                with agent:
                    self._user_agent = agent.text(21)
            newer = settings.query(_SETTINGS4)
            if newer is not None:
                with newer:
                    newer.call(26, (_BOOL,), False)
                    newer.call(28, (_BOOL,), False)

    def _listen_to_page(self) -> None:
        view = self._view
        assert view is not None and self._controller is not None
        for slot, iid, run in (
            (7, "9adbe429-f36d-432b-9ddc-f8881fbd76e3", self._on_starting),
            (11, "3c067f9f-5388-4772-8b48-79f7ef1ab37c", self._on_address),
            (13, "c79a420c-efd9-4058-9295-3e8b4bcab645", self._on_history),
            (15, "d33a35bf-1c49-4f98-93ab-006e0533fe1c", self._on_finished),
            (23, "15e1c6a3-c72a-4df3-91d7-d097fbec6bfd", self._on_permission),
            (25, "79e0aea4-990b-42d9-aa1d-0fcc2e5bc7f1", self._on_process_failed),
            (34, "57213f19-00e6-49fa-8e07-898ea01ecbd2", self._on_message),
            (44, "d4c185fe-c81c-4989-97af-2d3fa7ab5651", self._on_new_window),
            (46, "f5f2b923-953e-4042-9f95-f3a118e1afd4", self._on_title),
            (52, "e45d98b1-afef-45be-8baf-6c7728867f73", self._on_fullscreen),
            (61, "7de9898a-24f5-40c3-a2de-d4f458e69828", self._on_response),
            (73, "38059770-9baa-11eb-a8b3-0242ac130003", self._on_frame),
            (75, "efedc989-c396-41ca-83f7-07f845a55724", self._on_file),
            (100, "04d3fe1d-ab87-42fb-a898-da241d35b63c", self._on_menu),
            (85, "5def109a-2f4b-49fa-b7f6-11c39e513328", lambda _view, _args: self._events.sounded(self.sounds)),
        ):
            _listen(view, slot, iid, run)
        apps = view.query(_VIEW_18)
        if apps is not None:
            with apps:
                _listen(apps, 117, "74f712e0-8165-43a9-a13f-0cce597e75df", self._on_app_link)
        for slot, iid, run in (
            (13, "69035451-6dc7-4cb8-9bce-b2bd70ad289f", self._on_leaving),
            (15, "05ea24bd-6452-4926-9014-4b82b498135d", lambda _controller, _args: self._events.focused()),
            (19, "b29c7e28-fa79-41a8-8e44-65811c76dcb2", self._on_key),
        ):
            _listen(self._controller, slot, iid, run)

    # ── What the page does ───────────────────────────────────────────────────

    def _on_starting(self, _view: int, args: int) -> None:
        self._drop_frames()
        self._events.started(_Com(args).text(3))

    def _on_address(self, _view: int, args: int) -> None:
        if self._view is not None:
            self._events.address(self._view.text(4), bool(_Com(args).number(3)))

    def _on_history(self, _view: int, _args: int) -> None:
        if self._view is not None:
            self._events.history(bool(self._view.number(38)), bool(self._view.number(39)))

    def _on_finished(self, _view: int, args: int) -> None:
        event = _Com(args)
        self._events.finished(bool(event.number(3)))
        if event.number(4, ctypes.c_int) == _NAME_NOT_RESOLVED:
            self._events.unresolved()

    def _on_title(self, _view: int, _args: int) -> None:
        if self._view is not None:
            self._events.title(self._view.text(48))

    def _on_fullscreen(self, _view: int, _args: int) -> None:
        if self._view is not None:
            self._events.fullscreen(bool(self._view.number(54)))

    def _on_response(self, _view: int, args: int) -> None:
        event = _Com(args)
        with event.get(3) as request, event.get(4) as response:
            address = request.text(3)
            if not address.startswith(("https://", "http://")):
                return
            with response.get(3) as answered, request.get(9) as asked:
                kind = _header(answered, 4, 5, "Content-Type")
                referer, origin = _header(asked, 5, 3, "Referer"), _header(asked, 5, 3, "Origin")
            self._events.response(address, response.number(4, ctypes.c_int), kind, referer, origin)

    def _on_message(self, _sender: int, args: int) -> None:
        """Something the page or a frame said; only page.js knows the word."""
        try:
            text = _Com(args).text(5)
        except OSError:  # no text
            return
        if text.startswith(self._word):
            self._events.said(text.removeprefix(self._word))

    def _on_new_window(self, _view: int, args: int) -> None:
        event = _Com(args)
        event.call(6, (_BOOL,), True)  # no window of its own; the app decides what happens with the address
        self._events.new_window(event.text(3), bool(event.number(8)))

    def _on_permission(self, _view: int, args: int) -> None:
        """Pages get no camera, microphone, location, or notifications; playing by itself stays allowed."""
        event = _Com(args)
        if event.number(4, ctypes.c_int) != _PERMISSION_AUTOPLAY:
            event.call(7, (ctypes.c_int,), _PERMISSION_DENY)

    def _on_menu(self, _view: int, args: int) -> None:
        """The page's own menu, without what the ad blockers add to it: the app has its own settings for them."""
        with _Com(args).get(3) as items:
            _drop_extension_items(items)

    def _on_app_link(self, _view: int, args: int) -> None:
        _Com(args).call(7, (_BOOL,), True)

    def _on_file(self, _view: int, args: int) -> None:
        """The page would save a file: the app's own queue does that, so only its address is passed on."""
        event = _Com(args)
        event.call(5, (_BOOL,), True)
        event.call(9, (_BOOL,), True)
        with event.get(3) as operation:
            self._events.file_offered(operation.text(9), operation.text(11))

    def _on_key(self, _controller: int, args: int) -> None:
        event = _Com(args)
        if event.number(3, ctypes.c_int) in (_KEY_DOWN, _SYSTEM_KEY_DOWN) and self._events.key(event.number(4, ctypes.c_uint)):
            event.call(8, (_BOOL,), True)

    def _on_leaving(self, _controller: int, args: int) -> None:
        event = _Com(args)
        event.call(5, (_BOOL,), True)
        self._events.left(event.number(3, ctypes.c_int) != _FOCUS_PREVIOUS)

    def _on_process_failed(self, _view: int, args: int) -> None:
        kind = _Com(args).number(3, ctypes.c_int)
        if kind in (_BROWSER_EXITED, _PAGE_EXITED):
            self._events.crashed(kind == _BROWSER_EXITED)
        if kind == _BROWSER_EXITED:
            self._browser.ended()  # its own event doesn't always follow a crash

    # ── Frames, for the questions asked of every player on the page ──────────

    def _on_frame(self, _sender: int, args: int) -> None:
        with _Com(args).get(3) as frame:
            scripted = frame.query(_FRAME2)
            nested = frame.query(_FRAME7)
        if scripted is not None:
            self._frames.append(scripted)
            _listen(scripted, 22, "e371e005-6d1d-4517-934b-a8f1629c62a5", self._on_message)
        if nested is not None:
            with nested:
                _listen(nested, 30, "569e40e7-46b7-563d-83ae-1073155664d7", self._on_frame)

    def _drop_frames(self) -> None:
        frames, self._frames = self._frames, []
        for frame in frames:
            frame.release()

    def ask_frames(self, script: str, answer: Callable[[list[str]], None]) -> None:
        """Run a script in the page and each of its frames; answer(their results as JSON text)."""
        living = [frame for frame in self._frames if not frame.number(10)]
        waiting = [(target, slot) for target, slot in [(self._view, 29), *((frame, 19) for frame in living)] if target]
        results: list[str] = []
        left = len(waiting)

        def done(code: int, text: int) -> None:
            nonlocal left
            left -= 1
            if not _failure(code) and text:
                results.append(ctypes.wstring_at(text))
            if not left:
                answer(results)

        if not waiting:
            answer([])
        for target, slot in waiting:
            try:
                with _Callback("49511172-cc67-4bca-9923-137112f4c4cc", done) as handler:
                    target.call(slot, (_STR, _PTR), script, handler)
            except OSError:  # a frame that went away in the meantime
                done(1, 0)

    # ── What the app asks of it ──────────────────────────────────────────────

    def navigate(self, address: str) -> bool:
        """Open an address; False when it isn't one."""
        if self._view is None:
            return False
        try:
            self._view.call(5, (_STR,), address)
        except OSError:
            return False
        return True

    def back(self) -> None:
        self._simple(40)

    def forward(self) -> None:
        self._simple(41)

    def reload(self) -> None:
        self._simple(31)

    def stop(self) -> None:
        self._simple(43)

    def _simple(self, slot: int) -> None:
        if self._view is not None:
            self._view.call(slot)

    def cookies(self, address: str, answer: Callable[[list[Cookie]], None]) -> None:
        """answer(the cookies the browser would send to an address, or with "" all its profile holds)."""
        if self._view is None:
            answer([])
            return

        def done(code: int, found: int) -> None:
            answer([] if _failure(code) or not found else [_read_cookie(cookie) for cookie in _each_cookie(_Com(found))])

        with self._view.get(66) as manager, _Callback("5a4f5069-5c15-47c3-8646-f4de1c116670", done) as handler:
            manager.call(5, (_STR, _PTR), address, handler)

    def forget_cookies(self, meant: Callable[[Cookie], bool], done: Callable[[], None]) -> None:
        """Delete the profile's cookies that are `meant`."""
        if self._view is None:
            done()
            return

        def listed(code: int, found: int) -> None:
            if not _failure(code) and found and self._view is not None:
                with self._view.get(66) as manager:
                    for cookie in _each_cookie(_Com(found)):
                        if meant(_read_cookie(cookie)):
                            manager.call(7, (_PTR,), cookie.ptr)
            done()

        with self._view.get(66) as manager, _Callback("5a4f5069-5c15-47c3-8646-f4de1c116670", listed) as handler:
            manager.call(5, (_STR, _PTR), "", handler)

    def clear_data(self, done: Callable[[bool], None]) -> None:
        """Forget everything the profile holds: sign-ins, site data, the cache, and history; done(whether it did)."""
        if self._view is None:
            done(False)
            return
        with self._view.get(105) as profile:
            newer = profile.query(_PROFILE2)
        if newer is None:
            done(False)
            return
        with newer, _Callback("e9710a06-1d1d-49b2-8234-226f35846ae5",
                              lambda code, _none: done(not _failure(code))) as handler:
            newer.call(12, (_PTR,), handler)

    # ── The profile's extensions ─────────────────────────────────────────────

    def _profile7(self) -> Optional[_Com]:
        if self._view is None:
            return None
        with self._view.get(105) as profile:
            return profile.query(_PROFILE7)

    def extensions(self, answer: Callable[[list[str]], None]) -> None:
        """answer(the ids of the extensions its profile holds)."""
        self._each_extension(lambda found: answer([extension.text(3) for extension in found]))

    def _each_extension(self, answer: Callable[[list[_Com]], None]) -> None:
        profile = self._profile7()
        if profile is None:
            answer([])
            return

        def listed(code: int, found: int) -> None:
            extensions: list[_Com] = []
            if not _failure(code) and found:
                some = _Com(found)
                for place in range(some.number(3, ctypes.c_uint32)):
                    out = ctypes.c_void_p()
                    some.call(4, (ctypes.c_uint32, _OUT), place, ctypes.byref(out))
                    extensions.append(_Com(out.value or 0))
            try:
                answer(extensions)
            finally:
                for extension in extensions:
                    extension.release()

        with profile, _Callback("fce16a1c-f107-4601-8b75-fc4940ae25d0", listed) as handler:
            profile.call(23, (_PTR,), handler)

    def add_extension(self, folder: Path, answer: Callable[[str], None]) -> None:
        """Load an unpacked extension into the profile, which keeps it; answer(its id), or "" when it can't be."""
        profile = self._profile7()
        if profile is None:
            answer("")
            return

        def added(code: int, extension: int) -> None:
            answer("" if _failure(code) or not extension else _Com(extension).text(3))

        with profile, _Callback("df1aab27-82b9-4ab6-aae8-017a49398c14", added) as handler:
            profile.call(22, (_STR, _PTR), str(folder), handler)

    def remove_extension(self, extension: str, done: Callable[[], None]) -> None:
        """Take an extension out of the profile."""
        self._with_extension(extension, 5, (_PTR,), (), "8e41909a-9b18-4bb1-8cdf-930f467a50be", done)

    def enable_extension(self, extension: str, on: bool, done: Callable[[], None]) -> None:
        """Turn an extension on or off."""
        self._with_extension(extension, 7, (_BOOL, _PTR), (on,), "30c186ce-7fad-421f-a3bc-a8eaf071ddb8", done)

    def _with_extension(self, wanted: str, slot: int, types: tuple[Any, ...], values: tuple[Any, ...], iid: str,
                        done: Callable[[], None]) -> None:
        """Call an extension's method that says when it is done; at once when the profile hasn't got the extension."""
        def found(extensions: list[_Com]) -> None:
            for extension in extensions:
                if extension.text(3) == wanted:
                    with _Callback(iid, lambda _code, _none: done()) as handler:
                        extension.call(slot, types, *values, handler)
                    return
            done()

        self._each_extension(found)

    def evaluate(self, expression: str, answer: Callable[[Any], None]) -> None:
        """answer(what a script's promise comes to), or None when it fails."""
        if self._view is None:
            answer(None)
            return

        def told(code: int, text: int) -> None:
            reply = json.loads(ctypes.wstring_at(text)) if not _failure(code) and text else {}
            answer(None if "exceptionDetails" in reply else reply.get("result", {}).get("value"))

        asked = json.dumps({"expression": expression, "awaitPromise": True, "returnByValue": True})
        with _Callback("5c4889f0-5ef6-4c5a-952c-d8f1b92d0574", told) as handler:
            self._view.call(36, (_STR, _STR, _PTR), "Runtime.evaluate", asked, handler)

    def set_bounds(self, x: int, y: int, width: int, height: int) -> None:
        """Place the page in its window, in physical pixels."""
        self._bounds = (x, y, width, height)
        if self._controller is not None:
            self._controller.call(6, (wintypes.RECT,), wintypes.RECT(x, y, x + width, y + height))

    def set_visible(self, visible: bool) -> None:
        """Show or hide the page; a hidden one plays on but stops drawing."""
        self._visible = visible
        if self._controller is not None:
            self._controller.call(4, (_BOOL,), visible)

    def moved(self) -> None:
        """The app's window moved: the page places its menus by where the window is."""
        if self._controller is not None:
            self._controller.call(23)

    def set_background(self, red: int, green: int, blue: int) -> None:
        """The colour shown until a page draws its own."""
        newer = self._controller.query(_CONTROLLER2) if self._controller is not None else None
        if newer is not None:
            with newer:
                newer.call(27, (_Color,), _Color(255, red, green, blue))

    def set_dark(self, dark: bool) -> None:
        """Ask sites for their dark or light look, and darken the pages of sites that have no dark one."""
        if self._view is None:
            return
        with self._view.get(105) as profile:
            profile.call(9, (ctypes.c_int,), _DARK if dark else _LIGHT)
        self._view.call(36, (_STR, _STR, _PTR), "Emulation.setAutoDarkModeOverride", json.dumps({"enabled": dark}), None)

    def set_muted(self, muted: bool) -> None:
        if self._view is not None:
            self._view.call(84, (_BOOL,), muted)

    def focus(self, tab: int = 0) -> None:
        """Give the page the keyboard: where it was, or its first (1) or last (-1) control, as Tab does."""
        if self._controller is not None:
            reason = _FOCUS_NEXT if tab > 0 else _FOCUS_PREVIOUS if tab < 0 else _FOCUS_PROGRAMMATIC
            self._controller.call(12, (ctypes.c_int,), reason)

    def move_to(self, window: int) -> None:
        """Show the page in another of the app's windows (a fullscreen video's)."""
        self._window = window
        if self._controller is not None:
            self._controller.call(22, (wintypes.HWND,), window)

    def run(self, script: str) -> None:
        """Run a script in the page, without its result."""
        if self._view is not None:
            self._view.call(29, (_STR, _PTR), script, None)

    @property
    def user_agent(self) -> str:
        """The User-Agent its pages see (Microsoft Edge's)."""
        return self._user_agent

    @property
    def sounds(self) -> bool:
        """Whether the page is making sound."""
        return self._view is not None and bool(self._view.number(87))

    @property
    def window(self) -> int:
        return self._window

    @property
    def process(self) -> int:
        """The browser process it runs in (0 before it has started)."""
        return self._process

    def close(self) -> None:
        """End the page."""
        if self._closed:
            return
        self._closed = True
        self._browser.forget(self)
        self._drop_frames()
        view, self._view = self._view, None
        controller, self._controller = self._controller, None
        if view is not None:
            view.release()
        if controller is not None:
            controller.call(24)
            controller.release()


def _listen(target: _Com, slot: int, iid: str, run: Callable[[int, int], None]) -> None:
    """Have an event of WebView2's call `run`."""
    token = ctypes.c_int64()
    with _Callback(iid, run) as handler:
        target.call(slot, (_PTR, ctypes.POINTER(ctypes.c_int64)), handler, ctypes.byref(token))


def _drop_extension_items(items: _Com) -> None:
    """Take the entries of extensions out of a page's menu, and the line above them when nothing else follows it."""
    kinds: list[int] = []
    for index in reversed(range(items.number(3, ctypes.c_uint32))):
        with _item(items, index) as entry:
            name, kind = entry.text(3), entry.number(8, ctypes.c_int)
        line = kind == _MENU_LINE
        # Taken from the end, so a line with nothing or another line after it has lost its entries.
        if name == _EXTENSION_ITEM or (line and (not kinds or kinds[-1] == _MENU_LINE)):
            items.call(5, (ctypes.c_uint32,), index)
        else:
            kinds.append(kind)


def _item(items: _Com, index: int) -> _Com:
    out = ctypes.c_void_p()
    items.call(4, (ctypes.c_uint32, _OUT), index, ctypes.byref(out))
    return _Com(out.value or 0)


def _header(headers: _Com, contains: int, read: int, name: str) -> str:
    """One header, by the slots that say whether it is there and read it; "" when it isn't."""
    there = _BOOL()
    headers.call(contains, (_STR, ctypes.POINTER(_BOOL)), name, ctypes.byref(there))
    return headers.text(read, name) if there.value else ""


def _each_cookie(found: _Com) -> Iterator[_Com]:
    for index in range(found.number(3, ctypes.c_uint32)):
        out = ctypes.c_void_p()
        found.call(4, (ctypes.c_uint32, _OUT), index, ctypes.byref(out))
        with _Com(out.value or 0) as cookie:
            yield cookie


def _read_cookie(cookie: _Com) -> Cookie:
    return Cookie(cookie.text(3), cookie.text(4), cookie.text(6), cookie.text(7), bool(cookie.number(14)),
                  cookie.number(8, ctypes.c_double))


_START_FAILURES = {
    0x80070002: "This PC needs Microsoft Edge WebView2 to open the browser.",
    0x800700AA: "Another copy of the app is using the browser. Close it, then try again.",
    0x8007139F: "Another copy of the app is using the browser. Close it, then try again.",
}
