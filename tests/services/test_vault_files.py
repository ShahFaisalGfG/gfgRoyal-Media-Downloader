"""An open vault's files as ordinary files: listing, adding, exporting, renaming, and deleting."""

import sys
from pathlib import Path

import pytest

from gfgmd.services import vault_files
from gfgmd.services.vault_files import VaultFileError, add_sources, export_items, list_items


@pytest.fixture
def drive(tmp_path: Path) -> Path:
    folder = tmp_path / "drive"
    (folder / "Road trip").mkdir(parents=True)
    for name, size in (("Part 10.mp4", 9), ("Part 2.mp4", 5), ("Part 2.en.srt", 1), ("Night Drive.mp3", 3), ("Lake.jpg", 2),
                       ("notes.txt", 1), ("alone.srt", 1), (".secret.mp4", 1), ("Road trip/Coast.mp4", 7)):
        (folder / name).write_bytes(b"x" * size)
    return folder


@pytest.fixture
def binned(monkeypatch) -> list[str]:
    gone: list[str] = []
    monkeypatch.setattr(vault_files, "to_recycle_bin", lambda paths: gone.extend(paths) or True)
    return gone


def names(items) -> list[str]:
    return [item.name for item in items or []]


def test_a_folder_lists_folders_first_in_natural_order_without_captions_beside_media(drive) -> None:
    items = list_items(str(drive)) or []
    assert names(items) == ["Road trip", "alone.srt", "Lake.jpg", "Night Drive.mp3", "notes.txt", "Part 2.mp4", "Part 10.mp4"]
    assert [item.kind for item in items] == ["folder", "file", "photo", "audio", "file", "video", "video"]
    assert list_items(str(drive / "gone")) is None
    assert {".secret.mp4", "Part 2.en.srt"} <= set(names(list_items(str(drive), hidden=True)))


def test_a_kind_or_search_goes_through_every_folder(drive) -> None:
    videos = list_items(str(drive), kind="video", sort="size") or []
    assert names(videos) == ["Part 10.mp4", "Coast.mp4", "Part 2.mp4"] and videos[1].within == "Road trip"
    assert names(list_items(str(drive), query="PART 2")) == ["Part 2.mp4"]
    (drive / ".hidden").mkdir()
    (drive / ".hidden" / "Deep.mp4").write_bytes(b"x")
    assert "Deep.mp4" not in names(list_items(str(drive), kind="video"))


def test_adding_moves_what_arrived_whole_and_keeps_the_rest(drive, binned, tmp_path) -> None:
    trip = tmp_path / "Trip"
    (trip / "Day 1").mkdir(parents=True)
    (trip / "Day 1" / "a.txt").write_text("a")
    clip = tmp_path / "Part 2.mp4"
    clip.write_bytes(b"new")
    own = tmp_path / "encrypted"
    own.mkdir()
    steps = []
    result = add_sources(str(drive), [trip, clip, tmp_path / "gone.txt", drive / "notes.txt", own], True, str(drive), str(own),
                         lambda done, total: steps.append((done, total)))
    assert (result.files, result.kept, len(result.failed)) == (2, 0, 3) and binned == [str(trip), str(clip)]
    assert (drive / "Trip" / "Day 1" / "a.txt").read_text() == "a"
    assert (drive / "Part 2 (2).mp4").read_bytes() == b"new" and (drive / "Part 2.mp4").read_bytes() == b"xxxxx"
    assert steps[-1] == (4, 5)


def test_an_empty_vault_is_not_taken_for_a_locked_one(drive, tmp_path, monkeypatch) -> None:
    def nothing(_folder):
        raise FileNotFoundError(2, "The system cannot find the file specified")
    monkeypatch.setattr(vault_files.os, "scandir", nothing)
    assert list_items(str(drive)) == [] and list_items(str(drive), kind="video") == []
    assert list_items(str(tmp_path / "gone")) is None


def test_a_folder_with_a_vault_in_it_is_never_removed(drive, binned, tmp_path) -> None:
    (tmp_path / "Backup" / "Vault 1").mkdir(parents=True)
    (tmp_path / "Backup" / "Vault 1" / "vault.gfgv").write_text("{}")
    result = add_sources(str(drive), [tmp_path / "Backup"], True, str(drive))
    assert (result.files, result.kept) == (1, 1) and binned == []


def test_an_original_that_changed_meanwhile_stays(drive, binned, tmp_path, monkeypatch) -> None:
    clip = tmp_path / "Clip.mp4"
    clip.write_bytes(b"one")
    copy = vault_files._copy

    def edited(source, target, stop):
        count = copy(source, target, stop)
        source.write_bytes(b"another")
        return count
    monkeypatch.setattr(vault_files, "_copy", edited)
    result = add_sources(str(drive), [clip], True, str(drive))
    assert (result.files, result.kept) == (1, 1) and binned == []


def test_a_vault_that_locks_meanwhile_leaves_no_half_file(drive, binned, tmp_path) -> None:
    clip = tmp_path / "Clip.mp4"
    clip.write_bytes(b"x" * 100)
    answers = iter([False, True])
    result = add_sources(str(drive), [clip], True, str(drive), stop=lambda: next(answers, True))
    assert result.stopped and result.files == 0 and binned == [] and not (drive / "Clip.mp4").exists()


def test_exporting_takes_captions_along_and_never_replaces(drive, tmp_path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "Part 2.mp4").write_text("mine")
    paths = [str(drive / "Part 2.mp4"), str(drive / "Road trip"), str(drive / "Road trip" / "Coast.mp4")]
    assert export_items(paths, out) == (3, 0)
    assert (out / "Part 2.mp4").read_text() == "mine" and (out / "Part 2 (2).mp4").read_bytes() == b"xxxxx"
    assert (out / "Part 2.en.srt").exists() and (out / "Road trip" / "Coast.mp4").exists() and not (out / "Coast.mp4").exists()


def test_renaming_takes_captions_along_and_refuses_bad_names(drive) -> None:
    video = str(drive / "Part 2.mp4")
    for name, why in (("", "Type a name"), ("a/b.mp4", "can't have"), ("Part 10.mp4", "already there")):
        with pytest.raises(VaultFileError, match=why):
            vault_files.rename(video, name)
    vault_files.rename(video, "part 2.mp4")  # only its letter case
    assert {"part 2.mp4", "part 2.en.srt"} <= {entry.name for entry in drive.iterdir()}
    vault_files.rename(str(drive / "part 2.mp4"), "Intro.mp4")
    assert (drive / "Intro.mp4").exists() and (drive / "Intro.en.srt").exists() and not (drive / "Part 2.en.srt").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows' names are the same in any case")
def test_a_name_in_another_case_never_replaces_another_file(drive) -> None:
    (drive / "part 2.mp4").write_text("another film")
    with pytest.raises(VaultFileError, match="already there"):
        vault_files.rename(str(drive / "Part 2.mp4"), "part 2.mp4")
    assert (drive / "part 2.mp4").read_text() == "another film" and (drive / "Part 2.mp4").read_bytes() == b"xxxxx"


def test_deleting_takes_whole_folders_and_captions(drive) -> None:
    assert vault_files.delete_items([str(drive / "Part 2.mp4"), str(drive / "Road trip")]) == 0
    assert not (drive / "Part 2.en.srt").exists() and not (drive / "Road trip").exists() and (drive / "Part 10.mp4").exists()
