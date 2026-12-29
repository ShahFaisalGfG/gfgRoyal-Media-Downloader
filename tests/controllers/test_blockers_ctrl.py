"""Ad and tracker blocking: the switch, the allowed sites, and updates that don't depend on other settings."""

import threading
import time
from pathlib import Path

import pytest

from gfgmd.controllers.blockers_ctrl import CHECK_MS, RETRY_MS, BlockersController
from gfgmd.core.blockers import Blocker, BlockerSource, Update
from gfgmd.services.context import AppContext
from gfgmd.utils.settings import get_default_settings, load_settings, save_settings

LABELS = (("ublock", "uBlock Origin Lite"), ("ghostery", "Ghostery"))


class Updates:
    """What a check finds, and how many there were."""

    def __init__(self) -> None:
        self.checks = 0
        self.result = Update()

    def __call__(self, _root: Path, _cancel: threading.Event) -> Update:
        self.checks += 1
        return self.result


@pytest.fixture
def context(tmp_path):
    save_settings(get_default_settings())
    context = AppContext(tmp_path / "local")
    yield context
    context.close()


@pytest.fixture
def updates() -> Updates:
    return Updates()


@pytest.fixture
def installed() -> list[Blocker]:
    return []


def fill(installed: list[Blocker], tmp_path: Path) -> None:
    installed[:] = [Blocker(name, label, tmp_path / name, "1.0", "") for name, label in LABELS]


@pytest.fixture
def blockers(qapp, context, updates, installed):
    metered = []
    controller = BlockersController(context, lambda: bool(metered), source=BlockerSource(2, lambda _root: list(installed), updates))
    controller.metered = metered  # type: ignore[attr-defined]
    yield controller
    controller.shutdown()


def settle(qapp, blockers) -> None:
    end = time.monotonic() + 60
    while blockers.busy and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)
    assert not blockers.busy


def test_the_blockers_are_fetched_when_the_browser_first_needs_them(qapp, blockers, updates, installed, tmp_path):
    assert blockers.on and not blockers.ready and updates.checks == 0
    told = []
    blockers.wantedChanged.connect(lambda: told.append(blockers.ready))
    fill(installed, tmp_path)
    updates.result = Update(changed=("uBlock Origin Lite 1.0",))
    blockers.needed()
    settle(qapp, blockers)
    assert told == [True] and "uBlock Origin Lite 1.0" in blockers.versions
    blockers.needed()
    assert updates.checks == 1


def test_checks_go_on_with_automatic_updates_off(qapp, blockers, updates):
    settings = load_settings()
    settings["tools"]["auto_update"] = False
    save_settings(settings)
    blockers._check()
    settle(qapp, blockers)
    assert updates.checks == 1 and blockers._timer.interval() == CHECK_MS
    updates.result = Update(failures=("offline",))
    blockers._check()
    settle(qapp, blockers)
    assert blockers._timer.interval() == RETRY_MS


def test_a_metered_connection_holds_updates_but_not_the_first_download(qapp, blockers, updates, installed, tmp_path):
    blockers.metered.append(True)
    blockers._check()
    settle(qapp, blockers)
    assert updates.checks == 1
    fill(installed, tmp_path)
    blockers._updated(Update())
    blockers._check()
    assert updates.checks == 1 and blockers._timer.interval() == RETRY_MS


def test_a_check_someone_asked_for_tells_its_outcome(qapp, blockers, updates):
    told = []
    blockers.notice.connect(told.append)
    blockers._check()
    settle(qapp, blockers)
    assert told == []
    blockers.checkNow()
    settle(qapp, blockers)
    assert told == ["The ad blockers are up to date."]


def test_allowed_sites_cover_their_parts_and_incognito_keeps_its_own(blockers):
    blockers.allow("site.test", True, private=False)
    assert blockers.allows("m.site.test", False) and not blockers.allows("othersite.test", False)
    blockers.allow("other.test", True, private=True)
    assert blockers.allows("other.test", True) and not blockers.allows("other.test", False)
    assert load_settings()["browser"]["allowed_sites"] == ["site.test"] == blockers.allowedSites
    blockers.forget_private()
    assert not blockers.allows("other.test", True)
    blockers.blockAgain("site.test")
    assert blockers.allowedSites == [] == load_settings()["browser"]["allowed_sites"]


def test_blocking_a_part_of_an_allowed_site_blocks_the_site(blockers):
    blockers.allow("site.test", True, private=False)
    blockers.allow("m.site.test", False, private=False)
    assert not blockers.allows("m.site.test", False) and blockers.allowedSites == []


def test_a_first_download_that_waited_for_the_apps_tools_goes_on_with_them(qapp, blockers, updates, installed, tmp_path):
    updates.result = Update(failures=("Deno isn't installed yet",), waits=True)
    blockers.toolsReady()
    assert updates.checks == 0  # the Browser wasn't used yet
    blockers.needed()
    settle(qapp, blockers)
    assert blockers.coming and not blockers.busy
    fill(installed, tmp_path)
    updates.result = Update(("lists",))
    blockers._installed = []
    blockers.toolsReady()
    settle(qapp, blockers)
    assert updates.checks == 2 and blockers.ready and not blockers.coming
    blockers.toolsReady()
    assert updates.checks == 2
