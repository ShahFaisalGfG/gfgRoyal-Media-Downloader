# browser_tab.py - one tab of the Browser page: its web page, and the page's videos
#
# The page is made when the tab is first shown, and put away while the tab sleeps. While it is open, the
# lists and media files it asks for are noted; Download reads them (core.page_media) and offers the video that
# plays, the one its own button on the page was pressed on, or the choice between several. What a tab needs of the
# browser around it is its TabHost, the controller.

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Protocol
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QColor

from gfgmd.controllers.analyze_ctrl import READ_WHOLE
from gfgmd.controllers.linked_page import LinkedPage
from gfgmd.core.page_media import (Cookie, Fetcher, Page, PageMedia, PageRequests, PageVideo, Player, current_player,
                                   media_kind, read_page, read_players, read_press)
from gfgmd.core.sites import Site, resolve_site, site_by_key
from gfgmd.core.sources import source_from_url
from gfgmd.services.browser_engine import WebView
from gfgmd.services.tasks import TaskRunner, unnamed_errors
from gfgmd.services.web_page import WebViewError, WebViewEvents, page_script

# A page that doesn't answer for its players is read without them.
_ANSWER_MS = 4000
VISIT_MS = 1000
# What a link to one video, and no feed of them, is read as.
_ONE_VIDEO = {"video", "short", "post"}

_PROTECTED = "This video is copy-protected, so it can't be downloaded."
_ONLY_MEDIA = "Only videos and music can be downloaded here."


class TabHost(Protocol):
    """What a tab needs of the browser around it."""

    runner: TaskRunner
    fetcher: Fetcher | None
    backdrop: QColor
    dark: bool

    def make_view(self, tab: BrowserTab, events: WebViewEvents) -> WebView | None:
        """A page for the tab; None while it has to wait. Raises WebViewError when there can't be one."""
        ...

    def is_front(self, tab: BrowserTab) -> bool: ...

    def tab_changed(self, tab: BrowserTab) -> None:
        """Its address, title, or state changed."""

    def page_left(self, tab: BrowserTab) -> None:
        """It goes to another page."""

    def tab_found(self, tab: BrowserTab) -> None:
        """What Download has to offer changed."""

    def tab_said(self, tab: BrowserTab) -> None:
        """Its message changed."""

    def tab_ready(self, tab: BrowserTab) -> None:
        """Its page is there, and has to be placed."""

    def when_blocking(self, tab: BrowserTab, run: Callable[[], None]) -> None:
        """Run once ads are blocked in the tab's browser, or that has taken too long."""

    def tab_fullscreen(self, tab: BrowserTab, full: bool) -> None: ...

    def window_asked(self, tab: BrowserTab, address: str, clicked: bool, behind: bool) -> None: ...

    def open_beside(self, tab: BrowserTab, address: str) -> None: ...

    def name_unknown(self, tab: BrowserTab) -> None:
        """Its page didn't open: the DNS gave no address for the site."""

    def browser_stopped(self, tab: BrowserTab) -> None:
        """The whole browser ended, with every page of the tab's mode."""

    def key_pressed(self, key: int, control: bool, shift: bool, alt: bool) -> bool: ...

    def settled(self, tab: BrowserTab) -> None:
        """A page of Normal's has settled: its site may have been signed in to."""

    def use_sign_in(self, tab: BrowserTab) -> None:
        """Use the session at the tab's site for downloads."""

    def left_page(self) -> None:
        """Tab went past the page's last control."""

    def offer_video(self, tab: BrowserTab, video: PageVideo, page: str) -> None:
        """Show a video found on `page` in Download options."""

    def offer_link(self, tab: BrowserTab, address: str) -> None: ...

    def visited(self, address: str, title: str, again: bool) -> None:
        """Put a page in Normal's history, or `again`, only give it the title it has now."""


