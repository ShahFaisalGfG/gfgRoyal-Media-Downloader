"""The Browser's blockers: which release is taken, how it is checked, and going back to the one before."""

import json
from pathlib import Path

import pytest

from gfgmd.core import blockers
from gfgmd.core.blockers import Update, installed, refuse, update
from gfgmd.core.tools import read_manifest
from tests.core.test_tool_install import Server, make_zip, sha


def extension(version: str, **more: object) -> bytes:
    return make_zip({"manifest.json": json.dumps({"manifest_version": 3, "version": version, **more}).encode(),
                     "js/background.js": b"// blocks"})


class GitHub(Server):
    """Both projects' newest releases."""

    def __init__(self) -> None:
        super().__init__({})
        self.releases: dict[str, bytes] = {}

    def release(self, project: str, name: str, data: bytes, digest: str = "") -> None:
        self.files[name] = data
        self.releases[project] = json.dumps({"tag_name": name, "assets": [
            {"name": name, "browser_download_url": f"https://github.com/{project}/releases/download/v/{name}",
             "digest": f"sha256:{digest or sha(data)}"},
            {"name": "source.firefox.zip", "browser_download_url": "https://github.com/x", "digest": ""}]}).encode()

    def __call__(self, url: str, headers: dict | None):
        self.files["latest"] = next((data for project, data in self.releases.items() if project in url), b"")
        return super().__call__(url, headers)


@pytest.fixture
def github() -> GitHub:
    server = GitHub()
    server.release("uBlockOrigin/uBOL-home", "uBOLite_2026.1.edge.zip", extension("2026.1"))
    server.release("ghostery/ghostery-extension", "ghostery-chromium-10.1.zip", extension("10.1"))
    return server


def versions(root: Path) -> dict[str, str]:
    return {blocker.name: blocker.version for blocker in installed(root)}


def test_both_blockers_install_once_and_then_only_when_they_change(tmp_path: Path, github: GitHub) -> None:
    assert installed(tmp_path) == []
    assert update(tmp_path, opener=github) == Update(("ublock", "ghostery"))
    assert versions(tmp_path) == {"ublock": "2026.1", "ghostery": "10.1"}
    assert all((blocker.folder / "js" / "background.js").is_file() for blocker in installed(tmp_path))
    github.requests.clear()
    assert update(tmp_path, opener=github) == Update()
    assert [url for url, _ in github.requests] == [package.release_api for package in blockers.BLOCKERS]
    github.release("ghostery/ghostery-extension", "ghostery-chromium-10.2.zip", extension("10.2"))
    assert update(tmp_path, opener=github) == Update(("ghostery",))
    assert versions(tmp_path) == {"ublock": "2026.1", "ghostery": "10.2"}


def test_a_damaged_download_changes_nothing_and_the_other_blocker_installs(tmp_path: Path, github: GitHub) -> None:
    github.release("uBlockOrigin/uBOL-home", "uBOLite_2026.2.edge.zip", extension("2026.2"), digest="0" * 64)
    result = update(tmp_path, opener=github)
    assert result.changed == ("ghostery",) and "checksum" in result.failures[0]
    assert versions(tmp_path) == {"ghostery": "10.1"}


@pytest.mark.parametrize("package", [make_zip({"readme.txt": b"no extension"}), make_zip({"manifest.json": b"[]"}),
                                     extension("2026.2", manifest_version=2)])
def test_a_package_that_is_no_extension_is_refused(tmp_path: Path, github: GitHub, package: bytes) -> None:
    update(tmp_path, opener=github)
    github.release("uBlockOrigin/uBOL-home", "uBOLite_2026.2.edge.zip", package)
    assert "extension" in update(tmp_path, opener=github).failures[0]
    assert versions(tmp_path)["ublock"] == "2026.1"


def test_a_version_the_browser_refuses_gives_way_to_the_one_before(tmp_path: Path, github: GitHub) -> None:
    update(tmp_path, opener=github)
    assert not refuse(tmp_path, "ublock"), "the first one has none before it"
    github.release("uBlockOrigin/uBOL-home", "uBOLite_2026.2.edge.zip", extension("2026.2"))
    update(tmp_path, opener=github)
    assert refuse(tmp_path, "ublock") and versions(tmp_path)["ublock"] == "2026.1"
    assert update(tmp_path, opener=github) == Update(), "the refused version isn't fetched again"
    github.release("uBlockOrigin/uBOL-home", "uBOLite_2026.3.edge.zip", extension("2026.3"))
    assert update(tmp_path, opener=github).changed == ("ublock",)
    assert versions(tmp_path)["ublock"] == "2026.3" and "refused" not in read_manifest(tmp_path)["ublock"]


def test_a_deleted_blocker_is_fetched_again(tmp_path: Path, github: GitHub) -> None:
    update(tmp_path, opener=github)
    (installed(tmp_path)[0].folder / "manifest.json").unlink()
    assert list(versions(tmp_path)) == ["ghostery"]
    assert update(tmp_path, opener=github).changed == ("ublock",)
