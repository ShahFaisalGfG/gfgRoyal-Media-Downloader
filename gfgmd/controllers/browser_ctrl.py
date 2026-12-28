# browser_ctrl.py - the Browser page: its tabs, in Normal and Incognito, and the window their pages are drawn in
#
# Each tab (browser_tab.py) has a WebView2 inside `pageWindow`, which QML places; the one in front is seen.
# No browser starts until a tab with an address is shown. Normal keeps its tabs, sign-ins, site data, and
# history; Incognito's tabs share a new profile folder that is deleted once the last of them has closed, and
# nothing about them is stored or logged. Only a few pages are kept open at once: the others sleep.

from __future__ import annotations

import ctypes
import itertools
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from PySide6.QtCore import Property, QEvent, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QRegion, QWindow

from gfgmd.controllers.analyze_ctrl import AnalyzeController
from gfgmd.controllers.blockers_ctrl import BlockersController
from gfgmd.controllers.browser_tab import BrowserTab, host_of, same_site, whole_page
from gfgmd.controllers.signins_ctrl import SignInsController
from gfgmd.core.auth import Cookie, WebSession, belongs_to, for_site, shows_account
from gfgmd.core.page_media import Cookie as PageCookie
from gfgmd.core.page_media import Fetcher, PageVideo
from gfgmd.core.secure_dns import DnsError, DnsServer, chosen_server, measure_server
from gfgmd.core.sites import Site, resolve_site, site_by_key
from gfgmd.core.sources import browse_address, search_page, shown_address
from gfgmd.core.tabs import SET_COLORS, TabGroup, TabSet, next_color
from gfgmd.models.list_model import DictListModel
from gfgmd.services.blocker_setup import BlockerSetup, Outcome, has_blockers
from gfgmd.services.browser_profiles import drop
from gfgmd.services.context import AppContext
from gfgmd.services.spare_profile import MakeBrowser, MakeSetup, SpareProfile
from gfgmd.services.tasks import TaskRunner
from gfgmd.services.webview2 import Browser, WebView, WebViewError, WebViewEvents, runtime_version
from gfgmd.system import wait_for_exit
from gfgmd.utils.format import format_duration, format_size
from gfgmd.utils.logging import write_log
from gfgmd.utils.settings import load_settings

RUNTIME_PAGE = "https://developer.microsoft.com/microsoft-edge/webview2/#download"
VIDEO_ROLES = ("place", "quality", "detail", "playing")
# A group's heading is a row before its first tab, under the group's key made negative.
TAB_ROLES = ("key", "name", "address", "loading", "sounding", "set", "color", "folded", "size")
SUGGESTIONS = 6

# The pages kept open at once, and the closed tabs that can be opened again.
MAX_AWAKE = 8
MAX_CLOSED = 10
_TIDY_MS = 700
_NOT_CLEARED = "The browsing data couldn't be cleared. Try again."
_SAVE_MS = 500
_QUIT_WAIT_S = 4.0
# A browser's first page waits this long for the blockers, and then opens without them. A profile that never
# had them needs the longer time, on a slow PC most of it.
_BLOCKING_WAIT_MS = 6000
_FIRST_BLOCKING_WAIT_MS = 60_000
# Blockers that couldn't be set up are tried again after these times.
_BLOCKING_TRIES_MS = (5000, 20_000, 60_000)
# A page that opened without them loads again once they work, unless it has been in use for this long.
_FRESH_S = 60.0
# The next Incognito's profile is prepared this long after a browser's blockers are set up.
_SPARE_MS = 8000

_BAD_ADDRESS = "That address can't be opened."
_BAD_PROXY = "The Browser can't use the proxy in Preferences."
_STOPPED = "The browser stopped working."
_DNS_SILENT = "The DNS server chosen in Preferences didn't answer."

_PROXY = re.compile(r"^(https?|socks4|socks5)h?://([\w.-]+|\[[0-9a-f:]+\])(:\d+)?/?$", re.IGNORECASE)
_PAUSE_ALL = "document.querySelectorAll('video, audio').forEach(player => player.pause())"
_LEAVE_FULLSCREEN = "document.exitFullscreen && document.exitFullscreen()"

_VK_SHIFT, _VK_CONTROL, _VK_ALT, _VK_MIDDLE = 0x10, 0x11, 0x12, 0x04
# The app's own keys, which a page with the keyboard would keep: (Ctrl, Shift, key) and what is done.
_KEYS = {(True, False, ord("1") + number): f"page{number + 1}" for number in range(6)} | {
    (True, False, ord("L")): "address", (False, False, 0x75): "address", (True, False, ord("K")): "link",
    (True, False, ord("H")): "history",
    (True, False, 0xBC): "preferences", (True, False, ord("Q")): "quit", (False, False, 0x70): "about",
    (True, True, ord("P")): "pause", (True, True, ord("O")): "options",
    (True, False, ord("T")): "newTab", (True, True, ord("T")): "reopenTab", (True, False, ord("W")): "closeTab",
    (True, False, 0x73): "closeTab", (True, False, 0x09): "nextTab", (True, True, 0x09): "previousTab",
}

_VK_HOME = 0x24  # with Alt; the page itself handles Alt+Left and Alt+Right

# Google's page for a browser it won't let anyone sign in with.
_REFUSED_PAGE = "/signin/rejected"
# How often the downloads' sign-ins follow the open pages: YouTube renews its cookies every few minutes, and ends a
# session whose old ones are used.
_FOLLOW_MS = 60_000
# A site whose downloads were turned away has its session read again at most this often.
_RENEW_SECONDS = 600


class _Network(NamedTuple):
    """How a browser reaches sites: Preferences' proxy, and its DNS server ("" for Windows' own)."""

    proxy: str
    dns: str


@dataclass(eq=False)
class _Running:
    """The browser of one mode, with the profile its pages share."""

    private: bool
    profile: Path
    network: _Network
    browser: Browser = field(init=False)
    setup: BlockerSetup | None = None  # None in WebView2's InPrivate mode, which has no extensions
    blocks: bool | None = None  # whether the blockers do what is wanted; None until that is known
    held: list[Callable[[], None]] | None = field(default_factory=list)  # first pages that wait; None once they don't
    first: bool = False  # the profile never had the blockers, so setting them up takes long
    bare_since: float = 0.0  # when its pages began to open without the blockers; 0 when they didn't
    tries: int = 0  # how often what failed was tried again
    retrying: bool = False  # and is about to be once more
    again: BrowserTab | None = None  # the tab to load again once its site is blocked, or no longer


@dataclass(frozen=True)
class _Closed:
    """A Normal tab that was closed, where it was, and the group it was in."""

    place: int
    address: str
    title: str
    set: TabSet | None


_NO_SET = TabSet(0)


class _FullWindow(QWindow):
    """The window a fullscreen video fills its screen in; closing it leaves fullscreen."""

    leaving = Signal()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Close and self.isVisible():
            event.ignore()
            self.leaving.emit()
            return True
        return super().event(event)