class BrowserTab(QObject):
    """One tab, in Normal or Incognito. A new one is blank, and shows the speed dial."""

    def __init__(self, host: TabHost, key: int, private: bool, address: str = "", title: str = "",
                 opener: BrowserTab | None = None, parent: QObject | None = None, sign_in: Site | None = None) -> None:
        super().__init__(parent)
        self._host = host
        self.key, self.private, self.opener = key, private, opener
        self.set = opener.set if opener is not None else 0  # the group it is in; 0 for none
        self.sign_in = sign_in  # the site it was opened to sign in to; it closes once that is done
        self.title = title
        self.view: WebView | None = None
        self.ready = False
        self.loading = self.can_back = self.can_forward = self.sounding = False
        self.problem = ""  # why its page can't be opened
        self.message = self.action = self.target = ""
        self.shown_at = 0.0  # when it was last in front, to tell which has been out of sight the longest
        self._address = ""
        self._wanted = address  # opened as soon as the page is there
        self._left = ("", "")  # the page the speed dial took the place of: its address and title
        self._visited = ""  # the address last put in the history
        self.held = False  # the page is there, and waits for the blockers
        self._plain = False  # the page still has the app's color behind it
        self._page: object | None = None  # which page's events and answers still count
        # The page's media: what it asked for, and what was found when that was last read.
        self.requests = PageRequests()
        self.media: PageMedia | None = None
        self.asked = False  # Download was pressed, so what is found is offered
        self.choices: list[PageVideo] = []
        self._reading: object | None = None
        self._linked: LinkedPage | None = None  # the page of the thumbnail Download was pressed on
        self._visit = QTimer(self)
        self._visit.setSingleShot(True)
        self._visit.setInterval(VISIT_MS)
        self._visit.timeout.connect(self._note_visit)

    # ── What it shows ─────────────────────────────────────────────────────

    @property
    def address(self) -> str:
        """The page's address ("" in a new tab)."""
        return self._address or self._wanted

    @property
    def blank(self) -> bool:
        """True for a new tab."""
        return not self.address and self.view is None

    # ── The page ──────────────────────────────────────────────────────────

    def open(self, address: str) -> None:
        """Open an address, now or as soon as the page is there."""
        self._wanted, self.problem = address, ""
        self.dismiss()
        if self.view is None:
            self.forget()
            self._address = ""
            self._start()
        elif self.ready and not self.held:
            self._navigate()
        self._host.tab_changed(self)

    def show(self) -> None:
        """The tab is in front: open its page if it sleeps."""
        self.shown_at = time.perf_counter()
        if self.view is None:
            if self.address and not self.problem:
                self._start()

    def try_again(self) -> None:
        """Open the page that couldn't be opened."""
        self.problem = ""
        self.show()
        self._host.tab_changed(self)

    def _start(self) -> None:
        page = self._page = object()

        def mine(run: Callable[..., Any]) -> Callable[..., Any]:
            """An event of this page, dropped once another took its place."""
            return lambda *args: run(*args) if page is self._page else None

        events = WebViewEvents(
            ready=mine(self._ready), failed=mine(self.fail), crashed=mine(self._crashed),
            address=mine(self._address_changed), title=mine(self._title_changed), history=mine(self._history_changed),
            started=mine(lambda _address: self._loading_changed(True)),
            finished=mine(lambda _ok: self._loading_changed(False)),
            unresolved=mine(lambda: self._host.name_unknown(self)),
            response=mine(self._answered), fullscreen=mine(lambda full: self._host.tab_fullscreen(self, full)),
            new_window=mine(lambda address, clicked, behind: self._host.window_asked(self, address, clicked, behind)),
            file_offered=mine(self._file_offered), sounded=mine(self._sounded), said=mine(self._said),
            key=lambda *pressed: page is self._page and self._host.key_pressed(*pressed),
            left=mine(lambda _onward: self._host.left_page()))
        try:
            view = self._host.make_view(self, events)
        except WebViewError as error:
            self.fail(str(error))
            return
        if page is self._page:  # else it failed at once
            self.view = view

    def _ready(self) -> None:
        assert self.view is not None
        self.ready = self._plain = True
        self.follow_theme()
        self._host.tab_ready(self)
        self.held = self.loading = True
        page = self._page
        self._host.when_blocking(self, lambda: self._let_go() if page is self._page else None)
        self._host.tab_changed(self)

    def _let_go(self) -> None:
        """The wait for the blockers is over."""
        self.held = self.loading = False
        self._navigate()

    def follow_theme(self) -> None:
        """Show the page dark or light, as the app is."""
        if self.view is not None and self.ready:
            self._set_backdrop()
            self.view.set_dark(self._host.dark)

    def _set_backdrop(self) -> None:
        """The app's color before the first page and in the dark theme; else the white every browser draws a page
        without a color of its own on."""
        assert self.view is not None
        color = self._host.backdrop if self._plain or self._host.dark else QColor("white")
        self.view.set_background(color.red(), color.green(), color.blue())

    def _navigate(self) -> None:
        assert self.view is not None
        if self._wanted and not self.view.navigate(self._wanted):
            self.say("That address can't be opened.")

    def fail(self, message: str) -> None:
        """The page couldn't be made, or its browser ended: say so in its place."""
        self.sleep()
        self.problem = message
        self._host.tab_changed(self)

    def _crashed(self, whole: bool) -> None:
        if whole:
            self._host.browser_stopped(self)
        else:
            self.say("This page stopped working.", "reload")

    def sleep(self) -> None:
        """Put the page away to free its memory; the tab opens it again when it is shown."""
        if self.blank:
            return
        self._wanted, self._address = self.address, ""
        self._visit.stop()
        self._page = self._reading = None
        self.held = self.loading = self.can_back = self.can_forward = self.sounding = False
        self._forget_media()
        view, self.view, self.ready = self.view, None, False
        if view is not None:
            view.close()
        self._host.tab_changed(self)

    def home(self) -> None:
        """Show the speed dial; Back returns to the page."""
        if not self.blank:
            self._show_dial(page_before=True)

    def _show_dial(self, page_before: bool) -> None:
        """Show the speed dial in the page's place, which is one step back from it or one forward."""
        self._left = self.address, self.title
        self.sleep()
        self._wanted = self.title = self.problem = ""
        self.can_back, self.can_forward = page_before, not page_before
        self._host.tab_changed(self)

    def _come_back(self) -> None:
        """From the speed dial to the page it took the place of."""
        address, title = self._left
        self.open(address)
        self.title = title

    def forget(self) -> None:
        """On the speed dial: nothing to go back or forward to."""
        self._left = "", ""
        if self.view is None:
            self.can_back = self.can_forward = False

    def back(self) -> None:
        if self.blank:
            if self.can_back:
                self._come_back()
        elif self.view is not None and self.can_back:
            self.view.back()
        else:
            self._show_dial(page_before=False)

    def forward(self) -> None:
        if self.view is not None:
            self.view.forward()
        elif self.blank and self.can_forward:
            self._come_back()

    def reload(self) -> None:
        """Load the page again, or stop loading it."""
        if self.view is None:
            self.try_again()
        elif self.loading:
            self.view.stop()
        else:
            self.view.reload()

    # ── What the page does ────────────────────────────────────────────────

    def _address_changed(self, address: str, new_page: bool) -> None:
        self._address, self._wanted = ("" if address == "about:blank" else address), ""
        if new_page:
            if self._plain and self.view is not None:
                self._plain = False
                self._set_backdrop()
            self.title = ""
            self._reading = None
            self._forget_media(keep=address)
        self._visit.start()
        self._host.tab_changed(self)

    def _title_changed(self, title: str) -> None:
        self.title = title
        self._visit.start()
        self._host.tab_changed(self)

    def _history_changed(self, back: bool, forward: bool) -> None:
        self.can_back, self.can_forward = back, forward
        self._host.tab_changed(self)

    def _loading_changed(self, loading: bool) -> None:
        self.loading = loading
        self._host.tab_changed(self)

    def _sounded(self, sounding: bool) -> None:
        self.sounding = sounding
        self._host.tab_changed(self)

    def _note_visit(self) -> None:
        """Put the page in Normal's history, once it has settled."""
        if self.private or not self._address.startswith(("https://", "http://")):
            return
        # An address noted already only changed its title, or was loaded again.
        self._host.visited(self._address, self.title, self._address == self._visited)
        self._visited = self._address
        self._host.settled(self)

    def _file_offered(self, address: str, kind: str) -> None:
        """A file the page would save: a video or a song goes to Download options like any other."""
        if not media_kind(address, kind)[0]:
            self.say(_ONLY_MEDIA)
            return
        self.requests.add(address, 200, kind, self._address)
        self._find(Player(source=address))

    # ── Messages ──────────────────────────────────────────────────────────

    def say(self, message: str, action: str = "", target: str = "") -> None:
        """Show a message over the page, with the button it offers: "reload", "open", "signed_in", or "".
        """
        self.message, self.action, self.target = message, action, target
        self._host.tab_said(self)

    def dismiss(self) -> None:
        """Close the message."""
        if self.message:
            self.say("")

    def act(self) -> None:
        """Do what the message offers."""
        action, target = self.action, self.target
        self.dismiss()
        if action == "reload":
            self.reload()
        elif action == "open" and target:
            self._host.open_beside(self, target)
        elif action == "signed_in":
            self._host.use_sign_in(self)

    # ── The page's videos ─────────────────────────────────────────────────

    def _forget_media(self, keep: str = "") -> None:
        self.media, self.asked, self.choices = None, False, []
        linked, self._linked = self._linked, None
        if linked is not None:
            linked.close()
        self.requests.clear(keep=keep)
        self.dismiss()
        self._host.page_left(self)
        self._host.tab_found(self)

    def _answered(self, address: str, status: int, kind: str, referer: str, origin: str) -> None:
        self.requests.add(address, status, kind, referer, origin)

    def _said(self, text: str) -> None:
        """page.js speaks: a press of the button on one of the page's videos counts."""
        player = read_press(text)
        if player is not None and self._host.is_front(self):
            self._find(player)

    def find_videos(self) -> None:
        """Download: offer the video that plays, a choice of the page's videos, or what its link holds."""
        self._find(None)

    def _find(self, player: Player | None) -> None:
        """Offer the video of one player or, without one, of the player that plays."""
        if self.view is None or not self.address or self.asked:
            return
        self.close_choices()
        self.dismiss()
        if player is not None and player.preview and player.link and site_by_key(site_of(player.link)) is None:
            self._read_linked(player.link)
            return
        if (player is not None and player.preview) or site_of(self.address) in READ_WHOLE:
            self._offer_link(player)
            return
        self.asked = True
        self._host.tab_found(self)
        self._read(player)

    def _read_linked(self, link: str) -> None:
        """Offer the video of a link's page as its own player shows it, or else what yt-dlp reads there."""
        self.asked = True
        self._host.tab_found(self)

        def done(video: PageVideo | None, page: str) -> None:
            self._linked, self.asked = None, False
            if self._host.is_front(self):  # else Download is pressed again once it is
                if video is not None:
                    self._host.offer_video(self, video, page)
                else:
                    self._host.offer_link(self, link)
            self._host.tab_found(self)

        self._linked = LinkedPage(self._host, self, link, done)

    def _read(self, wanted: Player | None) -> None:
        """Ask the page for its players and the browser for its cookies, then read the page's media."""
        view = self.view
        if view is None:
            return
        reading = self._reading = object()
        waiting = True

        def start(players: tuple[Player, ...], image: str, cookies: list[Cookie]) -> None:
            nonlocal waiting
            if not waiting or reading is not self._reading:
                return
            waiting = False
            meant = wanted or current_player(players)
            page = Page(self.address, self.title, view.user_agent, self.private, image, players, tuple(cookies))
            work = unnamed_errors(read_page) if self.private else read_page
            self._host.runner.start(work, page, list(self.requests), self._host.fetcher,
                                    on_done=lambda media: self._media_read(reading, media, meant, players),
                                    on_error=lambda _message: self._media_read(reading, PageMedia(), meant, players))

        def told(answers: list[str]) -> None:
            players, image = read_players(answers)
            view.cookies("", lambda cookies: start(players, image, cookies))

        QTimer.singleShot(_ANSWER_MS, self, lambda: start((), "", []))
        view.ask_frames(f"({page_script()})()", told)

    def _media_read(self, reading: object, media: PageMedia, player: Player | None, players: tuple[Player, ...]) -> None:
        if reading is not self._reading:  # another page opened in the meantime
            return
        self._reading = None
        self.media, self.asked = media, False
        self._offer(media, player, players)
        self._host.tab_found(self)

    def _offer(self, media: PageMedia, player: Player | None, players: tuple[Player, ...]) -> None:
        """Show the video of the player, one of the page's `players`, in Download options or, without a player,
        what the page holds; else say what stands in the way, or read a link."""
        known = site_by_key(site_of(self.address)) is not None
        video = media.meant_by(player, players, known) if player is not None else media.clear
        if not self._host.is_front(self):
            pass  # Download is pressed again once it is
        elif video is not None:
            self._host.offer_video(self, video, self.address)
        elif player is None and media.videos:
            self.list_videos()
        elif media.protected:
            self.say(_PROTECTED)
        else:
            self._offer_link(player)

    def _offer_link(self, player: Player | None) -> None:
        """Read the link a player is a preview of, or that of its post in a feed of a site the app knows; else the
        page's own, never one of the videos beside it."""
        if player is not None and player.link and (player.preview or _is_feed(self.address)):
            self._host.offer_link(self, player.link)
        else:
            self.read_link()

    def list_videos(self) -> None:
        """List every video found on the page, to choose from."""
        if self.media is not None:
            self.choices = list(self.media.videos)
            self._host.tab_found(self)

    def choose(self, place: int) -> None:
        """Offer one of the videos to choose from."""
        if 0 <= place < len(self.choices):
            video = self.choices[place]
            self.close_choices()
            self._host.offer_video(self, video, self.address)

    def close_choices(self) -> None:
        """Choose none of the videos."""
        if self.choices:
            self.choices = []
            self._host.tab_found(self)

    def read_link(self) -> None:
        """Read the page's link the way Downloads does."""
        if self.address:
            self.close_choices()
            self.dismiss()
            self._host.offer_link(self, self.address)


