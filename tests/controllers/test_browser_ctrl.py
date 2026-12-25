"""The Browser page, with a stand-in for the browser: modes, history, a page's videos, and what is kept."""

import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from gfgmd.controllers import browser_ctrl, browser_tab
from gfgmd.controllers.analyze_ctrl import AnalyzeController
from gfgmd.controllers.blockers_ctrl import BlockersController
from gfgmd.controllers.browser_ctrl import BrowserController
from gfgmd.controllers.queue_ctrl import QueueController
from gfgmd.controllers.signins_ctrl import SignInsController
from gfgmd.core.blockers import Update
from gfgmd.core.page_media import Cookie
from gfgmd.core.secure_dns import DnsError
from gfgmd.core.tools import ToolSet
from gfgmd.services.blocker_setup import Outcome, Wanted
from gfgmd.services.context import AppContext
from gfgmd.services.notifier import Notifier
from gfgmd.services.tool_manager import ToolManager
from gfgmd.services import webview2
from gfgmd.services.webview2 import WebViewError, WebViewEvents
from gfgmd.utils.settings import get_default_settings, load_settings, save_settings

SITE = "https://site.test"
PAGE = f"{SITE}/watch/7"
MASTER = '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2"\n1080.m3u8'
PIECES = "\n".join(["#EXTM3U", *["#EXTINF:4.0,", "piece.ts"] * 6, "#EXT-X-ENDLIST"])


class FakeBrowser:
    """A browser whose process ends when the test says so."""

    made: list["FakeBrowser"] = []

    def __init__(self, profile: Path, private: bool, exited: Callable[[], None], proxy: str = "",
                 dns: str = "") -> None:
        self.profile, self.private, self.exited, self.proxy, self.dns = profile, private, exited, proxy, dns
        self.process = 0
        self.closed = False
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "Cookies").write_text("site.test", encoding="utf-8")
        FakeBrowser.made.append(self)

    def open(self, _window: int, events: WebViewEvents) -> "FakeView":
        return FakeView(events)

    def close(self) -> None:
        self.closed = True


class FakeView:
    """What a tab asks of its page, which the test answers for."""

    made: list["FakeView"] = []

    def __init__(self, events: WebViewEvents) -> None:
        self.events = events
        self.asked: list[str] = []
        self.opened: list[str] = []
        self.players: list[dict[str, Any]] = []
        self.jar = [Cookie("session", "ok", "site.test", "/", True)]
        self.user_agent = "Mozilla/5.0 Chrome/159.0.0.0 Safari/537.36 Edg/159.0.0.0"
        self.closed = False
        FakeView.made.append(self)

    def navigate(self, address: str) -> bool:
        self.opened.append(address)
        return True

    def ask_frames(self, _script: str, answer: Any) -> None:
        answer([json.dumps({"players": self.players, "image": ""})])

    def cookies(self, _address: str, answer: Any) -> None:
        answer(self.jar)

    def forget_cookies(self, meant: Any, done: Any) -> None:
        self.jar = [cookie for cookie in self.jar if not meant(cookie)]
        done()

    def clear_data(self, done: Any) -> None:
        self.asked.append("clear_data")
        done()

    def run(self, script: str) -> None:
        self.asked.append(script)

    def close(self) -> None:
        self.closed = True

    def set_dark(self, dark: bool) -> None:
        self.asked.append("set_dark")
        self.dark = dark

    def __getattr__(self, name: str) -> Any:
        return lambda *_args: self.asked.append(name)

    # What a page does, as the browser would report it.

    def show(self, address: str, title: str = "Harbour") -> None:
        self.events.started(address)
        self.events.address(address, True)
        self.events.title(title)
        self.events.finished(True)

    def press(self, **video: Any) -> None:
        self.events.said(json.dumps({"press": video}))

    def request(self, address: str, kind: str = "") -> None:
        self.events.response(address, 200, kind, PAGE, SITE)


class FakeSetup:
    """The blockers of one browser, which answer at once unless the test holds them back."""

    made: list["FakeSetup"] = []
    waits = False

    def __init__(self, _browser: FakeBrowser, _window: int, profile: Path, finished: Callable[[Outcome], None],
                 _parent: object) -> None:
        self.profile, self.finished = profile, finished
        self.asked: list[Wanted] = []
        self.stopped = self.forgot = False
        FakeSetup.made.append(self)

    def apply(self, wanted: Wanted) -> None:
        self.asked.append(wanted)
        if not FakeSetup.waits:
            self.finished(Outcome(True))

    def forget_settings(self) -> None:
        self.forgot = True

    def stop(self) -> None:
        self.stopped = True

    def deleteLater(self) -> None:
        pass


