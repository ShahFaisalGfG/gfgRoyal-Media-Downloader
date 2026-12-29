"""The Vaults tab: whether gfgLock is there, its vaults, what is asked of its command line, and the vault downloads go into."""

import threading
import time

import pytest

from PySide6.QtGui import QGuiApplication

from gfgmd.controllers import vault_ctrl
from gfgmd.services.context import AppContext
from gfgmd.controllers.vault_files_ctrl import VaultFilesController
from gfgmd.services.gfglock import GfgLock, GfgLockError, Overview
from gfgmd.utils.settings import get_default_settings, load_settings, save_settings

LOCK = GfgLock(("gfglock",), "3.2.2")
OPEN = {"open": True, "mode": "folder", "path": "C:\\Mounts\\a1\\", "drive": "", "files": 2, "size": 2048, "minutes": 60,
        "seconds_left": 3590}


def vault(vault_id: str, name: str, **more) -> dict:
    return {"name": name, "vault_id": vault_id, "folder": f"C:/{name}", "open": False, "found": True,
            "takes_locked_files": True, **more}


class Lock:
    """gfgLock's command line: answers `vault list` and notes what else is asked, with its secrets."""

    def __init__(self) -> None:
        self.vaults = [vault("a1", "Personal"), vault("b2", "Private", takes_locked_files=False)]
        self.more: dict = {}  # of the overview: notices, window, can_mount
        self.asked: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
        self.answers: dict[str, dict] = {}

    def overview(self, _lock) -> Overview:
        return Overview([dict(v) for v in self.vaults], **self.more)

    def run(self, _lock, *arguments, secrets=(), timeout=0) -> dict:
        self.asked.append((arguments, tuple(secrets)))
        if "wrong" in secrets:
            return {"ok": False, "message": "Wrong password."}
        return {"ok": True, "vault_id": "a1", "name": "Personal", "fingerprint": "f" * 32, **self.answers.get(arguments[0], {})}