class BrowserController(QObject):
    """The Browser page's address bar, tabs, and Download, for the tab in front."""

    changed = Signal()
    tabsChanged = Signal()
    foundChanged = Signal()
    messageChanged = Signal()
    notice = Signal(str)
    # Download options hold the page's video (or are reading its link).
    optionsRequested = Signal()
    # Tab left the page, or a key asks for the address bar.
    addressRequested = Signal()
    # Ctrl+H, wherever the keyboard is: show the history, or close it.
    historyRequested = Signal()
    keyPressed = Signal(str)
    # The site a tab was opened to sign in to is signed in, and the tab has closed.
    signInFinished = Signal()
    # The site (its key) lets nobody sign in here: another browser's window has to do.
    signInRefused = Signal(str)

    def __init__(self, context: AppContext, analyze: AnalyzeController, sign_ins: SignInsController,
                 blockers: BlockersController, parent: QObject | None = None, make_browser: MakeBrowser = Browser,
                 fetcher: Fetcher | None = None, make_setup: MakeSetup = BlockerSetup) -> None:
        super().__init__(parent)
        self._context = context
        self._analyze = analyze
        self._sign_ins = sign_ins
        self._blockers = blockers
        self._make_setup = make_setup
        blockers.wantedChanged.connect(self._block_anew)
        blockers.changed.connect(self._blockers_changed)
        self._make_browser = make_browser  # tests pass a stand-in for the browser, and for the requests
        self.fetcher = fetcher
        self.runner = TaskRunner(2, self)
        self._profiles = context.web_profiles
        self._spare = SpareProfile(self._profiles, self.runner, make_browser, make_setup, self)
        self._sparing = self._timer(_SPARE_MS, self._keep_spare)
        self._keys = itertools.count(1)
        self._groups: dict[bool, TabGroup[BrowserTab]] = {False: TabGroup(), True: TabGroup()}
        self._sets: dict[int, TabSet] = {}
        self._private = False
        self._closed: list[_Closed] = []
        self._running: dict[bool, _Running] = {}
        self._silent: _Network | None = None  # whose DNS server last kept a page from opening
        # Browsers that were closed and whose process hasn't ended yet.
        self._closing: list[_Running] = []
        self._focus_waits = False  # the tab in front gets the keyboard once its page is there
        self._waiting = False  # the tab in front opens once a browser that still uses the profile has ended
        self._tabs = DictListModel(TAB_ROLES, "key", self)
        self._choices = DictListModel(VIDEO_ROLES, "place", self)
        self._listed: list[PageVideo] = []
        self._host: QWindow | None = None
        self._cover = 0
        self._full: _FullWindow | None = None
        self._full_tab: BrowserTab | None = None
        self._root: QWindow | None = None
        self.backdrop = QColor("white")
        self.dark = False
        self._tidying = self._timer(_TIDY_MS, self._tidy)
        self._renewed: dict[str, float] = {}  # when each site's session was last read again
        self._following = QTimer(self)
        self._following.setInterval(_FOLLOW_MS)
        self._following.timeout.connect(self._follow_sessions)
        self._following.start()
        self._saving = self._timer(_SAVE_MS, self._save)
        for folder in self._profiles.leftovers():
            self.runner.start(drop, folder)
        self._saved = context.store.open_tabs()
        for row in self._saved:
            tab = self._new_tab(False, row["address"], row["title"])
            if row["set_key"]:
                tab.set = row["set_key"]
                self._sets[tab.set] = TabSet(tab.set, row["set_name"], row["set_color"], bool(row["set_folded"]))
            self._groups[False].add(tab)
            if row["front"]:
                self._groups[False].show(tab)
        if not any(row["front"] for row in self._saved):  # a new tab was, or there are none
            blank = self._new_tab(False)
            self._groups[False].add(blank)
            self._groups[False].show(blank)
        self._list_tabs()

    def _timer(self, interval: int, run: Callable[[], None]) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(interval)
        timer.timeout.connect(run)
        return timer

    # ── What QML shows ────────────────────────────────────────────────────

    @Property(QObject, constant=True)
    def pageWindow(self) -> QWindow:
        """The window the page is drawn in, for QML's WindowContainer."""
        return self._page_window()

    def _page_window(self) -> QWindow:
        if self._host is None:
            self._host = QWindow()
            self._host.setFlags(Qt.WindowType.FramelessWindowHint)
            for moved in (self._host.widthChanged, self._host.heightChanged, self._host.visibleChanged,
                          self._host.screenChanged):
                moved.connect(self._place)
        return self._host

    def _get_cover(self) -> int:
        return self._cover

    def _set_cover(self, width: int) -> None:
        if width != self._cover:
            self._cover = width
            self._cut_page()

    # How much of the page's right side the app draws over.
    pageCover = Property(int, _get_cover, _set_cover)

    def _cut_page(self) -> None:
        """Cut what the app draws over out of the page's window, which would hide it; the page keeps its size."""
        host = self._page_window()
        shown = QRegion(0, 0, max(host.width() - self._cover, 1), host.height()) if self._cover else QRegion()
        if host.mask() != shown:
            host.setMask(shown)

    @Property(bool, notify=changed)
    def private(self) -> bool:
        """True in Incognito."""
        return self._private

    @Property(bool, notify=changed)
    def opened(self) -> bool:
        """True while the tab's page is open (a new tab shows the speed dial)."""
        return self._front.view is not None

    @Property(bool, notify=changed)
    def blank(self) -> bool:
        """True in a new tab."""
        return self._front.blank

    @Property(str, notify=changed)
    def address(self) -> str:
        return self._front.address

    @Property(str, notify=changed)
    def shownAddress(self) -> str:
        """The address as the bar shows it while nobody types in it."""
        return shown_address(self._front.address)

    @Property(str, notify=changed)
    def title(self) -> str:
        return self._front.title

    @Property(bool, notify=changed)
    def loading(self) -> bool:
        return self._front.view is not None and (self._front.loading or not self._front.ready)

    @Property(bool, notify=changed)
    def canGoBack(self) -> bool:
        return not self._front.blank or self._front.can_back

    @Property(bool, notify=changed)
    def canGoForward(self) -> bool:
        return self._front.can_forward

    @Property(str, notify=changed)
    def problem(self) -> str:
        """Why the page can't be opened ("" when it can)."""
        return self._front.problem

    @Property(bool, notify=changed)
    def needsRuntime(self) -> bool:
        """True when the problem is that this PC has no WebView2 Runtime."""
        return bool(self._front.problem) and not runtime_version()

    @Property(bool, notify=changed)
    def dnsFailed(self) -> bool:
        """True when the problem is the DNS server chosen in Preferences, which another one solves."""
        return self._front.problem == _DNS_SILENT

    @Property(str, constant=True)
    def runtimePage(self) -> str:
        """Where Microsoft offers the WebView2 Runtime."""
        return RUNTIME_PAGE

    @Property(bool, notify=foundChanged)
    def hasOthers(self) -> bool:
        """True when the page has other videos than the one in Download options."""
        return self._front.media is not None and len(self._front.media.videos) > 1

    @Property(bool, notify=foundChanged)
    def finding(self) -> bool:
        """True while Download looks for the page's videos."""
        return self._front.asked

    @Property(QObject, constant=True)
    def videos(self) -> DictListModel:
        """The videos to choose from, when the page has several."""
        return self._choices

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._front.message

    @Property(str, notify=messageChanged)
    def messageAction(self) -> str:
        """The button the message offers: "reload", "open", "signed_in", or ""."""
        return self._front.action

    @Property(QObject, constant=True)
    def tabs(self) -> DictListModel:
        """The tabs of the mode in front."""
        return self._tabs

    @Property(int, notify=tabsChanged)
    def frontTab(self) -> int:
        """The key of the tab in front."""
        return self._front.key

    @Property(bool, notify=tabsChanged)
    def canReopen(self) -> bool:
        """True when a closed tab can be opened again."""
        return bool(self._closed)

    @property
    def _group(self) -> TabGroup[BrowserTab]:
        return self._groups[self._private]

    @property
    def _front(self) -> BrowserTab:
        front = self._group.front
        assert front is not None  # a mode without tabs is never in front
        return front

    @property
    def _every_tab(self) -> list[BrowserTab]:
        return [*self._groups[False].tabs, *self._groups[True].tabs]

    # ── The address bar ───────────────────────────────────────────────────

    @Slot(str)
    def open(self, text: str) -> None:
        """Open what was typed in the address bar: an address, or a web search for words."""
        address = browse_address(text, search_page(load_settings().get("browser", {})))
        if address:
            self._front.open(address)
            self._tidying.start()
        elif text.strip():
            self.notice.emit(_BAD_ADDRESS)

    @Slot()
    def tryAgain(self) -> None:
        """Open the page that couldn't be opened, in a new browser unless this one has other pages."""
        if not any(tab.view is not None for tab in self._group.tabs):
            self._end_browser(self._private)
        self._front.try_again()

    @Slot(str)
    def openLink(self, url: str) -> None:
        """Open in Browser: a link from Downloads, always in Normal, whose downloads remember their page."""
        self.setPrivate(False)
        if not self._front.blank:
            self._bring_up(self._add_tab(False))
        self.open(url)

    @Slot(str, result="QVariantList")
    def suggest(self, text: str) -> list[dict[str, str]]:
        """Pages from Normal's history that match what is being typed; none in Incognito."""
        if self._private or not text.strip():
            return []
        return [{"address": row["address"], "title": row["title"] or row["address"]}
                for row in self._context.store.visits(text, SUGGESTIONS)]

    @Slot()
    def back(self) -> None:
        """Back a page, or from a tab's first one, to the tab that opened it or the speed dial."""
        tab = self._front
        if not tab.can_back and tab.opener in self._group.tabs:
            self.closeTab(tab.key)
        else:
            tab.back()

    @Slot()
    def forward(self) -> None:
        self._front.forward()

    @Slot()
    def home(self) -> None:
        """Show the speed dial in the tab in front; Back returns to the page."""
        self._front.home()

    @Slot()
    def reload(self) -> None:
        """Load the page again, or stop loading it."""
        if not self._front.blank:
            self._front.reload()

    # ── The tabs ──────────────────────────────────────────────────────────

    def _new_tab(self, private: bool, address: str = "", title: str = "", opener: BrowserTab | None = None) -> BrowserTab:
        return BrowserTab(self, next(self._keys), private, address, title, opener, parent=self)

    def _add_tab(self, private: bool, address: str = "", opener: BrowserTab | None = None) -> BrowserTab:
        tab = self._new_tab(private, address, opener=opener)
        self._groups[private].add(tab, beside=opener)
        return tab

    def _bring_up(self, tab: BrowserTab) -> None:
        """Put a tab in front, and its mode."""
        self._leave_fullscreen_window()
        self._private = tab.private
        self._group.show(tab)
        if self._is_folded(tab):
            self._sets[tab.set] = replace(self._sets[tab.set], folded=False)
        tab.show()
        self._show_front()

    def _show_front(self) -> None:
        """Another tab is in front: everything shown is its own."""
        self._list_tabs()
        self._place()
        self._list_choices()
        self.changed.emit()
        self.foundChanged.emit()
        self.messageChanged.emit()
        self._tidying.start()

    def _list_tabs(self) -> None:
        self._group.gather(lambda tab: tab.set)
        used = {tab.set for tab in self._every_tab}
        self._sets = {key: known for key, known in self._sets.items() if key in used}
        rows: list[dict[str, Any]] = []
        for tab in self._group.tabs:
            known = self._sets.get(tab.set)
            if known is not None and (not rows or rows[-1]["set"] != tab.set):
                rows.append({"key": -known.key, "name": known.name, "address": "", "loading": False, "sounding": False,
                             "set": known.key, "color": known.color, "folded": known.folded,
                             "size": len(self._tabs_in(known.key))})
            rows.append({**_tab_row(tab), "set": tab.set, "color": known.color if known else 0,
                         "folded": self._is_folded(tab), "size": 0})
        self._tabs.sync(rows)
        self.tabsChanged.emit()
        self._saving.start()

    @Slot()
    def newTab(self) -> None:
        """A new tab, with the speed dial; an empty one in front will do."""
        if not self._front.blank:
            self._bring_up(self._add_tab(self._private))
        self.addressRequested.emit()

    @Slot(str)
    def openInNewTab(self, address: str) -> None:
        """Open an address in a tab of its own, behind the one in front."""
        self._add_tab(self._private, address, self._front)
        self._list_tabs()

    @Slot(int)
    def showTab(self, key: int) -> None:
        """Put a tab in front."""
        tab = self._tab(key)
        if tab is not None and tab is not self._front:
            self._bring_up(tab)

    @Slot(int)
    def stepTab(self, step: int) -> None:
        """Put the next tab in front (1), or the one before (-1), around the ends and past the folded groups."""
        tabs = [tab for tab in self._group.tabs if not self._is_folded(tab)]
        self.showTab(tabs[(tabs.index(self._front) + step) % len(tabs)].key)

    def _tab(self, key: int) -> BrowserTab | None:
        return next((tab for tab in self._group.tabs if tab.key == key), None)

    @Slot(int)
    def closeTab(self, key: int) -> None:
        """Close a tab. Incognito ends with its last one, and Normal always has one."""
        tab = self._tab(key)
        if tab is None:
            return
        if tab is self._full_tab:
            self._leave_fullscreen_window()
        front = self._front
        if not tab.private and not tab.blank and tab.sign_in is None:
            self._closed = [*self._closed, _Closed(
                self._group.tabs.index(tab), tab.address, tab.title, self._sets.get(tab.set))][-MAX_CLOSED:]
        self._group.remove(tab, tab.opener)
        if not self._group.tabs:
            self._private = False
        if not self._group.tabs:
            self._add_tab(False)
        if self._front is front:
            self._list_tabs()
        else:  # the next page opens first, so that the browser they share goes on
            self._bring_up(self._front)
        self._end_tab(tab)

    @Slot(int)
    def closeOthers(self, key: int) -> None:
        """Close every tab of the mode in front but this one."""
        self.showTab(key)
        for tab in list(self._group.tabs):
            if tab.key != key:
                self.closeTab(tab.key)

    # ── Groups of tabs ────────────────────────────────────────────────────

    @Property(list, notify=tabsChanged)
    def tabSets(self) -> list[dict[str, Any]]:
        """The groups of the mode in front, in their order: key, name, color, and how many tabs."""
        keys = dict.fromkeys(tab.set for tab in self._group.tabs if tab.set in self._sets)
        return [{"key": key, "name": self._sets[key].name, "color": self._sets[key].color,
                 "tabs": len(self._tabs_in(key))} for key in keys]

    @Property(int, notify=tabsChanged)
    def tabsShown(self) -> int:
        """How many tabs the strip shows, without those of folded groups."""
        return sum(not self._is_folded(tab) for tab in self._group.tabs)

    def _tabs_in(self, key: int) -> list[BrowserTab]:
        return [tab for tab in self._group.tabs if tab.set == key]

    def _is_folded(self, tab: BrowserTab) -> bool:
        return tab.set in self._sets and self._sets[tab.set].folded

    def _new_set(self) -> int:
        """A group without tabs yet, in a color of its own."""
        key = max((*self._sets, *(closed.set.key for closed in self._closed if closed.set)), default=0) + 1
        self._sets[key] = TabSet(key, color=next_color(self._sets.values()))
        return key

    def _outside(self, key: int) -> BrowserTab | None:
        """The tab nearest to a group that isn't in it nor folded away, the ones after it first."""
        tabs = self._group.tabs
        end = tabs.index(self._tabs_in(key)[-1])
        return next((tab for tab in (*tabs[end:], *reversed(tabs[:end])) if tab.set != key and not self._is_folded(tab)), None)

    @Slot("QVariantList", bool)
    def openPages(self, pages: list[dict[str, str]], together: bool) -> None:
        """Open pages (each with its address and title) in tabs of their own, `together` as a new group. The first
        comes to the front, in the place of an empty tab."""
        if not pages:
            return
        front = self._front
        key = self._new_set() if together else front.set if front.blank else 0
        tabs = [self._new_tab(self._private, page["address"], page["title"]) for page in pages]
        beside = front
        for tab in tabs:
            tab.set = key
            self._group.add(tab, beside=beside)
            beside = tab
        self._bring_up(tabs[0])
        if front.blank:
            self._group.remove(front)
            self._list_tabs()
            self._end_tab(front)

    @Slot(int, int)
    def putInSet(self, tab_key: int, key: int) -> None:
        """Move a tab to the end of a group, or with 0, make a group of it."""
        tab = self._tab(tab_key)
        if tab is None or key and key not in self._sets or tab.set == key != 0:
            return
        if key:
            self._group.move([tab], self._tabs_in(key)[-1])
        else:
            self._step_out(tab)
        tab.set = key or self._new_set()
        self._list_tabs()

    @Slot(int)
    def takeOut(self, tab_key: int) -> None:
        """Take a tab out of its group."""
        tab = self._tab(tab_key)
        if tab is not None and tab.set:
            self._step_out(tab)
            self._list_tabs()

    def _step_out(self, tab: BrowserTab) -> None:
        """Out of its group, to right after it."""
        others = [other for other in self._tabs_in(tab.set) if other is not tab] if tab.set else []
        if others:
            self._group.move([tab], others[-1])
        tab.set = 0

    @Slot(int, str)
    def nameSet(self, key: int, name: str) -> None:
        self._change_set(key, name=name.strip())

    @Slot(int, int)
    def colorSet(self, key: int, color: int) -> None:
        if 0 <= color < SET_COLORS:
            self._change_set(key, color=color)

    def _change_set(self, key: int, **values: Any) -> None:
        if key in self._sets:
            self._sets[key] = replace(self._sets[key], **values)
            self._list_tabs()

    @Slot(int)
    def foldSet(self, key: int) -> None:
        """Fold a group's tabs away, or show them again. The one in front makes way for a tab outside."""
        if key not in self._sets:
            return
        folded = not self._sets[key].folded
        if folded and self._front.set == key:
            self._bring_up(self._outside(key) or self._add_tab(self._private))
        self._change_set(key, folded=folded)

    @Slot(int)
    def newTabIn(self, key: int) -> None:
        """A new tab at the end of a group."""
        tabs = self._tabs_in(key)
        if key in self._sets and tabs:
            self._bring_up(self._add_tab(self._private, opener=tabs[-1]))
            self.addressRequested.emit()

    @Slot(int)
    def ungroup(self, key: int) -> None:
        """Let go of a group; its tabs stay."""
        for tab in self._tabs_in(key):
            tab.set = 0
        self._list_tabs()

    @Slot(int)
    def closeSet(self, key: int) -> None:
        """Close a group's tabs."""
        tabs = self._tabs_in(key)
        if key not in self._sets or not tabs:
            return
        outside = self._outside(key)
        if self._front in tabs and outside is not None:
            self._bring_up(outside)
        # The one in front last, so that none of the others comes to the front and opens.
        for tab in sorted(tabs, key=lambda tab: tab is self._front):
            self.closeTab(tab.key)

    def _end_tab(self, tab: BrowserTab) -> None:
        """A tab has left its mode: end its page and what it asked for, and Incognito with the last one."""
        if self._analyze.owner is tab:
            self._analyze.clear()
        tab.sleep()
        tab.deleteLater()
        if tab.private and not self._groups[True].tabs:
            self._end_private()

    def _end_private(self) -> None:
        self._end_browser(True)
        self._forget_private()

    def _forget_private(self) -> None:
        self._blockers.forget_private()
        if self._analyze.private:
            self._analyze.clear()  # the video's name goes with it; a download of it goes on

    # ── Blocking ──────────────────────────────────────────────────────────

    @Property(str, notify=changed)
    def site(self) -> str:
        """The site of the page in front, as people name it."""
        return host_of(self._front.address)

    @Property(str, notify=changed)
    def blocking(self) -> str:
        """What the shield shows: "on"; "allowed" on a site whose ads are let through; "off"; "waiting" until the
        blockers are there; "later" in an Incognito begun without them; "failed"."""
        running = self._running.get(self._private)
        if not self._blockers.on:
            return "off"
        if running is not None and running.setup is None:
            return "later"
        site = host_of(self._front.address)
        if site and self._blockers.allows(site, self._private):
            return "allowed"
        if running is None or running.blocks:
            return "on"
        over = running.blocks is False and not self._blockers.busy and not running.retrying
        return "failed" if over else "waiting"

    @Property(bool, notify=changed)
    def preparing(self) -> bool:
        """True while the page in front waits for the blockers' first start, which takes long enough to say so."""
        running = self._running.get(self._private)
        return self._front.held and running is not None and running.first and bool(running.held)

    @Slot()
    def openUnblocked(self) -> None:
        """Don't wait for the blockers any longer."""
        running = self._running.get(self._private)
        if running is not None:
            self._let_go(running)

    @Slot(bool)
    def allowSite(self, allowed: bool) -> None:
        """Let the ads of the site in front through, or block them again; its page loads anew."""
        running = self._running.get(self._private)
        if running is not None:
            running.again = self._front
        self._blockers.allow(host_of(self._front.address), allowed, self._private)

    @Slot()
    def tryBlocking(self) -> None:
        """Set the blockers up once more, and fetch them if they aren't here."""
        self._blockers.needed()
        self._block_anew()

    def _blockers_changed(self) -> None:
        if not self._blockers.busy and not self._blockers.ready:  # they couldn't be fetched
            for running in self._running.values():
                self._let_go(running)
        self.changed.emit()

    def _block_anew(self) -> None:
        """What is blocked changed: every running browser follows."""
        for private, running in self._running.items():
            if running.setup is not None:
                running.blocks = running.blocks or None  # what failed is tried again
                running.tries = 0
                running.setup.apply(self._blockers.wanted(private))
        self.changed.emit()

    def _blocked(self, running: _Running, outcome: Outcome) -> None:
        """A browser's blockers are set up, or couldn't be."""
        if self._running.get(running.private) is not running:
            return
        running.blocks = outcome.working
        if outcome.working:
            running.first = False
            self._let_go(running)
            self._protect(running)
            self._sparing.start()
        elif self._blockers.ready and not outcome.refused:  # else it goes on with the download, or the last version
            self._retry_blocking(running)
        again, running.again = running.again, None
        if again is not None and again.view is not None and again.ready:
            again.view.reload()
        self.changed.emit()
        self._tidying.start()  # a browser started only for this ends
        if outcome.refused:
            self._blockers.refused(outcome.refused)
            if running.blocks is False:  # there is no version before to go back to
                self._let_go(running)

    def _retry_blocking(self, running: _Running) -> None:
        """Set up what failed once more, after a while that grows; the first pages stop waiting after the last try."""
        if running.tries >= len(_BLOCKING_TRIES_MS):
            self._let_go(running)
            return

        def again() -> None:
            running.retrying = False
            if self._running.get(running.private) is running and running.blocks is False and running.setup is not None:
                running.blocks = None
                running.setup.apply(self._blockers.wanted(running.private))

        running.retrying = True
        QTimer.singleShot(_BLOCKING_TRIES_MS[running.tries], self, again)
        running.tries += 1

    def _protect(self, running: _Running) -> None:
        """The blockers work: load the pages again that opened without them, or offer to once they are in use."""
        since, running.bare_since = running.bare_since, 0.0
        if not since or not self._blockers.on:
            return
        fresh = time.monotonic() - since < _FRESH_S
        for tab in self._groups[running.private].tabs:
            if tab.view is None or not tab.ready or tab is running.again:
                continue
            if fresh:
                tab.view.reload()
            else:
                tab.say("Ad blocking is ready. Reload the page to use it.", "reload")

    def _keep_spare(self) -> None:
        running = next(iter(self._running.values()), None)
        if running is not None:
            self._spare.keep(self._blockers.wanted(False), int(self._page_window().winId()), *running.network)

    def when_blocking(self, tab: BrowserTab, run: Callable[[], None]) -> None:
        running = self._running.get(tab.private)
        if running is None or running.held is None:
            run()
            return
        running.held.append(run)
        QTimer.singleShot(_FIRST_BLOCKING_WAIT_MS if running.first else _BLOCKING_WAIT_MS, self,
                          lambda: self._let_go(running))

    def _let_go(self, running: _Running) -> None:
        """The first pages open."""
        held, running.held = running.held, None
        if held is None:
            return
        if running.setup is not None and not running.blocks:
            running.bare_since = time.monotonic()
        for run in held:
            run()
        self.changed.emit()

    # ── Signing in ────────────────────────────────────────────────────────

    @Slot(result=bool)
    def canSignIn(self) -> bool:
        """True when signing in to a site for its downloads can happen here."""
        return bool(runtime_version())

    @Slot(str)
    def signIn(self, site_key: str) -> None:
        """Open a site's sign-in page in a tab of its own, which closes once that is done."""
        site = self._sign_ins.site(site_key)
        normal = self._groups[False]
        tab = next((tab for tab in normal.tabs if tab.sign_in == site), None)
        if tab is None:
            tab = BrowserTab(self, next(self._keys), False, site.login_url, parent=self, sign_in=site)
            normal.add(tab)
        self._bring_up(tab)

    def settled(self, tab: BrowserTab) -> None:
        if tab.sign_in is not None and _REFUSED_PAGE in tab.address:
            refused = tab.sign_in.key
            self.closeTab(tab.key)
            self.signInRefused.emit(refused)
            return
        site = self._site_of(tab)
        if site is None:
            return
        if not shows_account(site):
            if tab.sign_in is not None:
                tab.say(f"Signed in to {site.label}?", "signed_in")
            return
        self._read_session(tab, site, lambda web: self._compare(tab, site, web))

    def _compare(self, tab: BrowserTab, site: Site, web: list[Cookie]) -> None:
        """A page's site has been asked for its session: its downloads use it too."""
        session = self._sign_ins.web_session(site, web)
        if session is WebSession.SAME and tab.sign_in is not None and site not in self._sign_ins.followed_sites():
            self._use_session(tab, site, web)  # in place of another browser's session
        elif session is WebSession.SAME:
            self._sign_ins.follow_web_session(site, web)
            if tab.sign_in is not None:
                tab.say("Sign in again, or with another account.")
        elif session is not WebSession.NONE:
            self._use_session(tab, site, web)

    def use_sign_in(self, tab: BrowserTab) -> None:
        site = self._site_of(tab)
        if site is not None:
            self._read_session(tab, site, lambda web: self._use_session(tab, site, web))

    def _use_session(self, tab: BrowserTab, site: Site, web: list[Cookie]) -> None:
        if not self._sign_ins.use_web_session(site, web, quiet=tab.sign_in is None):
            self.notice.emit(f"Not signed in to {site.label} yet.")
        elif tab.sign_in is not None:
            front = tab is self._front
            if self._private:
                tab.sign_in = None  # behind Incognito, it stays open as any other tab
            else:
                self.closeTab(tab.key)
            if front:
                self.signInFinished.emit()

    def _site_of(self, tab: BrowserTab) -> Site | None:
        """The site of a tab's page, when it is one to sign in to; None while the page of a sign-in is another's."""
        site = resolve_site(host_of(tab.address))
        if tab.sign_in is not None:
            return tab.sign_in if site.key == tab.sign_in.key else None
        known = site_by_key(site.key) is not None
        return site if known and site.signs_in else None

    def _awake(self) -> WebView | None:
        """An open page of Normal's; None while all its tabs sleep."""
        return next((tab.view for tab in self._groups[False].tabs if tab.view is not None and tab.ready), None)

    def _follow_sessions(self) -> None:
        """Pages renew their site's cookies while they are open: hand them on to the downloads' sign-ins."""
        view, sites = self._awake(), self._sign_ins.followed_sites()
        if view is None or not sites:
            return

        def told(cookies: list[PageCookie]) -> None:
            for site in sites:
                self._hand_on(site, cookies)

        view.cookies("", told)

    def _hand_on(self, site: Site, cookies: list[PageCookie]) -> None:
        web = for_site(map(_kept_cookie, cookies), site)
        session = self._sign_ins.web_session(site, web)
        if session is WebSession.SAME:
            self._sign_ins.follow_web_session(site, web)
        elif session is not WebSession.NONE:
            self._sign_ins.use_web_session(site, web, quiet=True)

    @Slot(str)
    def renewSession(self, site_key: str) -> None:
        """A download was turned away for want of a sign-in: it goes on by itself where the Browser has one it
        didn't use yet, or a newer one."""
        site, view, now = self._sign_ins.site(site_key), self._awake(), time.monotonic()
        if view is None or not shows_account(site) or now - self._renewed.get(site_key, -_RENEW_SECONDS) < _RENEW_SECONDS:
            return
        self._renewed[site_key] = now

        def told(cookies: list[PageCookie]) -> None:
            web = for_site(map(_kept_cookie, cookies), site)
            if self._sign_ins.is_newer(site, web):
                self._sign_ins.use_web_session(site, web, quiet=True)

        view.cookies("", told)

    def _read_session(self, tab: BrowserTab, site: Site, then: Callable[[list[Cookie]], None]) -> None:
        """then(the site's cookies in Normal), while the tab still shows the page."""
        view, address = tab.view, tab.address
        if view is None:
            return

        def told(cookies: list[PageCookie]) -> None:
            if tab.view is view and tab.address == address:
                then(for_site(map(_kept_cookie, cookies), site))

        view.cookies("", told)

    @Slot(str)
    def forgetSite(self, site_key: str) -> None:
        """A site was signed out of on the Sign-ins page: sign Normal's tabs out too."""
        domains = self._sign_ins.site(site_key).cookie_domains

        def meant(cookie: PageCookie) -> bool:
            return belongs_to(_kept_cookie(cookie), domains)

        awake = self._awake()
        if awake is not None:
            awake.forget_cookies(meant, lambda: None)
            return
        if not self._profiles.normal.is_dir():
            return
        view: WebView | None = None

        def ready() -> None:
            assert view is not None
            view.forget_cookies(meant, lambda: QTimer.singleShot(0, self, ended))

        def ended() -> None:
            assert view is not None
            view.close()
            self._tidying.start()

        try:
            running = self._running.get(False) or self._start_browser(False, _browser_network())
            view = running.browser.open(int(self._page_window().winId()), WebViewEvents(ready=ready))
            view.set_visible(False)
        except WebViewError as error:
            write_log(f"The Browser couldn't sign out of a site: {error}", "critical")

    @Slot()
    def reopenTab(self) -> None:
        """Open the Normal tab closed last, where it was."""
        if not self._closed:
            return
        last = self._closed.pop()
        normal = self._groups[False]
        tab = self._new_tab(False, last.address, last.title)
        if last.set is not None:
            tab.set = last.set.key
            self._sets.setdefault(tab.set, last.set)
        if last.place:
            normal.add(tab, beside=normal.tabs[min(last.place, len(normal.tabs)) - 1])
        else:
            normal.add_first([tab])
        self._bring_up(tab)

    @Slot(bool)
    def setPrivate(self, private: bool) -> None:
        """Switch between Normal's tabs and Incognito's. An Incognito that holds nothing yet ends here."""
        if private == self._private:
            return
        left = self._front
        if private and not self._groups[True].tabs:
            self._add_tab(True)
        front = self._groups[private].front
        assert front is not None
        self._bring_up(front)
        if left.private:
            self._forget_private()
            if left.blank:
                self._groups[True].remove(left)
                self._end_tab(left)

    @Slot()
    def wake(self) -> None:
        """The Browser page is on the screen: the page in front opens if it sleeps."""
        self._front.show()
        self._prepare_blocking()
        self._tidying.start()

    def _prepare_blocking(self) -> None:
        """Set the blockers up in a profile that never had them before a page needs them, while the speed dial shows."""
        if (not self._blockers.on or self._running or any(not old.private for old in self._closing)
                or not runtime_version() or has_blockers(self._profiles.normal)):
            return
        try:
            self._start_browser(False, _browser_network())
        except WebViewError as error:  # the first page tells
            write_log(f"The Browser couldn't be started for the ad blockers: {error}", "critical")

    def _tidy(self) -> None:
        """Put the pages out of sight the longest to sleep, but for those that play."""
        idle = sorted((tab for tab in self._every_tab if tab.view is not None and tab is not self._front),
                      key=lambda tab: tab.shown_at, reverse=True)
        for tab in idle[MAX_AWAKE - 1:]:
            if not tab.sounding:
                tab.sleep()
        for private in list(self._running):
            if not self._sets_up(private) and not any(tab.view is not None for tab in self._groups[private].tabs):
                self._end_browser(private)

    def _sets_up(self, private: bool) -> bool:
        """Whether Normal's browser is getting the blockers for the first time."""
        running = self._running[private]
        return not private and running.first and (running.blocks is None or running.retrying or self._blockers.busy)

    def _save(self) -> None:
        """Keep Normal's tabs for the next start."""
        normal = self._groups[False]
        now = []
        for tab in normal.tabs:
            if tab.address:
                known = self._sets.get(tab.set, _NO_SET)
                now.append({"address": tab.address, "title": tab.title, "front": int(tab is normal.front),
                            "set_key": known.key, "set_name": known.name, "set_color": known.color,
                            "set_folded": int(known.folded)})
        if now != self._saved:
            self._context.store.save_tabs(now)
            self._saved = now

    def forget_closed(self) -> None:
        """Forget the closed tabs that could be opened again, as they tell what was visited."""
        self._closed.clear()
        self.tabsChanged.emit()

    @Slot()
    def clearData(self) -> None:
        """Forget Normal's history, sign-ins, and site data. Its tabs stay, and load anew."""
        self._context.store.clear_visits()
        self.forget_closed()
        for tab in self._groups[False].tabs:
            if tab.blank:
                tab.forget()
        self.changed.emit()
        awake = [tab.view for tab in self._groups[False].tabs if tab.view is not None and tab.ready]
        if awake:
            def cleared(gone: bool) -> None:
                if not gone:
                    self.notice.emit(_NOT_CLEARED)
                    return
                running = self._running.get(False)
                if running is not None and running.setup is not None:
                    running.setup.forget_settings()
                    running.setup.apply(self._blockers.wanted(False))
                for view in awake:
                    view.reload()
                self.notice.emit("Browsing data cleared.")

            awake[0].clear_data(cleared)
            return
        self.runner.start(drop, self._profiles.normal,
                          on_done=lambda gone: self.notice.emit("Browsing data cleared." if gone else _NOT_CLEARED))

    # ── The browsers ──────────────────────────────────────────────────────

    @property
    def _view(self) -> WebView | None:
        return self._front.view if self._front.ready else None

    def make_view(self, tab: BrowserTab, events: WebViewEvents) -> WebView | None:
        """A page for the tab, in its mode's browser; None when that has to wait for the last one."""
        running = self._running.get(tab.private)
        if running is None:
            network = _browser_network()
            if not tab.private and any(not old.private and old.network != network for old in self._closing):
                self._waiting = True  # one profile takes one set of options at a time
                return None
            running = self._start_browser(tab.private, network)
        return running.browser.open(int(self._page_window().winId()), events)

    def _start_browser(self, private: bool, network: _Network) -> _Running:
        # Extensions do nothing in WebView2's InPrivate mode. An Incognito that blocks is a profile like any other,
        # new and deleted afterwards as well.
        blocks = self._blockers.on or not private
        running = _Running(private, self._profiles.new_private(blocks) if private else self._profiles.normal, network)
        try:
            running.browser = self._make_browser(running.profile, not blocks, lambda: self._exited(running), *network)
        except WebViewError:
            if private:
                self.runner.start(drop, running.profile)
            raise
        self._running[private] = running
        if blocks:
            running.setup = self._make_setup(running.browser, int(self._page_window().winId()), running.profile,
                                             lambda outcome: self._blocked(running, outcome), self)
            running.first = self._blockers.on and not has_blockers(running.profile)
            running.setup.apply(self._blockers.wanted(private))
            self._blockers.needed()
        else:
            self._let_go(running)
        return running

    def _end_browser(self, private: bool) -> None:
        """Close a mode's browser; an Incognito one's profile goes once its process has ended."""
        running = self._running.pop(private, None)
        if running is not None:
            self._closing.append(running)
            self._stop_blocking(running)
            running.browser.close()

    def _stop_blocking(self, running: _Running) -> None:
        """A browser ends: whatever waits for its blockers is dropped."""
        running.held = None
        if running.setup is not None:
            running.setup.stop()
            running.setup.deleteLater()

    def _exited(self, running: _Running) -> None:
        if running in self._closing:
            self._closing.remove(running)
        elif self._running.get(running.private) is running:  # it ended by itself
            del self._running[running.private]
            self._stop_blocking(running)
        if running.private:
            self.runner.start(drop, running.profile)
        if self._waiting and not self._private:
            self._waiting = False
            self._front.show()
            self.changed.emit()

    @Slot()
    def preferencesChanged(self) -> None:
        """The proxy or the DNS server changed: the pages open again with it."""
        try:
            network: _Network | None = _browser_network()
        except WebViewError:
            network = None
        changed = [private for private, running in self._running.items() if running.network != network]
        for private in changed:
            self._put_to_sleep(private)
        failed = [tab for tab in self._every_tab if tab.problem == _DNS_SILENT] if network != self._silent else []
        for tab in failed:
            tab.problem = ""  # it opens again when it is shown
        if self._private in changed or self._front in failed:
            self._front.show()
            self.changed.emit()

    def _put_to_sleep(self, private: bool) -> None:
        """Close a mode's browser; its tabs stay."""
        self._leave_fullscreen_window()
        for tab in self._groups[private].tabs:
            tab.sleep()
        self._end_browser(private)

    # ── What the tabs ask for ─────────────────────────────────────────────

    def name_unknown(self, tab: BrowserTab) -> None:
        """No site has the name, or the chosen DNS server answers nothing: only the server itself can tell."""
        network = load_settings().get("network", {})
        server = None if str(network.get("proxy", "") or "").strip() else chosen_server(network)
        if server is None:
            return
        view, address = tab.view, tab.address
        used = _Network("", server.for_browser())

        def told(silent: bool) -> None:
            if silent and tab.view is view and tab.address == address:
                self._silent = used
                tab.fail(_DNS_SILENT)

        self.runner.start(_is_silent, server, on_done=told)

    def is_front(self, tab: BrowserTab) -> bool:
        return tab is self._front

    def tab_changed(self, tab: BrowserTab) -> None:
        self._tabs.update(tab.key, _tab_row(tab))
        self._saving.start()
        if tab is self._front:
            self.changed.emit()

    def tab_found(self, tab: BrowserTab) -> None:
        if tab is self._front:
            self._list_choices()
            self.foundChanged.emit()

    def tab_said(self, tab: BrowserTab) -> None:
        if tab is self._front:
            self.messageChanged.emit()

    def tab_ready(self, tab: BrowserTab) -> None:
        self._place()
        if self._focus_waits and tab is self._front:
            self.focusFront()

    def window_asked(self, tab: BrowserTab, address: str, clicked: bool) -> None:
        """A link that opens a window of its own opens in a new tab. Another site's, which is mostly an
        advert's, waits for a yes, unless it was asked for a new tab with Ctrl or the middle button."""
        if not address.startswith(("https://", "http://")):
            return
        chosen = clicked and _new_tab_click()
        if clicked and (chosen or same_site(address, tab.address)):
            self.open_beside(tab, address, behind=chosen)
        else:
            tab.say(f"Blocked a pop-up from {host_of(address)}", "open", address)

    def open_beside(self, tab: BrowserTab, address: str, behind: bool = False) -> None:
        """Open an address in a new tab next to `tab`, in front unless it is to wait behind."""
        new = self._add_tab(tab.private, address, tab)
        if tab is self._front and not behind:
            self._bring_up(new)
        elif tab.private == self._private:
            self._list_tabs()

    def browser_stopped(self, tab: BrowserTab) -> None:
        """A mode's browser ended by itself: its tabs sleep, and the one in front says so."""
        for other in list(self._groups[tab.private].tabs):
            if other is self._front:
                other.fail(_STOPPED)
            else:
                other.sleep()

    def left_page(self) -> None:
        self.addressRequested.emit()

    def offer_video(self, tab: BrowserTab, video: PageVideo, page: str) -> None:
        self._analyze.show_page_video(video.info, page, tab.private, tab)
        self._show_options()

    def offer_link(self, tab: BrowserTab, address: str) -> None:
        if tab.private:
            self._analyze.read_private(address, tab)
        else:
            self._analyze.analyze(address, owner=tab)
        self._show_options()

    def _show_options(self) -> None:
        self.foundChanged.emit()
        self.optionsRequested.emit()

    def page_left(self, tab: BrowserTab) -> None:
        """Why the last page's link couldn't be read says nothing about the next one."""
        if self._analyze.owner is tab and self._analyze.error:
            self._analyze.clear()

    def visited(self, address: str, title: str, again: bool) -> None:
        store = self._context.store
        (store.name_visit if again else store.note_visit)(address, title)

    def key_pressed(self, key: int) -> bool:
        """The app's own keys, which work with the keyboard in the page too."""
        if sys.platform != "win32":
            return False
        control, shift, alt = (ctypes.windll.user32.GetKeyState(held) & 0x8000 != 0
                               for held in (_VK_CONTROL, _VK_SHIFT, _VK_ALT))
        name = _KEYS.get((control, shift, key), "") if not alt else "home" if key == _VK_HOME else ""
        if name:
            # Not within the browser's event: what the key does can close this very page.
            QTimer.singleShot(0, self, lambda: self.press(name))
        return bool(name)

    @Slot(str)
    def press(self, name: str) -> None:
        """Do what one of the app's keys does (_KEYS); the page then in front gets the keyboard."""
        tabs: dict[str, Callable[[], None]] = {
            "home": self.home, "reopenTab": self.reopenTab, "closeTab": lambda: self.closeTab(self._front.key),
            "nextTab": lambda: self.stepTab(1), "previousTab": lambda: self.stepTab(-1)}
        if name in tabs:
            tabs[name]()
            self.focusFront()
        elif name == "newTab":
            self.newTab()
        elif name == "address":
            self.addressRequested.emit()
        elif name == "history":
            self.historyRequested.emit()
        else:
            self.keyPressed.emit(name)

    # ── Where the page is drawn ───────────────────────────────────────────

    def attach_window(self, root: QWindow) -> None:
        """The app's window: its pages follow it, and end when the window goes to the tray."""
        self._root = root
        for moved in (root.xChanged, root.yChanged):
            moved.connect(self._moved)
        root.visibleChanged.connect(self._window_shown)
        QGuiApplication.instance().focusWindowChanged.connect(self._focus_moved)  # type: ignore[union-attr]

    def _get_backdrop(self) -> QColor:
        return self.backdrop

    def _set_backdrop(self, color: QColor) -> None:
        self.backdrop = color
        for tab in self._every_tab:
            tab.follow_theme()

    # The color behind a page until it draws its own, which QML sets from the theme.
    pageBackdrop = Property(QColor, _get_backdrop, _set_backdrop)

    def _get_dark(self) -> bool:
        return self.dark

    def _set_dark(self, dark: bool) -> None:
        self.dark = dark
        for tab in self._every_tab:
            tab.follow_theme()

    # Pages follow the app's theme, which QML sets.
    darkPages = Property(bool, _get_dark, _set_dark)

    @Slot()
    def focusPage(self) -> None:
        """Give the page the keyboard, at its first control."""
        if self._view is not None:
            self._view.focus(1)

    @Slot()
    def focusFront(self) -> None:
        """Give the keyboard to the tab in front: its page, as soon as it is there, or a new tab's address bar."""
        self._focus_waits = self._front.view is not None and not self._front.ready
        if self._view is not None:
            self._view.focus()
        elif not self._focus_waits:
            self.addressRequested.emit()

    @Slot()
    def takeKeyboard(self) -> None:
        """Take the keyboard back from the page, for the app's own controls."""
        if self._root is not None and self._view is not None:
            ctypes.windll.user32.SetFocus(ctypes.c_void_p(int(self._root.winId())))

    def _focus_moved(self, window: QWindow | None) -> None:
        """Pass the keyboard on when Windows gives it to the page's window rather than the page (Alt+Tab).
        A click in the page moves it there by itself, and moving it again would undo the click: a
        player's full screen button is refused then. So this waits until the click has arrived."""
        if window is not None and window in (self._host, self._full):
            QTimer.singleShot(0, self, lambda: self._pass_keyboard(window))

    def _pass_keyboard(self, window: QWindow) -> None:
        if self._view is not None and window in (self._host, self._full) and _keyboard_window() == int(window.winId()):
            self._view.focus()

    def _moved(self) -> None:
        if self._view is not None:
            self._view.moved()

    def _window_shown(self, shown: bool) -> None:
        if shown:
            return
        if self._groups[True].tabs:
            self._private = False
            tabs, self._groups[True] = self._groups[True].tabs, TabGroup()
            for tab in tabs:
                self._end_tab(tab)
        self._put_to_sleep(False)
        self._show_front()

    def _place(self, *_moved: Any) -> None:
        """Fill the page's window with the tab in front, in Windows' own pixels."""
        self._cut_page()
        for tab in self._every_tab:
            if tab.view is None or not tab.ready:
                continue
            window = self._full if tab is self._full_tab else self._host
            if tab is not self._front or window is None:
                tab.view.set_visible(False)
                continue
            ratio = window.devicePixelRatio()
            tab.view.set_bounds(0, 0, round(window.width() * ratio), round(window.height() * ratio))
            tab.view.set_visible(window.isVisible())

    def tab_fullscreen(self, tab: BrowserTab, full: bool) -> None:
        """A video fills the screen in a window of its own, so the app's window stays as it is."""
        if not full:
            if tab is self._full_tab:
                self._leave_fullscreen_window()
            return
        host = self._page_window()
        if self._full is not None or tab.view is None or tab is not self._front:
            return
        window = _FullWindow()
        window.setFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        window.setTitle(tab.title)
        screen = self._root.screen() if self._root is not None else host.screen()
        window.setScreen(screen)
        window.setGeometry(screen.geometry())
        window.leaving.connect(lambda: tab.view.run(_LEAVE_FULLSCREEN) if tab.view is not None else None)
        for moved in (window.widthChanged, window.heightChanged, window.visibleChanged):
            moved.connect(self._place)
        self._full, self._full_tab = window, tab
        tab.view.move_to(int(window.winId()))
        window.showFullScreen()
        self._place()
        tab.view.focus()

    def _leave_fullscreen_window(self) -> None:
        window, self._full = self._full, None
        tab, self._full_tab = self._full_tab, None
        if window is None:
            return
        if tab is not None and tab.view is not None:
            tab.view.run(_LEAVE_FULLSCREEN)  # when another tab comes in front, the page doesn't know yet
            tab.view.move_to(int(self._page_window().winId()))
            self._place()
        window.hide()
        window.deleteLater()
        if self._root is not None:
            self._root.requestActivate()
            QTimer.singleShot(0, self, lambda: self._view.focus() if self._view is not None else None)

    # ── The page in front ─────────────────────────────────────────────────

    @Property(bool, notify=foundChanged)
    def optionsHere(self) -> bool:
        """True when the tab in front asked for what Download options show, or for the link that couldn't be read."""
        return self._analyze.owner is self._front

    @Property(str, notify=changed)
    def pageHolds(self) -> str:
        """What Download takes from the page as a whole, such as "playlist"; "" where its videos have their buttons."""
        return whole_page(self._front.address, self._front.sounding)

    @Slot()
    def findVideos(self) -> None:
        """Download: offer the video that plays, a choice of the page's videos, or what its link holds."""
        self._front.find_videos()

    @Slot()
    def listVideos(self) -> None:
        """List every video found on the page, to choose from."""
        self._front.list_videos()

    @Slot(int)
    def choose(self, place: int) -> None:
        """Show one of the videos to choose from in Download options."""
        self._front.choose(place)

    @Slot()
    def closeChoices(self) -> None:
        """Choose none of the videos."""
        self._front.close_choices()

    @Slot()
    def readLink(self) -> None:
        """Read the page's link the way Downloads does."""
        self._front.read_link()

    def _list_choices(self) -> None:
        if self._front.choices != self._listed:
            self._listed = self._front.choices
            self._choices.reset([_choice(place, video) for place, video in enumerate(self._listed)])

    @Slot()
    def dismiss(self) -> None:
        """Close the message."""
        self._front.dismiss()

    @Slot()
    def act(self) -> None:
        """Do what the message offers."""
        self._front.act()

    @Slot()
    def pausePlayers(self) -> None:
        """Pause the pages' players (a download's own player starts)."""
        for tab in self._every_tab:
            if tab.view is not None and tab.ready:
                tab.view.run(_PAUSE_ALL)

    def shutdown(self) -> None:
        """Quit: end the pages, and delete an Incognito profile as soon as its browser lets go of it."""
        self._waiting = False
        self._tidying.stop()
        self._following.stop()
        self._sparing.stop()
        self._saving.stop()
        self._save()
        self._leave_fullscreen_window()
        for tab in self._every_tab:
            tab.sleep()
        self._saving.stop()
        for private in list(self._running):
            self._end_browser(private)
        for running in self._closing:
            wait_for_exit(running.browser.process, _QUIT_WAIT_S)
            if running.private:
                drop(running.profile)
        self._closing.clear()
        self._spare.stop(_QUIT_WAIT_S)
        self.runner.shutdown(3000)


