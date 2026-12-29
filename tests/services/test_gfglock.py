"""gfgLock for vaults: finding any copy, reading its answers, sealing downloads into a vault."""

import os
import sys
import textwrap
from pathlib import Path

import pytest

from gfgmd.services import gfglock, update_install, vault_sealer
from gfgmd.services.gfglock import GfgLock
from gfgmd.services.vault_sealer import SealBatch, VaultSealer, staged_beside
from gfgmd.system import ON_WINDOWS


@pytest.fixture
def fake_cli(tmp_path: Path) -> tuple[str, ...]:
    """A stand-in `gfglock` that answers --version and `vault list/add --json` as gfgLock 3.2.2 does."""
    script = tmp_path / "fake_gfglock.py"
    script.write_text(textwrap.dedent('''
        import json, sys
        args = sys.argv[1:]
        if args == ["--version"]:
            print("gfglock 3.2.2")
        elif args[:2] == ["vault", "list"]:
            print(json.dumps({"vaults": [{"name": "Personal", "vault_id": "a1", "folder": "C:/V", "open": False,
                                          "found": True, "takes_locked_files": True}], "ok": True, "exit_code": 0}))
        elif args[:2] == ["vault", "create"]:
            with open(sys.argv[0] + ".asked", "w") as asked:
                asked.write(" ".join(args) + " < " + sys.stdin.read())
            print(json.dumps({"ok": True, "exit_code": 0, "vault_id": "n1", "recovery_key": "AAAA"}))
        elif args[:2] == ["vault", "add"]:
            files = [a for a in args[4:] if not a.startswith("--") and a not in ("Videos", "pin-ok")]
            pin = args[args.index("--pin") + 1] if "--pin" in args else ""
            if pin == "wrong":
                print(json.dumps({"added": [], "failed": [{"path": files[0], "message": "This vault's key changed"}],
                                  "ok": False, "exit_code": 1}))
            else:
                print(json.dumps({"added": files, "failed": [], "ok": True, "exit_code": 0}))
    '''), encoding="utf-8")
    return (sys.executable, str(script))


@pytest.fixture(autouse=True)
def versions(tmp_path: Path, monkeypatch) -> Path:
    """Where the versions of the gfgLock copies found are remembered."""
    file = tmp_path / "versions.json"
    monkeypatch.setattr(gfglock, "_versions_file", lambda: file)
    return file


def test_a_copy_is_asked_for_its_version_only_until_its_file_changes(monkeypatch, tmp_path, versions) -> None:
    program, asked = tmp_path / "gfglock.exe", []
    program.write_bytes(b"one")
    monkeypatch.setattr(gfglock, "_candidates", lambda: [(str(program), "cli")])
    monkeypatch.setattr(gfglock, "_version", lambda command: asked.append(command) or "3.3.0")
    for _start in range(3):
        assert gfglock.find() == GfgLock((str(program), "cli"), "3.3.0")
    assert len(asked) == 1
    program.write_bytes(b"updated")
    gfglock.find()
    assert len(asked) == 2
    gfglock.find(again=True)
    assert len(asked) == 3
    for damaged in ("{", "[]", '{"a": 1}'):
        versions.write_text(damaged, encoding="utf-8")
        assert gfglock.find() is not None


def test_a_copy_too_old_for_vaults_is_asked_each_time(monkeypatch, tmp_path) -> None:
    program, answers = tmp_path / "gfglock.exe", iter(["3.2.1", "3.2.2"])
    program.write_bytes(b"one")
    monkeypatch.setattr(gfglock, "_candidates", lambda: [(str(program),)])
    monkeypatch.setattr(gfglock, "_version", lambda _command: next(answers))
    assert [lock.version for lock in (gfglock.find(), gfglock.find()) if lock] == ["3.2.1", "3.2.2"]


def test_the_newest_working_copy_is_found_and_its_vaults_read(monkeypatch, fake_cli) -> None:
    monkeypatch.setattr(gfglock, "_candidates", lambda: [("missing.exe",), fake_cli])
    lock = gfglock.find()
    assert lock is not None and lock.version == "3.2.2" and lock.new_enough
    overview = gfglock.overview(lock)
    assert not overview.window and overview.can_mount and overview.notices == []
    assert overview.vaults == [{"name": "Personal", "vault_id": "a1", "folder": "C:/V", "open": False, "found": True,
                                "takes_locked_files": True}]