def host_of(address: str) -> str:
    """An address's server, as people name it."""
    return (urlsplit(address).hostname or "").lower().removeprefix("www.")


def same_site(address: str, other: str) -> bool:
    """Whether two addresses are one site's: the same server, or one a part of the other's name."""
    first, second = host_of(address), host_of(other)
    return first == second or first.endswith(f".{second}") or second.endswith(f".{first}")


def site_of(address: str) -> str:
    return resolve_site(host_of(address)).key


def _is_feed(address: str) -> bool:
    """Whether a page is one of many posts, on a site the app knows."""
    if site_by_key(site_of(address)) is None:
        return False
    try:
        return source_from_url(address).kind not in _ONE_VIDEO
    except ValueError:  # no link the app reads
        return True


# What a page whose link holds more than one video is called.
_WHOLE = {"playlist": "playlist", "channel": "channel", "profile": "profile", "post": "post"}


def whole_page(address: str, sounding: bool) -> str:
    """What a page's own link downloads that no button on the page does: "playlist", "channel", "profile", "post", or
    the "page" of a site the app knows, or that plays what page.js can't see; "" when there is no such thing."""
    try:
        source = source_from_url(address)
    except ValueError:  # no link the app reads
        return ""
    if source.site == "spotify" and source.kind == "video":
        return "song"
    if source.video_id:  # a video opened from its playlist: the button under it asks which is meant
        return ""
    inner = len(urlsplit(address).path) > 1
    if source.kind == "generic" and inner and (sounding or site_by_key(source.site) is not None):
        return "page"
    return _WHOLE.get(source.kind, "")