def _new_tab_click() -> bool:
    """Whether a link was clicked with Ctrl held or with the middle button, which ask for a new tab."""
    if sys.platform != "win32":
        return False
    state = ctypes.windll.user32.GetAsyncKeyState
    # The low bit says the button was pressed since the last look: by now it can be up again.
    return bool(state(_VK_CONTROL) & 0x8000) or bool(state(_VK_MIDDLE) & 0x8001)


def _keyboard_window() -> int:
    """The window of this app that Windows sends the keys to (0 for another program's)."""
    get_focus = ctypes.windll.user32.GetFocus
    get_focus.restype = ctypes.c_void_p
    return get_focus() or 0


def _browser_network() -> _Network:
    """Preferences' proxy or DNS server as the browser takes them. A name and password in the proxy stay
    out: they would show in the list of running programs, and the browser asks for them itself."""
    chosen = load_settings().get("network", {})
    proxy = str(chosen.get("proxy", "") or "").strip()
    if not proxy:
        server = chosen_server(chosen)
        return _Network("", server.for_browser() if server is not None else "")
    parts = urlsplit(proxy if "://" in proxy else f"http://{proxy}")
    match = _PROXY.match(f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}")
    if match is None:
        raise WebViewError(_BAD_PROXY)
    return _Network(f"{match[1].lower()}://{match[2]}{match[3] or ''}", "")


