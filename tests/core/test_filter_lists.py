"""Ad blocking on Linux: what is fetched and checked, and that a set of lists is only used once it works."""

import json
import threading
from functools import partial
from pathlib import Path

import pytest

from gfgmd.core import filter_lists
from gfgmd.core.block_engine import EngineError
from gfgmd.core.blockers import Update, refuse
from gfgmd.core.filter_lists import FILTER_LISTS, NAME, git_checksum, installed, tracker_rules
from gfgmd.core.tool_install import ToolVerifyError, open_url
from gfgmd.core.tools import read_manifest
from tests.core.test_tool_install import Server, make_zip, sha

COMMIT = "a" * 40
TRACKERS = ("! trackerdb_category:advertising trackerdb_filter\n||ads.example^\n||more.example^$image\n"
            "! trackerdb_category:hosting trackerdb_filter\n||cdn.example^\n"
            "! trackerdb_category:advertising trackerdb_domain\n||google.com^\n")


class GitHub(Server):
    """The three projects: uBlock Origin's release, its newest lists, and Ghostery's trackers."""

    def __init__(self) -> None:
        super().__init__({})
        self.lists = {place: f"! {name}\n||{name}.example^\n".encode() for name, place, _ in FILTER_LISTS}
        self.version("1.0")
        self.answers["ghostery/trackerdb/releases/latest"] = self._release("ghostery/trackerdb", "trackerdb.txt", TRACKERS.encode())

    answers: dict[str, bytes] = {}

    def version(self, tag: str) -> None:
        package = {f"uBlock0.chromium/{released}": b"||released.example^\n" for _, _, released in FILTER_LISTS}
        package["uBlock0.chromium/js/resources/scriptlets.js"] = tag.encode()
        self.answers = {**self.answers, "gorhill/uBlock/releases/latest": self._release(
            "gorhill/uBlock", f"uBlock0_{tag}.chromium.zip", make_zip(package), tag)}

    def _release(self, project: str, name: str, data: bytes, tag: str = "1") -> bytes:
        self.files[name] = data
        return json.dumps({"tag_name": tag, "assets": [{"name": name, "digest": f"sha256:{sha(data)}",
                           "browser_download_url": f"https://github.com/{project}/releases/download/{tag}/{name}"}]}).encode()

    def __call__(self, url: str, headers: dict | None):
        answers = {**self.answers, "branches/main": json.dumps({"commit": {"sha": COMMIT}}).encode(),
                   "recursive=1": json.dumps({"tree": [{"path": place, "sha": git_checksum(data)}
                                                       for place, data in self.lists.items()]}).encode()}
        found = next((data for part, data in answers.items() if part in url), None)
        if found is None and "raw.githubusercontent.com" in url:
            found = self.lists[url.partition(f"{COMMIT}/")[2]]
        if found is not None:
            self.files[url.rpartition("/")[2]] = found
        return super().__call__(url, headers)


class Engine:
    """Stands in for the library, which only Linux has."""

    broken = False

    def __init__(self, *_paths: Path) -> None:
        if Engine.broken:
            raise EngineError("broken")

    def close(self) -> None:
        pass


@pytest.fixture
def github() -> GitHub:
    return GitHub()


@pytest.fixture
def update(tmp_path: Path, github: GitHub, monkeypatch: pytest.MonkeyPatch):
    Engine.broken = False
    monkeypatch.setattr(filter_lists, "BlockEngine", Engine)
    monkeypatch.setattr(filter_lists, "build_rules", lambda _library, lists, into: into.write_text(
        "".join(sorted(path.read_text() for path in lists.iterdir()))))
    return partial(filter_lists.update, tmp_path, opener=github, library=tmp_path / "engine",
                   convert=lambda package: (package / "js/resources/scriptlets.js").read_text())


def test_the_first_update_takes_everything_and_the_next_only_what_changed(tmp_path, github, update):
    assert installed(tmp_path) == []
    assert update() == Update((NAME,))
    (lists,) = installed(tmp_path)
    assert lists.version == "1.0" and (lists.folder / "scripts.json").read_text() == "1.0"
    names = {path.name for path in (lists.folder / "lists").iterdir()}
    assert names == {name for name, _, _ in FILTER_LISTS} | {"ghostery.txt"}
    assert "released.example" not in (lists.folder / "rules.dat").read_text()  # the newest took their place
    github.requests.clear()
    assert update() == Update()
    assert not any("download" in url or "raw." in url for url, _ in github.requests)
    github.lists["thirdparties/easylist.txt"] = b"||new.example^\n"
    github.requests.clear()
    assert update() == Update((NAME,))
    assert [url.rpartition("/")[2] for url, _ in github.requests if "raw." in url] == ["easylist.txt"]
    assert "new.example" in (installed(tmp_path)[0].folder / "rules.dat").read_text()


def test_a_list_that_isnt_what_github_names_is_left_out(tmp_path, github, update, monkeypatch):
    monkeypatch.setattr(filter_lists, "_read", lambda _url, _opener: b"||forged.example^\n")
    result = update()
    assert result.changed == (NAME,) and "checksum" in result.failures[0]
    rules = (installed(tmp_path)[0].folder / "rules.dat").read_text()
    assert "forged.example" not in rules and "released.example" in rules


def test_nothing_is_installed_without_ublocks_own_part(tmp_path, update):
    def convert(_package: Path) -> str:
        raise ToolVerifyError("no scripts")

    result = update(convert=convert)
    assert result.changed == () and "no scripts" in result.failures[0] and installed(tmp_path) == []


def test_lists_the_engine_refuses_never_take_the_place_of_those_in_use(tmp_path, github, update):
    update()
    before = installed(tmp_path)
    github.version("2.0")
    Engine.broken = True
    result = update()
    assert result.changed == () and "don't work" in result.failures[-1]
    assert installed(tmp_path) == before and before[0].folder.is_dir()
    assert not (tmp_path / ".staging" / NAME).exists()


def test_refused_lists_make_way_for_the_ones_before_and_dont_come_back(tmp_path, github, update):
    update()
    github.version("2.0")
    update()
    assert installed(tmp_path)[0].version == "2.0"
    assert refuse(tmp_path, NAME) and installed(tmp_path)[0].version == "1.0"
    assert update() == Update() and installed(tmp_path)[0].version == "1.0"
    github.version("3.0")
    assert update() == Update((NAME,)) and installed(tmp_path)[0].version == "3.0"


def test_a_stopped_update_changes_nothing(tmp_path, update):
    stop = threading.Event()
    stop.set()
    assert update(stop) == Update()
    assert installed(tmp_path) == [] and read_manifest(tmp_path) == {}


def test_only_ghosterys_rules_about_ads_and_analytics_count():
    assert tracker_rules(TRACKERS) == "||ads.example^$third-party\n||more.example^$image\n"


def test_lists_may_come_from_githubs_file_server_and_tools_may_not():
    with pytest.raises(ToolVerifyError):
        open_url("https://raw.githubusercontent.com/x/y")


def test_the_page_script_is_the_same_on_android():
    root = Path(__file__).resolve().parents[2]
    for name in ("block.js", "page.js"):
        assert (root / "gfgmd/assets" / name).read_bytes() == (root / "android/app/src/main/assets" / name).read_bytes()
