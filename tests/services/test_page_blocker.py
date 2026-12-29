"""Ad blocking on Linux: which pages and frames it covers, their scripts, and the engine both modes share."""

import json
import time
from pathlib import Path

import pytest

from gfgmd.core.block_engine import BLOCKED, EngineError, PageRules
from gfgmd.core.blockers import Blocker
from gfgmd.services import page_blocker
from gfgmd.services.page_blocker import NOTHING, BlockerSetup, Blocking, has_blockers, hiding_script, origin_of
from gfgmd.services.web_page import Outcome, Wanted

SITE = "https://www.site.test"


class Engine:
    """Lists that block one server and know two sites."""

    rules = {f"{SITE}/": PageRules((".ad", '[id="top"]'), "scripts()", True, (".spared",)), "https://plain.test/": PageRules()}

    def check(self, url: str, _page: str, _kind: str, _method: str) -> str:
        return BLOCKED if "ads.test" in url else ""

    def page(self, url: str) -> PageRules:
        return self.rules.get(url, PageRules(general=True))

    def hide(self, classes: list[str], ids: list[str], spared: tuple[str, ...]) -> list[str]:
        return [name for name in (*(f".{one}" for one in classes), *(f"#{one}" for one in ids)) if name not in spared]


def blocking(*allowed: str) -> Blocking:
    return Blocking(Engine(), allowed)  # type: ignore[arg-type]


@pytest.mark.parametrize("address, origin", [
    ("https://site.test/a?b#c", "https://site.test"), ("http://site.test:8080/", "http://site.test:8080"),
    ("about:blank", ""), ("chrome-error://chromewebdata/", ""), ("https://site.test:x/", ""), ("", "")])
def test_an_address_belongs_to_its_origin(address, origin):
    assert origin_of(address) == origin


def test_a_request_is_judged_by_the_page_it_is_for():
    blocks = blocking("allowed.test")
    asked = "https://ads.test/ad.js"
    assert blocks.answer(asked, f"{SITE}/page", "script", "GET") == BLOCKED
    assert blocks.answer("https://cdn.test/app.js", f"{SITE}/page", "script", "GET") == ""
    for page in ("https://allowed.test/", "https://www.allowed.test/x", "about:blank", ""):
        assert blocks.answer(asked, page, "script", "GET") == ""
    assert blocks.answer(asked, "https://notallowed.test/", "script", "GET") == BLOCKED


def test_a_sites_script_runs_there_alone_and_spares_allowed_pages():
    script = blocking("allowed.test").script(f"{SITE}/page")
    assert script.startswith(f'if (location.origin === "{SITE}" && ') and "scripts()" in script
    assert json.dumps('.ad{display:none!important}\n[id="top"]{display:none!important}') in script
    assert "allowed.test" in script and "IS_PAGE" not in script and "SCRIPTS" not in script and "STYLE" not in script
    assert blocking().script("https://plain.test/") == "" and blocking().script("about:blank") == ""


def test_only_what_ads_use_is_hidden():
    told = json.dumps({"classes": ["ad", "spared"], "ids": ["box"]})
    assert blocking().hidden(told, SITE, f"{SITE}/page") == ".ad\n#box"
    assert blocking("site.test").hidden(told, SITE, f"{SITE}/page") == NOTHING
    assert blocking().hidden(told, "https://plain.test", f"{SITE}/page") == NOTHING  # its rules leave it alone
    assert blocking().hidden(told, "null", f"{SITE}/page") == NOTHING


def test_the_hiding_script_speaks_through_the_app():
    script = hiding_script("tell")
    assert "const speak = tell" in script and "blockAnswer" in script and "IS_PAGE" not in script


class Browser:
    def __init__(self) -> None:
        self.blocks: list[Blocking | None] = []

    def block_with(self, blocks: Blocking | None) -> None:
        self.blocks.append(blocks)


@pytest.fixture
def lists(tmp_path: Path, monkeypatch) -> tuple[Blocker, ...]:
    class Shared(Engine):
        opened = 0

        def __init__(self, _library: Path, folder: Path) -> None:
            if folder.name == "broken":
                raise EngineError("broken")
            Shared.opened += 1

    monkeypatch.setattr(page_blocker, "_open", type(page_blocker._open)())
    monkeypatch.setattr(page_blocker, "_worked", set())
    monkeypatch.setattr(page_blocker.filter_lists, "open_engine", Shared)
    monkeypatch.setattr(page_blocker, "opened", Shared, raising=False)
    return (Blocker("lists", "Lists", tmp_path / "one", "1", ""),)


def settle(qapp, told: list[Outcome], many: int = 1) -> None:
    end = time.monotonic() + 60
    while len(told) < many and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)
    assert len(told) == many


def test_both_modes_share_one_engine(qapp, tmp_path, lists):
    told: list[Outcome] = []
    browsers = Browser(), Browser()
    setups = [BlockerSetup(browser, None, tmp_path, told.append) for browser in browsers]  # type: ignore[arg-type]
    assert not has_blockers(tmp_path)
    for many, setup in enumerate(setups, 1):
        setup.apply(Wanted(lists, True, ()))
        settle(qapp, told, many)
    assert told == [Outcome(True)] * 2 and has_blockers(tmp_path)
    assert page_blocker.opened.opened == 1 and all(browser.blocks[-1] for browser in browsers)  # type: ignore[attr-defined]
    setups[0].apply(Wanted(lists, False, ()))
    settle(qapp, told, 3)
    assert told[-1] == Outcome(True) and browsers[0].blocks[-1] is None


def test_missing_lists_arent_refused_and_broken_ones_are(qapp, tmp_path, lists):
    told: list[Outcome] = []
    setup = BlockerSetup(Browser(), None, tmp_path, told.append)  # type: ignore[arg-type]
    setup.apply(Wanted((), True, ()))
    settle(qapp, told)
    setup.apply(Wanted((Blocker("lists", "Lists", tmp_path / "broken", "2", ""),), True, ()))
    settle(qapp, told, 2)
    assert told == [Outcome(False), Outcome(False, ("lists",))]


def test_the_last_wish_counts_and_a_stopped_setup_tells_nothing(qapp, tmp_path, lists):
    told: list[Outcome] = []
    browser = Browser()
    setup = BlockerSetup(browser, None, tmp_path, told.append)  # type: ignore[arg-type]
    setup.apply(Wanted(lists, True, ()))
    setup.apply(Wanted(lists, False, ()))
    settle(qapp, told)
    assert browser.blocks == [None]
    setup.apply(Wanted(lists, True, ()))
    setup.stop()
    for _ in range(50):
        qapp.processEvents()
        time.sleep(0.002)
    assert told == [Outcome(True)] and browser.blocks == [None]