def _kept_cookie(cookie: PageCookie) -> Cookie:
    """A cookie of the Browser's as sign-ins are kept."""
    return Cookie(cookie.domain, cookie.path, cookie.name, cookie.value, cookie.secure, max(int(cookie.expires), 0),
                  include_subdomains=cookie.domain.startswith("."))


def _is_silent(server: DnsServer) -> bool:
    """On the pool: whether a DNS server gives no answer."""
    try:
        measure_server(server)
    except DnsError as error:
        write_log(f"Browser: the DNS server didn't answer: {error}", "critical")
        return True
    return False


def _tab_row(tab: BrowserTab) -> dict[str, Any]:
    """One row of the tab strip."""
    return {"key": tab.key, "name": tab.title or host_of(tab.address) or "New tab", "address": tab.address,
            "loading": tab.loading, "sounding": tab.sounding}


def _choice(place: int, video: PageVideo) -> dict[str, Any]:
    """One row of the videos to choose from: its quality and length, and its file and server."""
    parts = urlsplit(video.address)
    facts = [f"{video.height}p" if video.height else "", format_duration(video.duration) if video.duration else "",
             format_size(video.size) if video.size else ""]
    name = parts.path.rpartition("/")[2]
    return {"place": place, "quality": "  ·  ".join(fact for fact in facts if fact) or "Video",
            "detail": f"{name} from {parts.hostname}" if name else str(parts.hostname), "playing": video.playing}
