"""gfgLock for vaults: finding any copy, reading its answers, sealing downloads into a vault."""

import sys
import textwrap
from pathlib import Path

import pytest

from gfgmd.services import gfglock, update_install, vault_sealer
from gfgmd.services.gfglock import GfgLock
from gfgmd.services.vault_sealer import SealBatch, VaultSealer, with_sidecars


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
                asked.write(" ".join(args))
            print(json.dumps({"ok": True, "exit_code": 0, "message": "gfgLock opened on its Create a vault dialog."}))
        elif args[:2] == ["vault", "add"]:
            files = [a for a in args[3:] if not a.startswith("--") and a not in ("Videos", "pin-ok")]
            pin = args[args.index("--pin") + 1] if "--pin" in args else ""
            if pin == "wrong":
                print(json.dumps({"added": [], "failed": [{"path": files[0], "message": "This vault's key changed"}],
                                  "ok": False, "exit_code": 1}))
            else:
                print(json.dumps({"added": files, "failed": [], "ok": True, "exit_code": 0}))
    '''), encoding="utf-8")
    return (sys.executable, str(script))


def test_the_newest_working_copy_is_found_and_its_vaults_read(monkeypatch, fake_cli) -> None:
    monkeypatch.setattr(gfglock, "_candidates", lambda: [(("missing.exe",), ""), (fake_cli, "gfgLock.exe")])
    lock = gfglock.find()
    assert lock is not None and lock.version == "3.2.2" and lock.new_enough
    assert gfglock.vaults(lock) == [{"name": "Personal", "vault_id": "a1", "folder": "C:/V", "open": False, "found": True,
                                     "takes_locked_files": True}]


def test_create_asks_gfglock_for_its_dialog_for_a_vault_that_takes_files_while_locked(fake_cli) -> None:
    gfglock.create_window(GfgLock(fake_cli, "3.2.2", ""))
    assert Path(fake_cli[1] + ".asked").read_text() == "vault create --window --takes-locked-files --json"


def test_a_gfglock_older_than_vaults_is_not_new_enough() -> None:
    assert not GfgLock(("gfglock",), "3.2.1", "").new_enough
    assert GfgLock(("gfglock",), "3.3.0", "").new_enough


@pytest.mark.parametrize(("kind", "package"), [
    (update_install.SYSTEM, "system"), (update_install.USER, "user"), (update_install.PORTABLE_EXE, "portable-exe"),
    (update_install.PORTABLE_FOLDER, "portable-exe"), (update_install.SOURCE, "user")])
def test_download_gets_the_gfglock_that_matches_this_install(monkeypatch, kind, package) -> None:
    monkeypatch.setattr(update_install, "detect_install_kind", lambda: kind)
    assert gfglock.package_kind() == package


def test_subtitles_and_lyrics_follow_their_file_but_partial_files_dont(tmp_path) -> None:
    for name in ("Song.mp3", "Song.lrc", "Song.en.srt", "Song.mp3.part", "Songs.mp3", "Song [x].mp3"):
        (tmp_path / name).write_text("x")
    assert [p.name for p in with_sidecars(tmp_path / "Song.mp3")] == ["Song.mp3", "Song.en.srt", "Song.lrc"]
    assert [p.name for p in with_sidecars(tmp_path / "Song [x].mp3")] == ["Song [x].mp3"]


def _sealed(monkeypatch, lock: GfgLock | None, batch: SealBatch) -> tuple[str, bool]:
    monkeypatch.setattr(vault_sealer.gfglock, "find", lambda: lock)
    messages: list[tuple[str, bool]] = []
    sealer = VaultSealer(lambda message, _job_id, sealed: messages.append((message, sealed)))
    sealer.seal(batch)
    sealer.wait()
    return messages[0]


def test_a_sealed_download_reports_what_went_into_the_vault(monkeypatch, fake_cli, tmp_path) -> None:
    clip = tmp_path / "Clip.mp4"
    clip.write_text("x")
    batch = SealBatch("a1", "pin-ok", "Personal", "Videos", [clip])
    assert _sealed(monkeypatch, GfgLock(fake_cli, "3.2.2", ""), batch) == ("Saved 1 file into the vault Personal.", True)


def test_a_changed_vault_key_or_a_missing_gfglock_keeps_the_files(monkeypatch, fake_cli, tmp_path) -> None:
    clip = tmp_path / "Clip.mp4"
    clip.write_text("x")
    message, sealed = _sealed(monkeypatch, GfgLock(fake_cli, "3.2.2", ""), SealBatch("a1", "wrong", "Personal", "Videos", [clip]))
    assert "key changed" in message and not sealed and clip.exists()
    message, sealed = _sealed(monkeypatch, None, SealBatch("a1", "pin-ok", "Personal", "Videos", [clip]))
    assert "needs gfgLock" in message and not sealed and clip.exists()
