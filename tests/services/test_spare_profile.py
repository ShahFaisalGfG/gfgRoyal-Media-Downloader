"""The profile kept ready for the next Incognito: prepared once, copied for each, made again for new versions."""

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from gfgmd.core.blockers import Blocker
from gfgmd.services import blocker_setup
from gfgmd.services.blocker_setup import RECORD, blocks_as
from gfgmd.services.web_page import Outcome, Wanted
from gfgmd.services.browser_profiles import BrowserProfiles
from gfgmd.services.spare_profile import SpareProfile
from gfgmd.services.tasks import TaskRunner


class FakeBrowser:
    made: list["FakeBrowser"] = []
    process = 0

    def wait_closed(self, _seconds: float) -> None:
        pass

    def __init__(self, profile: Path, private: bool, exited: Callable[[], None], _proxy: str, _dns: str) -> None:
        assert not private
        self.profile, self.exited, self.closed = profile, exited, False
        FakeBrowser.made.append(self)

    def close(self) -> None:
        self.closed = True


class FakeSetup:
    made: list["FakeSetup"] = []

    def __init__(self, _browser: FakeBrowser, _window: int, profile: Path, finished: Callable[[Outcome], None],
                 _parent: object) -> None:
        self.profile, self.finished = profile, finished
        FakeSetup.made.append(self)

    def apply(self, wanted: Wanted) -> None:
        record = {one.name: {"folder": str(one.folder), "id": one.name, "on": True,
                             "set": blocker_setup._settings(one.name, wanted.allowed)} for one in wanted.blockers}
        (self.profile / RECORD).write_text(json.dumps(record), encoding="utf-8")
        (self.profile / "GrShaderCache").mkdir(exist_ok=True)

    def stop(self) -> None:
        pass

    def deleteLater(self) -> None:
        pass


def wanted(tmp_path: Path, version: str, on: bool = True) -> Wanted:
    return Wanted(tuple(Blocker(name, name, tmp_path / f"{name}-{version}", version, "") for name in ("ublock", "ghostery")),
                  on, ())


@pytest.fixture
def profiles(tmp_path: Path) -> BrowserProfiles:
    return BrowserProfiles(tmp_path / "local")


@pytest.fixture
def spare(qapp, profiles):
    FakeBrowser.made, FakeSetup.made = [], []
    runner = TaskRunner(1)
    made: Any = SpareProfile(profiles, runner, FakeBrowser, FakeSetup)  # type: ignore[arg-type]
    yield made
    runner.shutdown()


def settle(qapp, condition: Callable[[], bool]) -> bool:
    end = time.monotonic() + 60
    while time.monotonic() < end and not condition():
        qapp.processEvents()
        time.sleep(0.005)
    return condition()


def prepare(qapp, spare: Any, profiles: BrowserProfiles, want: Wanted) -> None:
    spare.keep(want, 1, "", "")
    FakeSetup.made[-1].finished(Outcome(True))
    assert FakeBrowser.made[-1].closed and not profiles.spare.exists()  # not before its browser has ended
    FakeBrowser.made[-1].exited()
    assert settle(qapp, lambda: profiles.spare.is_dir() and not spare._copying)


def test_a_profile_is_prepared_once_and_copied_for_each_incognito(qapp, spare, profiles, tmp_path):
    want = wanted(tmp_path, "1")
    prepare(qapp, spare, profiles, want)
    assert not (profiles.spare / "GrShaderCache").exists() and not profiles.preparing.exists()
    session = profiles.new_private(blocks=True)
    assert (session / RECORD).exists() and not profiles.spare.exists()
    spare.keep(want, 1, "", "")
    assert settle(qapp, profiles.spare.is_dir) and len(FakeBrowser.made) == 1


def test_another_version_is_prepared_anew(qapp, spare, profiles, tmp_path):
    prepare(qapp, spare, profiles, wanted(tmp_path, "1"))
    newer = wanted(tmp_path, "2")
    spare.keep(newer, 1, "", "")
    FakeSetup.made[-1].finished(Outcome(True))
    FakeBrowser.made[-1].exited()
    assert settle(qapp, lambda: blocks_as(profiles.spare, newer))
    assert len(FakeBrowser.made) == 2


def test_a_newly_allowed_site_is_put_in_the_prepared_profile(qapp, spare, profiles, tmp_path):
    before = wanted(tmp_path, "1")
    prepare(qapp, spare, profiles, before)
    (profiles.prepared / "from before").touch()
    now = Wanted(before.blockers, True, ("site.test",))
    spare.keep(now, 1, "", "")
    assert (profiles.preparing / "from before").exists()
    FakeSetup.made[-1].finished(Outcome(True))
    FakeBrowser.made[-1].exited()
    assert settle(qapp, lambda: blocks_as(profiles.spare, now))


def test_one_that_failed_or_was_cut_short_is_not_used(qapp, spare, profiles, tmp_path):
    want = wanted(tmp_path, "1")
    spare.keep(want, 1, "", "")
    FakeSetup.made[-1].finished(Outcome(False))
    FakeBrowser.made[-1].exited()
    spare.keep(want, 1, "", "")
    spare.stop(0)
    FakeBrowser.made[-1].exited()
    qapp.processEvents()
    assert not spare._copying and not profiles.prepared.exists() and not profiles.spare.exists()


def test_nothing_is_prepared_while_blocking_is_off(spare, tmp_path):
    spare.keep(wanted(tmp_path, "1", on=False), 1, "", "")
    assert FakeBrowser.made == []