@pytest.mark.parametrize("answer, there", [({"can_mount": False}, False), ({"winfsp": False}, False), ({}, True)])
def test_what_vaults_open_through_is_read_by_its_old_name_too(monkeypatch, answer, there) -> None:
    monkeypatch.setattr(gfglock, "run", lambda _lock, *_arguments: answer)
    assert gfglock.overview(GfgLock(("gfglock",), "3.2.2")).can_mount is there


def test_a_new_vault_takes_files_while_locked_and_its_password_stays_off_the_command_line(fake_cli) -> None:
    assert gfglock.create(GfgLock(fake_cli, "3.2.2"), "-Clips", "secret", "D:/V")["recovery_key"] == "AAAA"
    assert Path(fake_cli[1] + ".asked").read_text() == \
        "vault create --json --password-stdin --takes-locked-files --folder D:/V -- -Clips < secret\n"


def test_a_gfglock_older_than_vaults_is_not_new_enough() -> None:
    assert not GfgLock(("gfglock",), "3.2.1").new_enough
    assert GfgLock(("gfglock",), "3.3.0").new_enough


@pytest.mark.parametrize(("kind", "package"), [
    (update_install.SYSTEM, "system"), (update_install.USER, "user"), (update_install.PORTABLE_EXE, "portable-exe"),
    (update_install.PORTABLE_FOLDER, "portable-exe"), (update_install.SOURCE, "user")])
def test_download_gets_the_gfglock_that_matches_this_install(monkeypatch, kind, package) -> None:
    monkeypatch.setattr(update_install, "detect_install_kind", lambda: kind)
    assert gfglock.package_kind() == (package if ON_WINDOWS else "portable-exe")  # on Linux always its AppImage


def test_subtitles_and_lyrics_follow_their_file_but_partial_files_dont(tmp_path) -> None:
    for name in ("Song.mp3", "Song.lrc", "Song.en.srt", "Song.mp3.part", "Songs.mp3", "Song [x].mp3"):
        (tmp_path / name).write_text("x")
    assert [p.name for p in staged_beside(tmp_path / "Song.mp3")] == ["Song.en.srt", "Song.lrc"]
    assert [p.name for p in staged_beside(tmp_path / "Song [x].mp3")] == []


def _sealed(monkeypatch, lock: GfgLock | None, batch: SealBatch) -> tuple[str, bool]:
    monkeypatch.setattr(vault_sealer.gfglock, "find", lambda: lock)
    messages: list[tuple[str, bool]] = []
    sealer = VaultSealer(lambda message, _batch, sealed: messages.append((message, sealed)))
    sealer.seal(batch)
    sealer.wait()
    return messages[0]


def test_a_sealed_download_reports_what_went_into_the_vault(monkeypatch, fake_cli, tmp_path) -> None:
    clip = tmp_path / "Clip.mp4"
    clip.write_text("x")
    batch = SealBatch("a1", "pin-ok", "Personal", "Videos", [clip])
    assert _sealed(monkeypatch, GfgLock(fake_cli, "3.2.2"), batch) == ("Saved 1 file into the vault Personal.", True)


def test_a_changed_vault_key_or_a_missing_gfglock_keeps_the_files(monkeypatch, fake_cli, tmp_path) -> None:
    clip = tmp_path / "Clip.mp4"
    clip.write_text("x")
    message, sealed = _sealed(monkeypatch, GfgLock(fake_cli, "3.2.2"), SealBatch("a1", "wrong", "Personal", "Videos", [clip]))
    assert "key changed" in message and not sealed and clip.exists()
    message, sealed = _sealed(monkeypatch, None, SealBatch("a1", "pin-ok", "Personal", "Videos", [clip]))
    assert "needs gfgLock" in message and not sealed and clip.exists()


class _Vault:
    """gfgLock's `vault add --move` as a stand-in: refuses the files in `refuse`, can't delete those in `stuck`."""

    def __init__(self, monkeypatch, refuse: tuple[str, ...] = (), stuck: tuple[str, ...] = (), answer: dict | None = None) -> None:
        self.calls: list[list[str]] = []
        self.refuse, self.stuck, self.answer = refuse, stuck, answer
        monkeypatch.setattr(gfglock, "run", self.run)

    def run(self, _lock, *arguments, **_options) -> dict:
        files = [Path(a) for a in arguments[2:arguments.index("--into")]]
        self.calls.append([f.name for f in files])
        if self.answer is not None:
            return self.answer
        added, failed = [], []
        for file in files:
            if file.name in self.refuse:
                failed.append({"path": str(file), "message": "Permission denied."})
                continue
            added.append(str(file))
            if file.name in self.stuck:
                failed.append({"path": str(file), "message": "Sealed, but the original couldn't be deleted"})
            else:
                file.unlink()
        return {"added": added, "failed": failed, "ok": not failed}


