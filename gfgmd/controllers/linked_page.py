# linked_page.py - reads the page a thumbnail leads to, for the best quality of its video
#
# yt-dlp reads a page of a site it doesn't know from its HTML alone, which often names only a small file for
# search engines. The page's own player asks for more, so the page is opened out of sight in the tab's browser,
# without sound, until it has asked for its video or has had time to. Nothing on it is pressed or started.

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer

from gfgmd.core.page_media import FILE, Cookie, Page, PageMedia, PageRequests, PageVideo, linked_video, read_named, \
    read_page, read_players
from gfgmd.services.browser_engine import WebView
from gfgmd.services.tasks import unnamed_errors
from gfgmd.services.web_page import WebViewError, WebViewEvents, page_script

if TYPE_CHECKING:
    from gfgmd.controllers.browser_tab import BrowserTab, TabHost

_LOOK_MS = 250
# How long the page may take, how long after it has loaded its player may, and how long other lists may follow the first.
_MOST_SECONDS = 15.0
_AFTER_LOADING = 3.0
_AFTER_LIST = 0.8
# A page that doesn't answer is read without what it says.
_ANSWER_MS = 4000
# Beside the window rather than hidden: a page that knows it is hidden may not set its player up.
_PLACE = (-4000, -4000, 1280, 720)


class LinkedPage(QObject):
    """The page behind a link of `tab`, open until `done(its video or None, its address)` has been called."""

    def __init__(self, host: TabHost, tab: BrowserTab, link: str, done: Callable[[PageVideo | None, str], None]) -> None:
        super().__init__(tab)
        self._host, self._private, self._done = host, tab.private, done
        self._link = self._address = link
        self._title = ""
        self._requests = PageRequests()
        self._view: WebView | None = None
        self._over = False
        self._started = time.monotonic()
        self._loaded = self._listed = 0.0
        self._looking = QTimer(self)
        self._looking.setInterval(_LOOK_MS)
        self._looking.timeout.connect(self._look)
        try:
            self._view = host.make_view(tab, WebViewEvents(
                ready=self._ready, failed=lambda _why: self._end(None), crashed=lambda _whole: self._end(None),
                address=self._opened, title=self._titled, finished=self._finished, response=self._answered))
        except WebViewError:
            self._end(None)
            return
        if self._view is None:
            self._end(None)
        elif not self._over:
            self._looking.start()

    def close(self) -> None:
        """End the page without an answer."""
        self._over = True
        self._looking.stop()
        view, self._view = self._view, None
        if view is not None:
            view.close()
        self.deleteLater()

    def _ready(self) -> None:
        if self._over:
            return
        if self._view is None:
            QTimer.singleShot(0, self, self._ready)  # its browser answered before the page was handed over
            return
        self._view.set_muted(True)
        self._view.set_bounds(*_PLACE)
        if not self._view.navigate(self._link):
            self._end(None)

    def _opened(self, address: str, new_page: bool) -> None:
        self._address = address
        if new_page:
            self._requests.clear(keep=address)
            self._loaded = self._listed = 0.0

    def _titled(self, title: str) -> None:
        self._title = title

    def _finished(self, _ok: bool) -> None:
        self._loaded = time.monotonic()

    def _answered(self, address: str, status: int, kind: str, referer: str, origin: str) -> None:
        self._requests.add(address, status, kind, referer, origin)
        if not self._listed and any(request.kind != FILE for request in self._requests):
            self._listed = time.monotonic()

    def _look(self) -> None:
        now = time.monotonic()
        settled = (self._listed and self._loaded and now - self._listed > _AFTER_LIST
                   or self._loaded and now - self._loaded > _AFTER_LOADING)
        if settled or now - self._started > _MOST_SECONDS:
            self._looking.stop()
            self._read()

    def _read(self) -> None:
        """Ask the page what it says of its video, and read that with what it asked for."""
        view = self._view
        if view is None:
            return
        asked = False

        def start(answers: list[str], cookies: list[Cookie]) -> None:
            nonlocal asked
            if asked or self._over:
                return
            asked = True
            players, image = read_players(answers)
            page = Page(self._address, self._title, view.user_agent, self._private, image, players, tuple(cookies))
            seen = list(self._requests)
            named, seconds = read_named(answers, page.address)
            work = unnamed_errors(read_page) if self._private else read_page
            self._host.runner.start(
                work, page, [*named, *seen], self._host.fetcher,
                on_done=lambda media: self._chosen(media, page, seconds, frozenset(request.address for request in seen)),
                on_error=lambda _message: self._end(None))

        QTimer.singleShot(_ANSWER_MS, self, lambda: start([], []))
        view.ask_frames(f"({page_script()})()(true)", lambda answers: view.cookies("", lambda cookies: start(answers, cookies)))

    def _chosen(self, media: PageMedia, page: Page, seconds: float, asked: frozenset[str]) -> None:
        self._end(linked_video(media, page.players, seconds, asked))

    def _end(self, video: PageVideo | None) -> None:
        if self._over:
            return
        self._over = True
        # Not within an event of the page itself, which this ends.
        QTimer.singleShot(0, self, lambda: self._tell(video))

    def _tell(self, video: PageVideo | None) -> None:
        self.close()
        self._done(video, self._address)
