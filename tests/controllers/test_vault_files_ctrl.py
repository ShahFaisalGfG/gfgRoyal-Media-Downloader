"""The Vaults tab's open vault: its files listed like the Library, changed in place, with nothing of them kept."""

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Signal

from gfgmd.controllers.player_ctrl import PlayerController
from gfgmd.controllers.vault_files_ctrl import VaultFilesController, added_text
from gfgmd.services.context import AppContext
from gfgmd.services.gfglock import DRIVER
from gfgmd.services.vault_files import Added
from gfgmd.system import ON_WINDOWS
from gfgmd.utils.settings import get_default_settings, save_settings


class Vaults(QObject):
    """Stands in for the Vaults tab's controller."""

    unlocked = Signal(str, str, str)
    opening = Signal(str)
    locking = Signal(str)
    changed = Signal()
    refreshed = Signal()

    def __init__(self, drive: str) -> None:
        super().__init__()
        self.rows = {"a1": {"vaultId": "a1", "name": "Personal", "open": True, "problem": "", "path": drive, "folder": "C:/V",
                            "needsPassword": False, "state": "open"},
                     "b2": {"vaultId": "b2", "name": "Private", "open": False, "problem": "", "path": "", "folder": "C:/P",
                            "needsPassword": True, "state": "locked"}}
        self.shared: list[tuple[str, str]] = []
        self.launched: list[str] = []

    def vault(self, vault_id: str):
        return self.rows.get(vault_id)

    def refresh(self) -> None:
        self.refreshed.emit()

    def openDrive(self, vault_id: str) -> None:
        self.launched.append(vault_id)

    def share(self, vault_id: str, item: str) -> str:
        self.shared.append((vault_id, item))
        return ""