def _batch(folder: Path, *names: str) -> SealBatch:
    batch = SealBatch("a1", "", "Personal", "Videos")
    for name in names:
        (folder / name).write_text("x")
        caption = folder / f"{Path(name).stem}.en.srt"
        caption.write_text("x")
        batch.put(folder / name, [caption])
    return batch


_LOCK = GfgLock(("gfglock",), "3.2.2")


def test_subtitles_go_into_the_vault_only_after_their_video(monkeypatch, tmp_path) -> None:
    vault = _Vault(monkeypatch, refuse=("Two.mp4",))
    batch = _batch(tmp_path, "One.mp4", "Two.mp4")
    message, everything = _sealed(monkeypatch, _LOCK, batch)
    assert vault.calls == [["One.mp4", "Two.mp4"], ["One.en.srt"]]
    assert message == "1 file couldn't go into Personal and stayed in their folder." and not everything
    assert batch.gone == {tmp_path / "One.mp4", tmp_path / "One.en.srt"} and (tmp_path / "Two.en.srt").exists()


def test_a_video_open_elsewhere_is_in_the_vault_and_still_here(monkeypatch, tmp_path) -> None:
    _Vault(monkeypatch, stuck=("One.mp4",))
    batch = _batch(tmp_path, "One.mp4")
    message, everything = _sealed(monkeypatch, _LOCK, batch)
    assert "stayed in their folder too" in message and not everything
    assert tmp_path / "One.mp4" not in batch.gone


def test_a_vault_that_cant_be_used_takes_nothing(monkeypatch, tmp_path) -> None:
    _Vault(monkeypatch, answer={"ok": False, "message": "There is no vault called a1."})
    batch = _batch(tmp_path, "One.mp4")
    assert _sealed(monkeypatch, _LOCK, batch) == ("There is no vault called a1. The files stay in their folder.", False)
    assert not batch.gone and (tmp_path / "One.mp4").exists()


def test_many_files_go_in_several_commands(monkeypatch, tmp_path) -> None:
    vault = _Vault(monkeypatch)
    monkeypatch.setattr(vault_sealer, "_PATHS_PER_COMMAND", 2 * (len(str(tmp_path / "1.mp4")) + 3))
    batch = SealBatch("a1", "", "Personal", "Videos")
    for name in ("1.mp4", "2.mp4", "3.mp4"):
        (tmp_path / name).write_text("x")
        batch.put(tmp_path / name, [])
    assert _sealed(monkeypatch, _LOCK, batch) == ("Saved 3 files into the vault Personal.", True)
    assert vault.calls == [["1.mp4", "2.mp4"], ["3.mp4"]]


def test_a_closing_app_hands_nothing_more_over(monkeypatch, tmp_path) -> None:
    vault = _Vault(monkeypatch)
    monkeypatch.setattr(vault_sealer.gfglock, "find", lambda: _LOCK)
    sealer = VaultSealer(lambda *_: None)
    sealer.close(1)
    sealer.seal(_batch(tmp_path, "One.mp4"))
    sealer.wait()
    assert vault.calls == [] and (tmp_path / "One.mp4").exists()


def test_a_vault_that_cant_be_used_says_why() -> None:
    assert gfglock.problem_of({"found": True, "problem": ""}) == ""
    assert gfglock.problem_of({"found": False, "problem": "this vault is too old"}) == "This vault is too old"
    assert gfglock.problem_of({"found": False}) == "Folder missing"


def test_this_app_gives_the_password_to_see_a_vault_that_shows_as_no_drive(monkeypatch) -> None:
    asked = []

    def run(_lock, *arguments, **_options) -> dict:
        asked.append(arguments)
        return {"ok": True, "path": "C:\\Mounts\\a1\\Trip\\Coast.mp4"}

    monkeypatch.setattr(gfglock, "run", run)
    lock = GfgLock(("gfglock",), "3.2.2")
    gfglock.unlock(lock, "a1", "right")
    assert gfglock.share(lock, "a1", "Trip/Coast.mp4").endswith("Coast.mp4")
    assert asked == [("unlock", "a1", "--share-with", str(os.getpid())), ("share", "a1", "Trip/Coast.mp4")]
    needs = gfglock.needs_password
    assert needs({"open": False}) and needs({"open": True, "mode": "folder", "path": ""})
    assert not needs({"open": True, "mode": "folder", "path": "C:\\Mounts\\a1\\"})
    assert not needs({"open": True, "mode": "drive", "path": "V:\\"}) and not needs({"open": True, "mode": "copies", "path": ""})