def wait_for(qapp, condition, timeout: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def lock(monkeypatch) -> Lock:
    stand_in = Lock()
    monkeypatch.setattr(vault_ctrl.gfglock, "find", lambda again=False: LOCK)
    monkeypatch.setattr(vault_ctrl.gfglock, "overview", stand_in.overview)
    monkeypatch.setattr(vault_ctrl.gfglock, "run", stand_in.run)
    return stand_in


@pytest.fixture
def controller(qapp, lock):
    save_settings(get_default_settings())
    ctrl = vault_ctrl.VaultController()
    ctrl.said = []  # type: ignore[attr-defined]
    ctrl.notice.connect(ctrl.said.append)  # type: ignore[attr-defined]
    ctrl.refresh()
    assert wait_for(qapp, lambda: ctrl.state == "ready")
    yield ctrl
    ctrl.shutdown()


def settled(qapp, controller) -> bool:
    return wait_for(qapp, lambda: not controller.busyVaults and not controller.busy and not controller.creating)


def test_every_vault_is_listed_with_its_state(qapp, controller, lock) -> None:
    lock.vaults = [vault("a1", "Personal", **OPEN), vault("b2", "Private", takes_locked_files=False, waiting_files=2),
                   vault("c3", "Lost", found=False)]
    controller.refresh()
    assert settled(qapp, controller)
    rows = {row["name"]: row for row in controller.vaults}
    assert [row["state"] for row in rows.values()] == ["open", "locked", "missing"]
    assert rows["Personal"]["detail"].startswith("2 files  •  2") and rows["Personal"]["locksIn"] == "Locks in 59 min"
    assert rows["Personal"]["extendText"] == "Extend by 1 hour" and not rows["Personal"]["needsPassword"]
    assert rows["Private"]["sealed"] and rows["Private"]["detail"] == "2 new files waiting for the next unlock"
    assert rows["Lost"]["detail"] == "Folder missing"
    assert [row["entry"]["name"] for row in controller.model.rows()] == ["Personal", "Private", "Lost"]


def test_a_vault_made_here_takes_files_while_locked_and_opens(qapp, controller, lock) -> None:
    lock.answers["create"] = {"vault_id": "n1", "recovery_key": "AAAA-BBBB"}
    keys = []
    controller.keyShown.connect(lambda *key: keys.append(key))
    controller.createVault("-Clips", "", "secret", True)
    assert wait_for(qapp, lambda: len(lock.asked) == 2) and settled(qapp, controller)
    assert lock.asked[0] == (("create", "--takes-locked-files", "--", "-Clips"), ("secret",))
    assert lock.asked[1][0][:2] == ("unlock", "n1") and lock.asked[1][1] == ("secret",)
    assert keys == [("n1", "-Clips", "AAAA-BBBB")]


def test_a_vault_that_cant_be_made_says_why(qapp, controller, lock) -> None:
    failed = []
    controller.createFailed.connect(failed.append)
    controller.createVault("Clips", "D:/Vaults/Vault 1", "wrong", False)
    assert wait_for(qapp, lambda: failed == ["Wrong password."]) and settled(qapp, controller)
    assert lock.asked == [(("create", "--takes-locked-files", "--folder", "D:/Vaults/Vault 1", "--", "Clips"), ("wrong",))]


def test_a_sealed_vault_can_be_opened_up_for_downloads_but_never_sealed_here(qapp, controller, lock) -> None:
    controller.acceptFiles("b2")
    assert settled(qapp, controller)
    assert lock.asked == [(("set", "b2", "--takes-locked-files", "on"), ())]
    assert not any("seal" in name.lower() for name in dir(controller))


@pytest.mark.parametrize(("act", "command", "secrets"), [
    (lambda c: c.lock("a1"), ("lock", "a1"), ()),
    (lambda c: c.lockNow("a1"), ("lock", "a1", "--force"), ()),
    (lambda c: c.extend("a1"), ("keep-open", "a1"), ()),
    (lambda c: c.setAutoLock("a1", -1), ("set", "a1", "--auto-lock", "default"), ()),
    (lambda c: c.setAutoLock("a1", 15), ("set", "a1", "--auto-lock", "15"), ()),
    (lambda c: c.setShowDrive("a1", True), ("set", "a1", "--show-drive", "on"), ()),
    (lambda c: c.setCloseFiles("a1", False), ("set", "a1", "--close-files", "off"), ()),
    (lambda c: c.changePassword("a1", "old", "new"), ("password", "a1"), ("old", "new")),
    (lambda c: c.removeFromList("a1"), ("unregister", "a1"), ()),
    (lambda c: c.deleteVault("a1"), ("delete", "a1"), ()),
])
def test_what_is_done_with_a_vault_goes_through_the_command_line(qapp, controller, lock, act, command, secrets) -> None:
    act(controller)
    assert controller.busyVaults == ["a1"] and controller.vaults[0]["state"] == "busy"
    assert settled(qapp, controller) and lock.asked == [(command, secrets)]


def test_recovering_shows_the_new_key_and_opens_the_vault(qapp, controller, lock) -> None:
    lock.answers["recover"] = {"recovery_key": "NEW-KEY"}
    keys, done, opening = [], [], []
    controller.keyShown.connect(lambda *key: keys.append(key))
    controller.done.connect(done.append)
    controller.opening.connect(opening.append)
    controller.recover("a1", "OLD-KEY", "fresh")
    assert wait_for(qapp, lambda: len(lock.asked) == 2) and settled(qapp, controller)
    assert lock.asked[0] == (("recover", "a1"), ("OLD-KEY", "fresh")) and lock.asked[1][1] == ("fresh",)
    assert keys == [("a1", "Personal", "NEW-KEY")] and done == ["a1"] and opening == ["a1"]


def test_a_vault_about_to_lock_warns_once_unless_gfglocks_window_does(qapp, controller, lock) -> None:
    warned = []
    controller.lockWarning.connect(lambda *warning: warned.append(warning))
    lock.vaults = [vault("a1", "Personal", **OPEN | {"seconds_left": 90})]
    lock.more = {"window": True}
    controller.refresh()
    assert settled(qapp, controller) and warned == []
    lock.more = {}
    controller.refresh()
    assert settled(qapp, controller)
    controller.refresh()
    assert settled(qapp, controller)
    assert [(w[0], w[1], w[3]) for w in warned] == [("a1", "Personal", "Extend by 1 hour")]
    lock.vaults = [vault("a1", "Personal", **OPEN)]  # extended: it can warn again
    controller.refresh()
    assert settled(qapp, controller) and controller._warned == set() and controller._next_read.isActive()


def test_what_a_windowless_gfglock_has_to_say_shows_here(qapp, controller, lock) -> None:
    lock.more = {"notices": ["Personal was locked."], "can_mount": False}
    controller.refresh()
    assert settled(qapp, controller) and controller.said == ["Personal was locked."] and not controller.driverInstalled
    controller.installDriver()
    assert wait_for(qapp, lambda: not controller.driverBusy) and lock.asked == [(("winfsp", "--install"), ())]


def test_the_recovery_key_is_saved_copied_and_then_forgotten(controller, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(vault_ctrl.QStandardPaths, "writableLocation", lambda _place: str(tmp_path))
    shown = []
    monkeypatch.setattr(vault_ctrl, "select_in_folder", lambda path: shown.append(path) or True)
    controller._show_key("a1", 'My: "vault"', "AAAA-BBBB")
    first, second = controller.saveRecoveryKey("a1"), controller.saveRecoveryKey("a1")
    assert first != second and shown == [first, second]
    text = open(first, encoding="utf-8").read()
    assert "AAAA-BBBB" in text and "a1" in text
    controller.copyRecoveryKey("a1")
    copied = QGuiApplication.clipboard()
    assert copied.text() == "AAAA-BBBB" and "CanIncludeInClipboardHistory" in " ".join(copied.mimeData().formats())
    controller.shutdown()
    assert copied.text() == ""
    controller.finishRecoveryKey("a1")
    assert controller.saveRecoveryKey("a1") == ""


def test_a_chosen_vault_that_was_sealed_since_is_dropped(qapp, controller, lock) -> None:
    controller.useForDownloads("a1", "right")
    assert wait_for(qapp, lambda: load_settings()["downloads"]["vault"] == "a1") and settled(qapp, controller)
    assert controller.vaults[0]["chosen"]
    lock.vaults[0]["takes_locked_files"] = False
    controller.refresh()
    assert wait_for(qapp, lambda: load_settings()["downloads"]["vault"] == "")
    assert controller.chosenName == "" and any("sealed" in n for n in controller.said)


def test_a_chosen_vault_stays_while_its_drive_is_unplugged_or_the_list_is_behind(qapp, controller, lock) -> None:
    controller.useForDownloads("a1", "right")
    assert wait_for(qapp, lambda: load_settings()["downloads"]["vault"] == "a1") and settled(qapp, controller)
    lock.vaults[0] |= {"found": False, "takes_locked_files": False}
    controller.refresh()
    assert settled(qapp, controller) and controller.vaults[0]["state"] == "missing"
    controller._read_again = True  # something was made after this read began
    controller._read(LOCK, Overview([]), "")
    assert load_settings()["downloads"]["vault"] == "a1" and controller.said[-1].startswith("New downloads are saved into")
    assert settled(qapp, controller)


@pytest.mark.parametrize(("found", "state"), [(None, "missing"), (GfgLock(("g",), "3.2.1"), "old"), (LOCK, "ready")])
def test_the_tab_looks_again_when_gfglock_stops_answering(qapp, controller, monkeypatch, found, state) -> None:
    def gone(_lock):
        raise GfgLockError("gfgLock couldn't be started.")
    if found is not LOCK:
        monkeypatch.setattr(vault_ctrl.gfglock, "overview", gone)
    monkeypatch.setattr(vault_ctrl.gfglock, "find", lambda again=False: found)
    controller.refresh()
    assert wait_for(qapp, lambda: controller.state == state and not controller.busy)


def test_a_found_gfglock_is_not_looked_for_again(qapp, controller, monkeypatch) -> None:
    """Looking starts gfgLock's command line once per copy, which takes seconds; a refresh only reads the vaults."""
    looked = []
    monkeypatch.setattr(vault_ctrl.gfglock, "find", lambda again=False: looked.append(1) or LOCK)
    controller.refresh()
    assert wait_for(qapp, lambda: not controller.busy)
    assert looked == [] and controller.state == "ready"


def test_using_a_vault_for_downloads_needs_its_password_and_pins_its_key(qapp, controller) -> None:
    failed, done = [], []
    controller.failed.connect(lambda vault_id, message: failed.append(message))
    controller.done.connect(done.append)
    controller.useForDownloads("a1", "wrong")
    assert wait_for(qapp, lambda: failed == ["Wrong password."]) and load_settings()["downloads"]["vault"] == ""
    controller.useForDownloads("a1", "right")
    assert wait_for(qapp, lambda: done == ["a1"])
    downloads = load_settings()["downloads"]
    assert (downloads["vault"], downloads["vault_pin"], controller.chosenName) == ("a1", "f" * 32, "Personal")
    controller.stopUsingForDownloads()
    assert load_settings()["downloads"]["vault"] == "" and controller.chosenName == ""


def test_unlocking_tells_where_the_files_are_or_why_it_failed(qapp, controller, lock) -> None:
    failed, opened = [], []
    controller.failed.connect(lambda vault_id, message: failed.append(message))
    controller.unlocked.connect(lambda _vault_id, _name, path: opened.append(path))
    controller.unlock("a1", "wrong")
    assert wait_for(qapp, lambda: failed == ["Wrong password."]) and controller.busyVaults == []
    lock.answers["unlock"] = {"open": True, "mode": "folder", "path": "C:\\Mounts\\a1\\"}
    controller.unlock("a1", "right")
    assert wait_for(qapp, lambda: opened == ["C:\\Mounts\\a1\\"])


@pytest.mark.parametrize("read_first", [False, True])
def test_a_typed_password_shows_the_files_and_opens_the_drive(qapp, controller, lock, monkeypatch, tmp_path, read_first) -> None:
    """The Vaults tab's two controllers together: the drive opens once, whichever hears of the unlock first."""
    folders = []
    monkeypatch.setattr(vault_ctrl, "open_path", folders.append)
    context = AppContext(tmp_path / "app")
    files = VaultFilesController(context, controller, release_files=lambda _folder: None)
    opened = {"open": True, "mode": "drive", "path": f"{tmp_path}\\", "drive": "V:"}

    def unlock(_lock, vault_id, _password) -> dict:
        lock.vaults[0] |= opened
        if read_first:  # a read sees it open before gfgLock's answer is here
            controller._later(controller.refresh)
            time.sleep(0.4)
        return {"vault_id": vault_id, "name": "Personal", **opened}
    monkeypatch.setattr(vault_ctrl.gfglock, "unlock", unlock)
    files.open("a1")
    assert settled(qapp, controller)
    controller.unlock("a1", "right")
    assert wait_for(qapp, lambda: files.vaultId == "a1") and settled(qapp, controller)
    assert folders == ["V:\\"]
    files.shutdown()
    context.store.close()


def test_a_lock_or_unlock_shows_at_once_whatever_an_earlier_read_says(qapp, controller, lock, monkeypatch) -> None:
    """Reading the vaults again takes seconds, in which a locked one must not show as open, or the other way."""
    lock.vaults[0].update(OPEN)
    controller.refresh()
    assert settled(qapp, controller) and controller.vault("a1")["open"]
    reads = [threading.Event(), threading.Event()]
    waiting = list(reads)
    old = lock.overview(LOCK)

    def slow(_lock) -> Overview:
        answer = old if len(waiting) == 2 else lock.overview(_lock)
        waiting.pop(0).wait(10)
        return answer
    monkeypatch.setattr(vault_ctrl.gfglock, "overview", slow)
    controller.refresh()  # begun before the lock, so it still says "open"
    assert wait_for(qapp, lambda: len(waiting) == 1)
    controller.lock("a1")
    assert wait_for(qapp, lambda: not controller.busyVaults)
    assert controller.vault("a1")["state"] == "locked" and controller.vault("a1")["needsPassword"] and controller.said == []
    lock.vaults[0] = vault("a1", "Personal")
    reads[0].set()
    assert wait_for(qapp, lambda: not waiting)
    assert controller.vault("a1")["state"] == "locked"
    lock.answers["unlock"] = OPEN
    controller.unlock("a1", "secret")
    assert wait_for(qapp, lambda: not controller.busyVaults)
    row = controller.vault("a1")
    assert row["state"] == "open" and row["path"] == OPEN["path"] and row["locksIn"] == "Locks in 59 min"
    lock.vaults[0].update(OPEN)
    reads[1].set()
    monkeypatch.setattr(vault_ctrl.gfglock, "overview", lock.overview)
    assert settled(qapp, controller) and controller.vault("a1")["state"] == "open"


def test_a_vault_that_waits_for_its_files_says_so_and_a_deleted_one_goes(qapp, controller, lock, monkeypatch) -> None:
    lock.vaults[0].update(OPEN)
    controller.refresh()
    assert settled(qapp, controller)
    monkeypatch.setattr(controller, "refresh", lambda: None)
    lock.answers["lock"] = {"waiting": ["a1"]}
    controller.lock("a1")
    assert wait_for(qapp, lambda: controller.said) and controller.said == ["Personal locks once its files are closed."]
    assert controller.vault("a1")["locksIn"] == "Locks once its files are closed"
    controller.deleteVault("a1")
    assert wait_for(qapp, lambda: len(controller.said) == 2) and controller.vault("a1") is None


def test_only_a_vault_opened_with_its_password_here_may_show_things(controller, lock, qapp):
    lock.vaults = [vault("a1", "Personal", **OPEN), vault("b2", "Elsewhere", **{**OPEN, "path": ""}), vault("c3", "Shut")]
    controller.refresh()
    assert wait_for(qapp, lambda: len(controller.names()) == 3)
    assert controller.names()["b2"] == "Elsewhere" and controller.unlocked_here() == {"a1"}


def test_an_unexpected_failure_leaves_nothing_busy(qapp, controller, lock, monkeypatch) -> None:
    def breaks(*_arguments, **_more):
        raise ValueError("unexpected")
    monkeypatch.setattr(vault_ctrl.gfglock, "run", breaks)
    controller.lock("a1")
    assert settled(qapp, controller) and controller.said[-1] == "gfgLock didn't do that. Try again."
    monkeypatch.setattr(vault_ctrl.gfglock, "download_and_install", breaks)
    controller.download()
    assert wait_for(qapp, lambda: controller.state != "downloading")
    assert controller.said[-1] == "gfgLock couldn't be installed. Try again."