def wait_for(qapp, condition, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def drive(tmp_path: Path) -> Path:
    folder = tmp_path / "drive"
    (folder / "Road trip").mkdir(parents=True)
    for name in ("Part 10.mp4", "Part 2.mp4", "Part 2.en.srt", "Night Drive.mp3", "Lake.jpg", "notes.txt", "alone.srt"):
        (folder / name).write_bytes(b"x")
    (folder / "Road trip" / "Coast.mp4").write_bytes(b"x")
    return folder


@pytest.fixture
def shelf(qapp, tmp_path, drive, monkeypatch):
    save_settings(get_default_settings())
    context = AppContext(tmp_path / "app")
    monkeypatch.setattr("gfgmd.controllers.vault_files_ctrl.picture_in_memory", lambda _tool, path, _kind: f"data:{Path(path).name}")
    released = []
    ctrl = VaultFilesController(context, Vaults(str(drive)), release_files=released.append)  # type: ignore[arg-type]
    ctrl.released = released  # type: ignore[attr-defined]
    yield ctrl
    ctrl.shutdown()
    context.store.close()


def names(ctrl) -> list[str]:
    return [row["fileName"] for row in ctrl.model.rows()]


def test_an_open_vault_is_browsed_and_played_in_place(qapp, shelf, drive) -> None:
    shelf.open("a1")
    assert wait_for(qapp, lambda: not shelf.loading)
    assert shelf.trail == ["Personal"]
    assert [Path(path).name for path in shelf.playlist()] == ["Lake.jpg", "Night Drive.mp3", "Part 2.mp4", "Part 10.mp4"]
    assert shelf.holds(str(drive / "Part 2.mp4")) and not shelf.holds("C:/Users/x/Part 2.mp4")
    shelf.enter(str(drive / "Road trip"))
    assert wait_for(qapp, lambda: names(shelf) == ["Coast.mp4"]) and shelf.trail == ["Personal", "Road trip"]
    shelf.up()
    assert wait_for(qapp, lambda: "Part 2.mp4" in names(shelf))
    shelf.up()
    assert shelf.vaultId == "" and names(shelf) == [] and not shelf.holds(str(drive / "Part 2.mp4"))


def test_a_locked_vault_asks_for_its_password_then_opens(qapp, shelf, drive) -> None:
    asked = []
    shelf.passwordNeeded.connect(lambda *vault: asked.append(vault))
    shelf.open("b2")
    assert asked == [("b2", "Private")] and shelf.vaultId == ""
    shelf._vaults.unlocked.emit("a1", "Personal", str(drive))  # another one, unlocked in the Vaults tab
    assert shelf.vaultId == ""
    shelf._vaults.unlocked.emit("b2", "Private", str(drive))
    assert shelf.vaultId == "b2"


def test_a_typed_password_opens_the_drive_too(qapp, shelf, drive) -> None:
    shelf.open("b2")
    shelf._vaults.unlocked.emit("b2", "Private", str(drive))
    assert shelf.vaultId == "b2" and shelf._vaults.launched == ["b2"]
    shelf.close()
    shelf.open("a1")  # open already: only its files show
    assert shelf.vaultId == "a1" and shelf._vaults.launched == ["b2"]
    shelf.close()
    shelf._vaults.unlocked.emit("b2", "Private", str(drive))  # for its downloads, in the Downloads tab
    assert shelf.vaultId == "" and shelf._vaults.launched == ["b2"]


def test_a_vault_made_or_recovered_here_shows_its_files(shelf, drive) -> None:
    shelf._vaults.opening.emit("b2")
    shelf._vaults.rows["b2"] |= {"open": True, "path": str(drive), "needsPassword": False}
    shelf._vaults.changed.emit()
    assert shelf.vaultId == "b2" and shelf._vaults.launched == []


def test_a_vault_unlocked_in_gfglock_meanwhile_opens_without_its_password(shelf, drive) -> None:
    opened = []
    shelf.opened.connect(opened.append)
    shelf.open("b2")
    shelf._vaults.changed.emit()
    assert shelf.vaultId == "" and opened == []
    shelf._vaults.rows["b2"] |= {"open": True, "path": str(drive), "needsPassword": False}
    shelf._vaults.changed.emit()
    assert shelf.vaultId == "b2" and opened == ["b2"]
    shelf.close()
    shelf._vaults.changed.emit()  # nothing is asked for any more
    assert shelf.vaultId == ""


def test_a_vault_open_in_gfglock_alone_still_asks_for_its_password(shelf, drive) -> None:
    """It shows as no drive, so gfgLock lets this app see its files only for the password."""
    asked = []
    shelf.passwordNeeded.connect(lambda *vault: asked.append(vault))
    shelf._vaults.rows["b2"] |= {"open": True}
    shelf.open("b2")
    shelf._vaults.changed.emit()
    assert asked == [("b2", "Private")] and shelf.vaultId == ""
    shelf._vaults.unlocked.emit("b2", "Private", str(drive))
    assert shelf.vaultId == "b2"


def test_a_private_vaults_file_is_shared_before_another_app_opens_it(qapp, shelf, drive, tmp_path, monkeypatch) -> None:
    started, player = [], PlayerController(shelf._context)
    monkeypatch.setattr("gfgmd.controllers.player_ctrl.desktop.open_path", started.append)
    player.is_private, player.share_private = shelf.holds, shelf.share
    shelf.open("a1")
    coast, outside = str(drive / "Road trip" / "Coast.mp4"), str(tmp_path / "Other.mp4")
    assert not shelf.canReveal(coast) and shelf.canReveal(outside)
    player.openInSystem(outside)
    assert started == [outside]
    player.openInSystem(coast)
    assert wait_for(qapp, lambda: started == [outside, coast]) and shelf._vaults.shared == [("a1", "Road trip/Coast.mp4")]
    if ON_WINDOWS:
        shelf._root = "V:\\"  # as a drive, every program sees it
        assert shelf.canReveal("V:\\Coast.mp4") and shelf.share("V:\\Coast.mp4") == "V:\\Coast.mp4"
        assert len(shelf._vaults.shared) == 1
    player.shutdown()


def test_a_vault_open_without_its_driver_says_what_is_needed(shelf) -> None:
    said = []
    shelf.notice.connect(said.append)
    shelf.open("b2")
    shelf._vaults.unlocked.emit("b2", "Private", "")
    assert shelf.vaultId == "" and said == [f"Install {DRIVER} to see Private's files here."]


def test_locking_closes_it_and_the_players_let_go_first(qapp, shelf, drive) -> None:
    shelf.open("a1")
    assert wait_for(qapp, lambda: not shelf.loading)
    shelf._vaults.locking.emit("b2")
    assert shelf.vaultId == "a1"
    shelf._vaults.locking.emit("a1")
    assert shelf.vaultId == "" and len(shelf.released) == 1


LOCKED = {"open": False, "path": "", "needsPassword": True}


def test_a_vault_that_locked_itself_closes_and_says_so(qapp, shelf, drive) -> None:
    said = []
    shelf.notice.connect(said.append)
    shelf.open("a1")
    assert wait_for(qapp, lambda: not shelf.loading)
    drive.rename(drive.with_name("elsewhere"))
    shelf._vaults.rows["a1"] |= LOCKED
    shelf.look()
    assert wait_for(qapp, lambda: shelf.vaultId == "") and said == ["Personal is locked."]


def test_a_vault_that_locked_before_it_was_clicked_asks_for_its_password(qapp, shelf, drive) -> None:
    said, asked = [], []
    shelf.notice.connect(said.append)
    shelf.passwordNeeded.connect(lambda *vault: asked.append(vault))
    drive.rename(drive.with_name("elsewhere"))
    told = shelf._vaults.refresh
    shelf._vaults.refresh = lambda: (shelf._vaults.rows["a1"].update(LOCKED), told())
    shelf.open("a1")
    assert wait_for(qapp, lambda: asked == [("a1", "Personal")]) and shelf.vaultId == "" and said == []


def test_an_open_vault_is_never_called_locked(qapp, shelf, drive) -> None:
    """One that can't be read for a moment is read again; one that never can says that."""
    said = []
    shelf.notice.connect(said.append)
    away = drive.with_name("elsewhere")
    drive.rename(away)
    again = shelf._vaults.refresh
    shelf._vaults.refresh = lambda: (away.rename(drive), again())
    shelf.open("a1")
    assert wait_for(qapp, lambda: "Part 2.mp4" in names(shelf)) and said == []
    shelf._vaults.refresh = again
    drive.rename(away)
    shelf.look()
    assert wait_for(qapp, lambda: shelf.vaultId == "")
    assert said == ["Personal's files couldn't be read. Quit the app, then open it again."]


def test_a_vaults_songs_leave_no_position_or_name(qapp, tmp_path, drive, monkeypatch) -> None:
    context = AppContext(tmp_path / "app2")
    player = PlayerController(context)
    song = str(drive / "Night Drive.mp3")
    player.is_private = lambda path: path.startswith(str(drive))
    player.savePosition(song, 60_000, 600_000)
    assert context.store._db.execute("SELECT count(*) FROM playback").fetchone()[0] == 0
    assert "Night Drive" not in player._log_name(song) and player._log_detail(song, "Night Drive.mp3: refused") == "no details"
    player.shutdown()
    context.store.close()


def done(qapp, shelf) -> bool:
    return wait_for(qapp, lambda: not shelf.workText and not shelf.loading and not shelf._looking)


def test_files_are_added_exported_renamed_and_deleted(qapp, shelf, drive, tmp_path, monkeypatch) -> None:
    said, binned = [], []
    shelf.notice.connect(said.append)
    monkeypatch.setattr("gfgmd.services.vault_files.to_recycle_bin", lambda paths: binned.extend(paths) or True)
    clip = tmp_path / "Clip.mp4"
    clip.write_bytes(b"clip")
    shelf.addTo("a1", [clip.as_uri()])  # opens the vault, then adds
    assert wait_for(qapp, lambda: said) and done(qapp, shelf)
    assert said == ["Moved 1 file to Personal."] and binned == [str(clip)] and "Clip.mp4" in names(shelf)
    assert shelf.newFolder("Trips") == "" and shelf.newFolder("Trips") == "Trips is already there."
    assert shelf.renameItem(str(drive / "Part 2.mp4"), "Intro.mp4") == "" and (drive / "Intro.en.srt").exists()
    assert shelf.renameItem(str(tmp_path / "Clip.mp4"), "x.mp4") == "The vault is locked."  # not one of its files
    assert done(qapp, shelf) and {"Trips", "Intro.mp4"} <= set(names(shelf))
    out = tmp_path / "out"
    out.mkdir()
    shelf.exportItems([str(drive / "Intro.mp4")], out.as_uri())
    assert wait_for(qapp, lambda: len(said) == 2) and said[-1] == "Exported 2 files to out."
    shelf.exportItems([str(drive / "Intro.mp4")], drive.as_uri())
    assert said[-1] == "Choose a folder outside the vault."
    shelf.deleteItems([str(drive / "Intro.mp4"), str(tmp_path / "Clip.mp4")])
    assert wait_for(qapp, lambda: len(said) == 4) and said[-1] == "Deleted 1 item."
    assert done(qapp, shelf) and "Intro.mp4" not in names(shelf) and clip.exists() and not (drive / "Intro.en.srt").exists()


def test_a_kind_and_a_search_reach_into_folders_and_back_leaves_them(qapp, shelf, drive) -> None:
    shelf.open("a1")
    shelf.setKind("video")
    assert wait_for(qapp, lambda: names(shelf) == ["Coast.mp4", "Part 2.mp4", "Part 10.mp4"])
    shelf.setQuery("coast")
    assert wait_for(qapp, lambda: names(shelf) == ["Coast.mp4"]) and shelf.model.rows()[0]["uploader"] == "Road trip"
    shelf.up()
    assert shelf.vaultId == "a1" and shelf.kind == shelf.query == ""
    shelf.setQuery("road")
    assert wait_for(qapp, lambda: names(shelf) == ["Road trip"])
    shelf.enter(shelf.paths()[0])
    assert wait_for(qapp, lambda: names(shelf) == ["Coast.mp4"]) and shelf.query == ""


def test_the_view_is_remembered(qapp, shelf) -> None:
    shelf.open("a1")
    shelf.remember("sort", "size")
    shelf.remember("files_grid", True)
    assert (shelf.sort, shelf.asGrid, shelf.vaultsAsGrid, shelf.showHidden, shelf.removeOriginals) == ("size", True, False, False, True)


def test_a_picture_is_made_once_for_a_row_that_shows(qapp, shelf, drive, monkeypatch) -> None:
    class Tools:
        ffmpeg = "ffmpeg"
    monkeypatch.setattr(shelf._context, "tools", lambda: Tools)
    shelf.open("a1")
    assert done(qapp, shelf)
    for path in (drive / "Part 2.mp4", drive / "Road trip", drive / "notes.txt"):
        shelf.wantPicture(str(path))
    assert wait_for(qapp, lambda: any(row["thumbnail"] == "data:Part 2.mp4" for row in shelf.model.rows()))
    assert list(shelf._pictures) == [str(drive / "Part 2.mp4")]


def test_what_adding_came_to_is_told() -> None:
    assert added_text(Added(files=3), "Trips", removed=True) == "Moved 3 files to Trips."
    assert added_text(Added(files=1, kept=1), "Trips", removed=True) == "Added 1 file to Trips. The original couldn't be removed."
    assert added_text(Added(failed=["a.txt is a link. Add what it leads to."]), "Trips", removed=False).startswith("a.txt is a link")
    assert added_text(Added(stopped=True), "Trips", removed=False).endswith("locked before the rest was added.")