class Servers:
    """The page's servers: a 1080p list, and files."""

    def __init__(self) -> None:
        self.texts = {f"{SITE}/{name}/master.m3u8": MASTER for name in ("main", "other")}
        self.texts |= {f"{SITE}/main/1080.m3u8": PIECES, f"{SITE}/other/1080.m3u8": PIECES.replace("4.0", "9.0")}

    def text(self, address: str, _referer: str, _origin: str) -> tuple[str, str] | None:
        return (address, self.texts[address]) if address in self.texts else None

    def size(self, _address: str, _referer: str, _origin: str) -> int:
        return 0


@pytest.fixture
def context(tmp_path: Path, monkeypatch) -> Iterator[AppContext]:
    context = AppContext(tmp_path / "local")
    monkeypatch.setattr(context, "tools", lambda: ToolSet("FAKE-YT-DLP", "ffmpeg", "ffprobe", "deno"))
    settings = get_default_settings()
    settings["downloads"]["folder"] = str(tmp_path / "Downloads")
    settings["notifications"]["enabled"] = False
    settings["browser"]["block_ads"] = False
    save_settings(settings)
    yield context
    context.close()


@pytest.fixture
def queue(qapp, context):
    queue = QueueController(context, ToolManager(context), Notifier(lambda: None, lambda path: None))
    queue.pauseAll()
    yield queue
    queue.shutdown()


@pytest.fixture
def analyze(context, queue):
    return AnalyzeController(context, queue)


@pytest.fixture
def sign_ins(context):
    controller = SignInsController(context, runner=lambda _command, _on_line, _stop: (0, False))
    yield controller
    controller.shutdown()


@pytest.fixture
def blockers(qapp, context):
    controller = BlockersController(context, lambda: False, updater=lambda _root, _cancel: Update())
    yield controller
    controller.shutdown()


@pytest.fixture
def browser(context, analyze, sign_ins, blockers, monkeypatch):
    monkeypatch.setattr(browser_tab, "VISIT_MS", 20)
    monkeypatch.setattr(FakeSetup, "waits", False)
    FakeView.made, FakeBrowser.made, FakeSetup.made = [], [], []
    controller = BrowserController(context, analyze, sign_ins, blockers, make_browser=FakeBrowser,  # type: ignore[arg-type]
                                   fetcher=Servers(), make_setup=FakeSetup)
    yield controller
    controller.shutdown()


