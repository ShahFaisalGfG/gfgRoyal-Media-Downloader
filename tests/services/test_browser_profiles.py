"""The Browser page's profile folders: Normal's stays, and each Incognito one goes."""

from pathlib import Path

from gfgmd.services import browser_profiles
from gfgmd.services.browser_profiles import BrowserProfiles, drop


def test_each_incognito_session_gets_a_folder_of_its_own(tmp_path: Path) -> None:
    profiles = BrowserProfiles(tmp_path)
    assert profiles.leftovers() == []
    first, second = profiles.new_private(), profiles.new_private()
    assert first != second and first.is_dir() and profiles.normal not in (first, second)
    assert set(profiles.leftovers()) == {first, second}


def test_a_profile_still_in_use_is_tried_again(tmp_path: Path, monkeypatch) -> None:
    folder, tries = tmp_path / "profile", []
    folder.mkdir()

    def busy_twice(path: Path, ignore_errors: bool) -> None:
        tries.append(path)
        if len(tries) == 3:
            path.rmdir()

    monkeypatch.setattr(browser_profiles, "_WAIT_S", 0)
    monkeypatch.setattr(browser_profiles.shutil, "rmtree", busy_twice)
    assert drop(folder) and len(tries) == 3


def test_a_profile_that_stays_in_use_is_logged_without_its_name(tmp_path: Path, monkeypatch) -> None:
    folder, lines = tmp_path / "profile", []
    folder.mkdir()
    monkeypatch.setattr(browser_profiles, "_WAIT_S", 0)
    monkeypatch.setattr(browser_profiles.shutil, "rmtree", lambda *_args, **_more: None)
    monkeypatch.setattr(browser_profiles, "write_log", lambda message, _level: lines.append(message))
    assert not drop(folder)
    assert len(lines) == 1 and str(folder) not in lines[0]


def test_a_folder_that_isnt_there_counts_as_deleted(tmp_path: Path) -> None:
    assert drop(tmp_path / "never")