def wait_for(qapp, condition, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def opened(browser: BrowserController, address: str = PAGE, title: str = "Harbour") -> FakeView:
    """Open a page, as far as its browser having shown it."""
    browser.open(address)
    view = FakeView.made[-1]
    if not view.opened:
        view.events.ready()
    view.show(address, title)
    return view


def names(browser: BrowserController) -> list[str]:
    """The tab strip, as it reads."""
    return [row["name"] for row in browser.tabs.rows()]


# ── Opening pages ────────────────────────────────────────────────────────────

def test_nothing_starts_until_an_address_is_opened(browser):
    assert FakeView.made == [] and not browser.opened
    browser.open("   ")
    assert FakeView.made == []
    browser.open("site.test/watch/7")
    view = FakeView.made[0]
    assert browser.opened and browser.loading and browser.address == PAGE and view.opened == []
    view.events.ready()
    view.show(PAGE)
    assert view.opened == [PAGE] and (browser.title, browser.loading) == ("Harbour", False)


def test_pages_are_drawn_on_white_whatever_the_theme(browser):
    """A page without a background of its own expects a browser's white one, under its black text."""
    browser.open("site.test/one")
    view = FakeView.made[-1]
    view.events.ready()
    drawn = view.asked.count("set_background")
    view.show("https://site.test/one")
    assert view.asked.count("set_background") == drawn + 1
    view.show("https://site.test/two")
    assert view.asked.count("set_background") == drawn + 1


def test_every_open_page_follows_the_apps_theme(browser):
    """Pages that are open change with it, and one opened later starts with it."""
    browser.open("site.test/one")
    view = FakeView.made[-1]
    browser.darkPages = True
    assert "set_dark" not in view.asked  # nothing to tell before it has started
    view.events.ready()
    assert view.dark
    browser.darkPages = False
    assert not view.dark


def test_an_address_that_isnt_a_web_page_is_refused(browser):
    notices = []
    browser.notice.connect(notices.append)
    browser.open("javascript:alert(1)")
    assert FakeView.made == [] and notices == ["That address can't be opened."]


def test_a_browser_that_cant_start_says_why_and_tries_again(browser):
    def refuse(*_args):
        raise WebViewError("The browser couldn't start.")
    browser._make_browser = refuse
    browser.open(PAGE)
    assert not browser.opened and browser.problem == "The browser couldn't start."
    browser._make_browser = FakeBrowser
    browser.tryAgain()
    assert browser.opened and browser.problem == "" and browser.address == PAGE


def test_a_crashed_browser_offers_the_page_again(browser):
    view = opened(browser)
    view.events.crashed(True)
    assert view.closed and not browser.opened and browser.problem == "The browser stopped working."
    FakeBrowser.made[0].exited()
    browser.tryAgain()
    assert len(FakeBrowser.made) == 2 and browser.address == PAGE and browser.problem == ""


def test_what_a_closed_browser_still_reports_is_dropped(browser):
    old = opened(browser)
    browser.setPrivate(True)
    old.show(f"{SITE}/late")
    assert browser.address == "" and not browser.opened


def test_links_to_new_windows_open_a_tab_and_pop_ups_wait_for_a_yes(browser, monkeypatch):
    monkeypatch.setattr(browser_ctrl, "_new_tab_click", lambda: False)
    view = opened(browser)
    view.events.new_window("https://www.site.test/next", True)
    assert names(browser) == ["Harbour", "site.test"] and browser.address == "https://www.site.test/next"
    browser.back()  # its first page, so back to the tab it came from
    assert names(browser) == ["Harbour"] and browser.address == PAGE and not view.closed
    view.events.new_window("https://advert.test/win", True)
    view.events.new_window("javascript:alert(1)", True)
    assert names(browser) == ["Harbour"] and browser.message == "Blocked a pop-up from advert.test"
    browser.act()
    assert browser.address == "https://advert.test/win"


def test_a_link_clicked_for_a_new_tab_waits_behind(browser, monkeypatch):
    monkeypatch.setattr(browser_ctrl, "_new_tab_click", lambda: True)
    opened(browser).events.new_window("https://other.test/film", True)
    assert names(browser) == ["Harbour", "other.test"] and browser.address == PAGE and len(FakeView.made) == 1
    browser.stepTab(1)
    assert browser.address == "https://other.test/film" and len(FakeView.made) == 2 and len(FakeBrowser.made) == 1


# ── Tabs ─────────────────────────────────────────────────────────────────────

def test_closing_the_last_tab_leaves_a_new_one_and_it_can_come_back(browser):
    opened(browser)
    browser.closeTab(browser.frontTab)
    assert browser.blank and FakeView.made[0].closed and browser.canReopen and names(browser) == ["New tab"]
    browser.reopenTab()
    assert browser.address == PAGE and names(browser) == ["Harbour", "New tab"] and not browser.canReopen


def test_a_new_tab_is_used_before_another_is_made(browser):
    browser.newTab()
    assert names(browser) == ["New tab"]
    browser.openLink(PAGE)
    assert names(browser) == ["site.test"]
    browser.openLink(f"{SITE}/two")
    assert len(names(browser)) == 2 and browser.address == f"{SITE}/two"


def test_only_a_few_pages_stay_open_and_one_that_plays_does(qapp, browser, monkeypatch):
    monkeypatch.setattr(browser_ctrl, "MAX_AWAKE", 3)
    for number in range(5):
        browser.newTab()
        opened(browser, f"{SITE}/{number}", f"Page {number}")
        if number == 0:
            FakeView.made[0].events.sounded(True)
    browser._tidy()
    assert [view.closed for view in FakeView.made] == [False, True, False, False, False]
    browser.showTab(browser.tabs.get(1)["key"])
    assert browser.title == "Page 1" and FakeView.made[-1].opened == []
    FakeView.made[-1].events.ready()
    assert FakeView.made[-1].opened == [f"{SITE}/1"]


def test_normals_tabs_come_back_after_a_restart_and_incognitos_dont(context, analyze, blockers, browser):
    opened(browser, f"{SITE}/one", "One")
    browser.newTab()
    opened(browser, f"{SITE}/two", "Two")
    browser.newTab()
    browser.showTab(browser.tabs.get(1)["key"])
    browser.setPrivate(True)
    opened(browser, f"{SITE}/secret", "Secret")
    browser.shutdown()
    assert "secret" not in json.dumps(context.store.open_tabs())
    FakeView.made = []
    again = BrowserController(context, analyze, sign_ins, blockers, make_browser=FakeBrowser,  # type: ignore[arg-type]
                              make_setup=FakeSetup)
    assert names(again) == ["One", "Two"] and again.address == f"{SITE}/two" and FakeView.made == []
    again.wake()
    assert again.opened and len(FakeView.made) == 1
    again.shutdown()


def test_each_tab_keeps_its_own_videos_and_message(qapp, browser):
    first = opened(browser)
    first.request(f"{SITE}/main/master.m3u8")
    first.request(f"{SITE}/other/master.m3u8")
    browser.findVideos()
    assert wait_for(qapp, lambda: browser.videos.rowCount() == 2)
    browser.newTab()
    second = opened(browser, f"{SITE}/two", "Two")
    second.events.crashed(False)
    assert browser.videos.rowCount() == 0 and browser.messageAction == "reload"
    browser.stepTab(-1)
    assert browser.message == "" and browser.hasOthers


# ── Normal and Incognito ─────────────────────────────────────────────────────

def test_incognitos_profile_goes_with_its_last_tab(qapp, browser, context):
    page = opened(browser)
    browser.setPrivate(True)
    assert browser.blank and not page.closed
    opened(browser, f"{SITE}/secret")
    browser.newTab()
    opened(browser, f"{SITE}/secret/2")
    normal, private = FakeBrowser.made
    assert private.private and private.profile != normal.profile and private.profile.is_dir()
    browser.setPrivate(False)
    assert browser.address == PAGE and not private.closed  # its tabs wait there
    browser.setPrivate(True)
    browser.closeTab(browser.frontTab)
    assert browser.private and not private.closed
    browser.closeTab(browser.frontTab)
    assert not browser.private and browser.address == PAGE and not browser.canReopen
    assert private.closed and private.profile.is_dir()  # its browser still holds the files
    private.exited()
    assert wait_for(qapp, lambda: not private.profile.exists())
    assert normal.profile == context.web_profiles.normal and normal.profile.is_dir()


def test_an_incognito_that_opened_nothing_leaves_nothing(browser):
    opened(browser)
    browser.setPrivate(True)
    browser.setPrivate(False)
    assert browser.address == PAGE and browser.opened and len(FakeBrowser.made) == 1
    browser.setPrivate(True)
    assert names(browser) == ["New tab"]


def test_incognito_leaves_no_history_and_suggests_none(qapp, browser, context):
    opened(browser, f"{SITE}/open", "Open page")
    assert wait_for(qapp, lambda: context.store.visits("", 9) == [{"address": f"{SITE}/open", "title": "Open page"}])
    assert browser.suggest("open") == [{"address": f"{SITE}/open", "title": "Open page"}]
    browser.setPrivate(True)
    opened(browser, f"{SITE}/secret", "Secret page")
    wait_for(qapp, lambda: False, 0.1)
    assert len(context.store.visits("", 9)) == 1 and browser.suggest("open") == []


def test_a_crash_leaves_no_incognito_profile_for_the_next_start(qapp, context, analyze, blockers):
    left = context.web_profiles.new_private()
    (left / "Cookies").write_text("site.test", encoding="utf-8")
    controller = BrowserController(context, analyze, sign_ins, blockers, make_browser=FakeBrowser,  # type: ignore[arg-type]
                              make_setup=FakeSetup)
    assert wait_for(qapp, lambda: not left.exists())
    controller.shutdown()


def test_quitting_deletes_an_open_incognito_profile(browser):
    browser.setPrivate(True)
    view = opened(browser)
    browser.shutdown()
    assert view.closed and not FakeBrowser.made[-1].profile.exists()


def test_clearing_forgets_the_history_and_the_profiles_data(qapp, browser, context):
    view = opened(browser)
    assert wait_for(qapp, lambda: context.store.visits("", 9))
    browser.clearData()
    assert context.store.visits("", 9) == [] and view.asked[-2:] == ["clear_data", "reload"]
    view.events.title("Harbour, playing")  # the page that is still open doesn't put itself back
    wait_for(qapp, lambda: False, 0.1)
    assert context.store.visits("", 9) == []


def test_clearing_without_an_open_page_deletes_the_profile(qapp, browser, context):
    context.web_profiles.normal.mkdir(parents=True)
    notices = []
    browser.notice.connect(notices.append)
    browser.clearData()
    assert wait_for(qapp, lambda: notices == ["Browsing data cleared."]) and not context.web_profiles.normal.exists()


@pytest.mark.parametrize(("typed", "taken"), [
    ("", ""), ("proxy.test:8080", "http://proxy.test:8080"), ("http://name:secret@proxy.test:8080/", "http://proxy.test:8080"),
    ("socks5h://127.0.0.1:9050", "socks5://127.0.0.1:9050"), ("SOCKS5://[::1]:9050", "socks5://[::1]:9050"),
])
def test_preferences_proxy_as_the_browser_takes_it(isolated_data, typed, taken):
    settings = load_settings()
    settings["network"]["proxy"] = typed
    save_settings(settings)
    assert browser_ctrl._browser_network() == (taken, "")


@pytest.mark.parametrize("typed", ["ftp://proxy.test", "http://proxy.test --no-sandbox", "http://a b"])
def test_a_proxy_that_would_change_the_browsers_switches_is_refused(isolated_data, typed):
    settings = load_settings()
    settings["network"]["proxy"] = typed
    save_settings(settings)
    with pytest.raises(WebViewError):
        browser_ctrl._browser_network()


def test_a_new_proxy_waits_for_the_browser_that_has_the_profile(browser):
    first = opened(browser)
    settings = load_settings()
    settings["network"]["proxy"] = "proxy.test:8080"
    save_settings(settings)
    browser.preferencesChanged()
    assert first.closed and len(FakeBrowser.made) == 1
    FakeBrowser.made[0].exited()
    assert FakeBrowser.made[-1].proxy == "http://proxy.test:8080" and browser.address == PAGE and browser.opened


def test_the_browser_uses_the_chosen_dns_server_and_search_engine(browser):
    first = opened(browser)
    settings = load_settings()
    settings["network"]["dns"] = "quad9"
    settings["browser"]["search"] = "brave"
    save_settings(settings)
    browser.preferencesChanged()
    assert first.closed
    FakeBrowser.made[0].exited()
    assert "dns10.quad9.net" in FakeBrowser.made[-1].dns and browser.opened
    browser.open("harbour at dawn")
    assert browser.address == "https://search.brave.com/search?q=harbour+at+dawn"


def signed_in_at(domain: str, name: str, value: str = "me") -> Cookie:
    return Cookie(name, value, domain, "/", True, time.time() + 86_400)


def settle(browser: BrowserController, qapp) -> None:
    """Let the page in front settle, as its address and title do."""
    assert wait_for(qapp, lambda: not browser._front._visit.isActive())


def test_signing_in_happens_in_a_tab_that_closes_once_it_is_done(browser, sign_ins, qapp):
    opened(browser)
    finished, signed = [], []
    browser.signInFinished.connect(lambda: finished.append(True))
    sign_ins.signedIn.connect(signed.append)
    browser.signIn("vimeo")
    tab = FakeView.made[-1]
    tab.events.ready()
    tab.show("https://vimeo.com/log_in", "Log in")
    settle(browser, qapp)
    assert not finished and browser.address == "https://vimeo.com/log_in"
    tab.show("https://accounts.google.com/", "Google")  # a site that signs in to the other one
    settle(browser, qapp)
    tab.jar.append(signed_in_at(".vimeo.com", "vimeo"))
    tab.show("https://vimeo.com/home", "Home")
    assert wait_for(qapp, lambda: finished) and signed == ["vimeo"]
    assert tab.closed and browser.address == PAGE and not browser.canReopen
    account = browser._context.store.account_for_site("vimeo")
    kept = browser._context.vault.load(account["id"])
    assert account["method"] == "app" and [cookie.name for cookie in kept] == ["vimeo"], "no other site's cookies"


def test_a_sign_in_made_in_an_ordinary_tab_is_shared_only_after_a_yes(browser, sign_ins, qapp):
    view = opened(browser, "https://vimeo.com/7", "Film")
    view.jar.append(signed_in_at(".vimeo.com", "vimeo"))
    view.show("https://vimeo.com/8", "Film")
    assert wait_for(qapp, lambda: browser.messageAction == "use_sign_in") and "Vimeo" in browser.message
    assert browser._context.store.account_for_site("vimeo") is None
    browser.dismiss()
    view.show("https://vimeo.com/9", "Film")
    settle(browser, qapp)
    assert browser.message == "" and sign_ins.kept_apart(sign_ins.site("vimeo"))
    sign_ins.keep_apart(sign_ins.site("vimeo"), False)
    view.show("https://vimeo.com/10", "Film")
    assert wait_for(qapp, lambda: browser.messageAction == "use_sign_in")
    browser.act()
    assert browser._context.store.account_for_site("vimeo")["method"] == "app" and browser.address.endswith("/10")
    view.jar[-1] = signed_in_at(".vimeo.com", "vimeo", "renewed")
    view.show("https://vimeo.com/11", "Film")
    settle(browser, qapp)
    account = browser._context.store.account_for_site("vimeo")
    assert browser.message == "" and browser._context.vault.load(account["id"])[0].value == "renewed"


def test_a_site_whose_cookies_do_not_tell_waits_for_done(browser, qapp):
    browser.signIn("soundcloud")
    view = FakeView.made[-1]
    view.events.ready()
    view.jar = []
    view.show("https://soundcloud.com/signin", "Sign in")
    assert wait_for(qapp, lambda: browser.messageAction == "signed_in")
    notices = []
    browser.notice.connect(notices.append)
    browser.act()
    assert "yet" in notices[-1] and browser._context.store.account_for_site("soundcloud") is None
    view.jar = [signed_in_at("soundcloud.com", "oauth")]
    view.show("https://soundcloud.com/discover", "Discover")
    assert wait_for(qapp, lambda: browser.messageAction == "signed_in")
    browser.act()
    assert browser._context.store.account_for_site("soundcloud") and view.closed


def test_incognito_and_youtube_never_share_a_sign_in(browser, monkeypatch, qapp):
    monkeypatch.setattr(browser_ctrl, "runtime_version", lambda: "150.0")
    assert browser.canSignIn("vimeo") and not browser.canSignIn("youtube")
    view = opened(browser, "https://www.youtube.com/watch?v=abcdefghijk", "Video")
    view.jar = [signed_in_at(".youtube.com", "SAPISID")]
    view.show("https://www.youtube.com/watch?v=abcdefghijl", "Video")
    settle(browser, qapp)
    assert browser.message == ""
    browser.setPrivate(True)
    private = opened(browser, "https://vimeo.com/7", "Film")
    private.jar = [signed_in_at(".vimeo.com", "vimeo")]
    private.show("https://vimeo.com/8", "Film")
    settle(browser, qapp)
    assert browser.message == "" and browser._context.store.accounts() == []


def test_signing_out_signs_the_browser_out_too(browser, sign_ins, qapp):
    sign_ins.signedOut.connect(browser.forgetSite)
    view = opened(browser)
    view.jar.append(signed_in_at("player.vimeo.com", "vimeo"))
    sign_ins.signOut("vimeo")
    assert [cookie.name for cookie in view.jar] == ["session"]
    browser.closeTab(browser.frontTab)
    assert wait_for(qapp, lambda: FakeBrowser.made[0].closed)
    FakeBrowser.made[0].exited()
    sign_ins.signOut("vimeo")  # no page is open: one starts out of sight for it
    hidden = FakeView.made[-1]
    assert hidden is not view and "set_visible" in hidden.asked
    hidden.jar = [signed_in_at(".vimeo.com", "vimeo")]
    hidden.events.ready()
    assert hidden.jar == [] and wait_for(qapp, lambda: hidden.closed and FakeBrowser.made[-1].closed)


def choose_dns(browser: BrowserController, code: str) -> None:
    settings = load_settings()
    settings["network"]["dns"] = code
    save_settings(settings)
    browser.preferencesChanged()


def test_a_dns_server_that_does_not_answer_can_be_switched_where_the_page_would_be(browser, qapp, monkeypatch):
    def silent(_server):
        raise DnsError("no answer")

    monkeypatch.setattr(browser_ctrl, "measure_server", silent)
    choose_dns(browser, "quad9")
    browser.open(PAGE)
    FakeView.made[-1].events.ready()
    FakeView.made[-1].events.unresolved()
    assert wait_for(qapp, lambda: browser.dnsFailed) and "DNS server" in browser.problem and not browser.opened
    views = len(FakeView.made)
    browser.preferencesChanged()  # another preference was saved
    assert browser.dnsFailed and len(FakeView.made) == views
    choose_dns(browser, "google")
    for old in [made for made in FakeBrowser.made if made.closed]:
        old.exited()
    assert not browser.dnsFailed and browser.opened and browser.address == PAGE
    assert "dns.google" in FakeBrowser.made[-1].dns


def test_a_name_no_site_has_is_left_to_the_browser_to_tell(browser, qapp, monkeypatch):
    asked = []
    monkeypatch.setattr(browser_ctrl, "measure_server", lambda server: asked.append(server) or 5)
    opened(browser).events.unresolved()
    assert not asked, "Windows' own DNS isn't the app's to blame"
    choose_dns(browser, "quad9")
    FakeBrowser.made[0].exited()
    FakeView.made[-1].events.unresolved()
    assert wait_for(qapp, lambda: asked)
    assert not wait_for(qapp, lambda: browser.problem, 0.2) and browser.opened


def test_the_dns_server_goes_in_the_profiles_settings_and_out_again(tmp_path):
    state = tmp_path / "EBWebView" / "Local State"
    webview2._choose_dns(tmp_path, "")
    assert not state.exists()
    webview2._choose_dns(tmp_path, "server")
    assert json.loads(state.read_text()) == {"dns_over_https": {"mode": "secure", "templates": "server"}}
    state.write_text(json.dumps(json.loads(state.read_text()) | {"other": 1}))
    webview2._choose_dns(tmp_path, "")
    assert json.loads(state.read_text()) == {"other": 1}


# ── A page's videos ──────────────────────────────────────────────────────────

def test_the_pages_video_is_shown_in_download_options(qapp, browser, analyze):
    view, asked = opened(browser), []
    browser.optionsRequested.connect(lambda: asked.append(True))
    view.request(f"{SITE}/main/master.m3u8")
    browser.findVideos()
    assert browser.finding and wait_for(qapp, lambda: bool(asked))
    assert not browser.finding and analyze.hasResult and analyze.title == "Harbour" and "1080p" in analyze.details
    assert analyze.link == PAGE and not analyze.private


def test_several_videos_are_listed_to_choose_from(qapp, browser, analyze):
    view = opened(browser)
    view.request(f"{SITE}/main/master.m3u8")
    view.request(f"{SITE}/other/master.m3u8")
    browser.findVideos()
    assert wait_for(qapp, lambda: browser.videos.rowCount() == 2)
    assert browser.hasOthers and not analyze.hasResult
    assert browser.videos.get(0)["quality"].startswith("1080p  ·  0:54")  # the longest first
    browser.choose(1)
    assert analyze.hasResult and "0:24" in analyze.details and browser.videos.rowCount() == 0


def test_download_takes_the_video_that_plays_among_several(qapp, browser, analyze):
    view = opened(browser)
    view.players = [{"source": "blob:1", "duration": 54, "shown": 900}, {"source": "blob:2", "duration": 24, "playing": True}]
    view.request(f"{SITE}/main/master.m3u8")
    view.request(f"{SITE}/other/master.m3u8")
    browser.findVideos()
    assert wait_for(qapp, lambda: analyze.hasResult) and "0:24" in analyze.details


def test_a_videos_own_button_takes_that_video(qapp, browser, analyze):
    view = opened(browser)
    view.players = [{"source": "blob:2", "duration": 24, "playing": True, "running": True}]
    view.request(f"{SITE}/main/master.m3u8")
    view.request(f"{SITE}/other/master.m3u8")
    view.press(source="blob:1", duration=54)
    assert wait_for(qapp, lambda: analyze.hasResult) and "0:54" in analyze.details


@pytest.mark.parametrize(("page", "pressed", "link"), [
    # A preview leads to its own page, on any site.
    (PAGE, {"link": f"{SITE}/watch/8", "preview": True}, f"{SITE}/watch/8"),
    ("https://www.youtube.com/watch?v=jNQXAC9IVRw", {"link": "https://www.youtube.com/watch?v=aqz-KE-bpKQ", "preview": True},
     "https://www.youtube.com/watch?v=aqz-KE-bpKQ"),
    # A player no request tells of: its post's link in a feed, else the page's, as one beside it is another video's.
    ("https://x.com/home", {"duration": 9, "link": "https://x.com/nasa/status/1"}, "https://x.com/nasa/status/1"),
    ("https://x.com/nasa/status/1", {"duration": 9, "link": "https://x.com/nasa/status/2"}, "https://x.com/nasa/status/1"),
    (PAGE, {"duration": 9, "link": f"{SITE}/watch/8"}, PAGE),
    (PAGE, {"link": "file:///C:/secret", "preview": True}, PAGE),
])
def test_a_button_without_its_video_reads_the_right_link(qapp, browser, analyze, monkeypatch, page, pressed, link):
    read = []
    monkeypatch.setattr(analyze, "analyze", read.append)
    opened(browser, page).press(**pressed)
    assert wait_for(qapp, lambda: read == [link])


def test_nonsense_from_a_page_and_a_press_behind_are_ignored(browser, analyze, monkeypatch):
    read = []
    monkeypatch.setattr(analyze, "analyze", read.append)
    view = opened(browser)
    for text in ("", "5", "[]", '{"playing": true}', '{"press": 5}'):
        view.events.said(text)
    browser.newTab()
    view.press(link=f"{SITE}/watch/8", preview=True)
    assert not read and not browser.finding


def test_a_page_without_a_video_is_read_by_its_link(qapp, browser, analyze, monkeypatch):
    opened(browser)
    read = []
    monkeypatch.setattr(analyze, "analyze", read.append)
    browser.findVideos()
    assert wait_for(qapp, lambda: read == [PAGE]) and browser.message == ""


def test_a_youtube_page_is_read_by_its_link(browser, analyze, monkeypatch):
    read = []
    monkeypatch.setattr(analyze, "analyze", read.append)
    opened(browser, "https://www.youtube.com/watch?v=jNQXAC9IVRw")
    browser.findVideos()
    assert read == ["https://www.youtube.com/watch?v=jNQXAC9IVRw"]


def test_another_page_forgets_the_last_ones_videos(qapp, browser, analyze, monkeypatch):
    read = []
    monkeypatch.setattr(analyze, "analyze", read.append)
    view = opened(browser)
    view.request(f"{SITE}/main/master.m3u8")
    view.show(f"{SITE}/next", "Next")
    browser.findVideos()
    assert wait_for(qapp, lambda: read == [f"{SITE}/next"])


def test_a_file_the_page_would_save_goes_to_download_options(qapp, browser, analyze):
    view = opened(browser)
    view.events.file_offered(f"{SITE}/paper.pdf", "application/pdf")
    assert browser.message == "Only videos and music can be downloaded here."
    view.events.file_offered(f"{SITE}/film.mp4", "video/mp4")
    assert wait_for(qapp, lambda: analyze.hasResult)


def test_an_incognito_video_names_nothing_the_app_keeps(qapp, browser, analyze, context, queue):
    browser.setPrivate(True)
    view = opened(browser, title="Secret film")
    view.request(f"{SITE}/main/master.m3u8")
    browser.findVideos()
    assert wait_for(qapp, lambda: analyze.hasResult)
    assert analyze.private and analyze.link == "" and analyze.title == "Secret film"
    analyze.addToQueue({"kind": "video"})
    job = context.store.jobs()[0]
    assert job["title"] == "Private download" and "site.test" not in json.dumps(job) and "Secret" not in json.dumps(job)
    browser.setPrivate(False)
    assert not analyze.hasResult and context.store.jobs()[0]["state"] == "queued"  # the download goes on


def test_an_apps_player_pauses_the_page(browser):
    browser.pausePlayers()
    view = opened(browser)
    browser.pausePlayers()
    assert "pause()" in view.asked[-1]


# ── Blocking ─────────────────────────────────────────────────────────────────

def block(blockers: BlockersController, on: bool = True) -> None:
    settings = load_settings()
    settings["browser"]["block_ads"] = on
    save_settings(settings)
    blockers.preferencesChanged()


def test_the_first_page_waits_for_the_blockers_but_not_for_long(qapp, browser, blockers, monkeypatch):
    monkeypatch.setattr(FakeSetup, "waits", True)
    monkeypatch.setattr(browser_ctrl, "_BLOCKING_WAIT_MS", 80)
    block(blockers)
    browser.open(PAGE)
    view = FakeView.made[-1]
    view.events.ready()
    assert view.opened == [] and browser.blocking == "waiting"
    assert wait_for(qapp, lambda: view.opened == [PAGE]) and browser.blocking == "waiting"
    FakeSetup.made[0].finished(Outcome(True))
    assert browser.blocking == "on" and view.opened == [PAGE]


def test_the_page_opens_as_soon_as_the_blockers_are_there(browser, blockers, monkeypatch):
    monkeypatch.setattr(FakeSetup, "waits", True)
    block(blockers)
    browser.open(PAGE)
    view = FakeView.made[-1]
    view.events.ready()
    assert view.opened == []
    FakeSetup.made[0].finished(Outcome(True))
    assert view.opened == [PAGE]


def test_allowing_a_site_reloads_it_and_is_remembered(browser, blockers):
    block(blockers)
    view = opened(browser)
    assert (browser.blocking, browser.site) == ("on", "site.test")
    browser.allowSite(True)
    assert browser.blocking == "allowed" and FakeSetup.made[0].asked[-1].allowed == ("site.test",)
    assert view.asked.count("reload") == 1 and load_settings()["browser"]["allowed_sites"] == ["site.test"]
    browser.allowSite(False)
    assert browser.blocking == "on" and view.asked.count("reload") == 2
    assert load_settings()["browser"]["allowed_sites"] == []


def test_a_site_allowed_in_incognito_is_forgotten_with_it(qapp, browser, blockers):
    block(blockers)
    browser.setPrivate(True)
    opened(browser)
    assert not FakeBrowser.made[-1].private  # extensions do nothing in InPrivate mode
    browser.allowSite(True)
    assert browser.blocking == "allowed" and load_settings()["browser"]["allowed_sites"] == []
    browser.closeTab(browser.frontTab)
    browser.setPrivate(True)
    opened(browser)
    assert browser.blocking == "on" and FakeSetup.made[-1].asked[-1].allowed == ()


def test_switched_off_nothing_waits_and_incognito_is_the_browsers_own(browser, blockers):
    browser.setPrivate(True)
    opened(browser)
    assert FakeBrowser.made[-1].private and FakeSetup.made == [] and browser.blocking == "off"
    block(blockers)
    assert browser.blocking == "later"


def test_blockers_that_fail_are_shown_and_can_be_tried_again(browser, blockers, monkeypatch):
    monkeypatch.setattr(FakeSetup, "waits", True)
    block(blockers)
    opened(browser)
    setup = FakeSetup.made[0]
    blockers._busy = False
    setup.finished(Outcome(False))
    assert browser.blocking == "failed"
    browser.tryBlocking()
    assert browser.blocking == "waiting" and len(setup.asked) > 1


def test_clearing_the_data_sets_the_blockers_up_anew(browser, blockers):
    block(blockers)
    opened(browser)
    asked = len(FakeSetup.made[0].asked)
    browser.clearData()
    assert FakeSetup.made[0].forgot and len(FakeSetup.made[0].asked) == asked + 1


def test_incognito_starts_from_the_profile_prepared_for_it(browser, blockers, context):
    block(blockers)
    spare = context.web_profiles.spare
    spare.mkdir()
    (spare / "blockers.json").write_text("{}", encoding="utf-8")
    browser.setPrivate(True)
    opened(browser)
    assert (FakeBrowser.made[-1].profile / "blockers.json").exists() and not spare.exists()
