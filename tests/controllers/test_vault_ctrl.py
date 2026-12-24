"""The Vault tab: whether gfgLock is there, its vaults, unlocking, and the vault downloads go into."""

import time

import pytest

from gfgmd.controllers import vault_ctrl
from gfgmd.services.gfglock import GfgLock, GfgLockError
from gfgmd.utils.settings import get_default_settings, load_settings, save_settings

LOCK = GfgLock(("gfglock",), "3.2.2", "gfgLock.exe")
VAULTS = [{"name": "Personal", "vault_id": "a1", "folder": "C:/V", "open": False, "found": True, "takes_locked_files": True},
          {"name": "Private", "vault_id": "b2", "folder": "C:/P", "open": False, "found": True, "takes_locked_files": False}]


def wait_for(qapp, condition, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


def check(lock, vault, password):
    if password != "right":
        raise GfgLockError("Wrong password.")
    return {"vault_id": "a1", "name": "Personal", "fingerprint": "f" * 32, "ok": True}


@pytest.fixture
def controller(qapp, monkeypatch):
    save_settings(get_default_settings())
    monkeypatch.setattr(vault_ctrl.gfglock, "find", lambda: LOCK)
    monkeypatch.setattr(vault_ctrl.gfglock, "vaults", lambda lock: VAULTS)
    monkeypatch.setattr(vault_ctrl.gfglock, "check", check)
    ctrl = vault_ctrl.VaultController()
    ctrl.refresh()
    assert wait_for(qapp, lambda: ctrl.state == "ready")
    return ctrl


def test_only_vaults_that_take_files_while_locked_are_listed(controller) -> None:
    assert [v["vaultId"] for v in controller.vaults] == ["a1"] and controller.sealedCount == 1


def test_a_chosen_vault_that_was_sealed_since_is_dropped(qapp, controller, monkeypatch) -> None:
    notices = []
    controller.notice.connect(notices.append)
    controller.useForDownloads("a1", "right")
    assert wait_for(qapp, lambda: load_settings()["downloads"]["vault"] == "a1" and not controller.busy)
    sealed = [dict(VAULTS[0], takes_locked_files=False), VAULTS[1]]
    monkeypatch.setattr(vault_ctrl.gfglock, "vaults", lambda lock: sealed)
    controller.refresh()
    assert wait_for(qapp, lambda: load_settings()["downloads"]["vault"] == "")
    assert controller.chosenName == "" and any("sealed" in n for n in notices)


def test_create_opens_gfglocks_dialog_and_reports_a_failure(qapp, controller, monkeypatch) -> None:
    asked, notices = [], []
    controller.notice.connect(notices.append)
    monkeypatch.setattr(vault_ctrl.gfglock, "create_window", asked.append)
    controller.createVault()
    assert wait_for(qapp, lambda: asked == [LOCK])

    def fail(lock):
        raise GfgLockError("gfgLock couldn't open its Create a vault dialog.")
    monkeypatch.setattr(vault_ctrl.gfglock, "create_window", fail)
    controller.createVault()
    assert wait_for(qapp, lambda: notices == ["gfgLock couldn't open its Create a vault dialog."])


@pytest.mark.parametrize(("found", "state"), [(None, "missing"), (GfgLock(("g",), "3.2.1", ""), "old"), (LOCK, "ready")])
def test_the_tab_looks_again_when_gfglock_stops_answering(qapp, controller, monkeypatch, found, state) -> None:
    def gone(lock):
        raise GfgLockError("gfgLock couldn't be started.")
    monkeypatch.setattr(vault_ctrl.gfglock, "vaults", gone if found is not LOCK else (lambda lock: VAULTS))
    monkeypatch.setattr(vault_ctrl.gfglock, "find", lambda: found)
    controller.refresh()
    assert wait_for(qapp, lambda: controller.state == state and not controller.busy)


def test_a_found_gfglock_is_not_looked_for_again(qapp, controller, monkeypatch) -> None:
    """Looking starts gfgLock's command line once per copy, which takes seconds; a refresh only reads the vaults."""
    looked = []
    monkeypatch.setattr(vault_ctrl.gfglock, "find", lambda: looked.append(1) or LOCK)
    controller.refresh()
    assert wait_for(qapp, lambda: not controller.busy)
    assert looked == [] and controller.state == "ready"


def test_using_a_vault_for_downloads_needs_its_password_and_pins_its_key(qapp, controller) -> None:
    failed, done = [], []
    controller.failed.connect(lambda vault_id, message: failed.append(message))
    controller.done.connect(lambda vault_id, message: done.append(message))
    controller.useForDownloads("a1", "wrong")
    assert wait_for(qapp, lambda: failed) and failed == ["Wrong password."]
    assert load_settings()["downloads"]["vault"] == ""
    controller.useForDownloads("a1", "right")
    assert wait_for(qapp, lambda: done)
    downloads = load_settings()["downloads"]
    assert (downloads["vault"], downloads["vault_pin"], controller.chosenName) == ("a1", "f" * 32, "Personal")
    controller.stopUsingForDownloads()
    assert load_settings()["downloads"]["vault"] == "" and controller.chosenName == ""


def test_unlock_goes_through_gfglock_without_its_window_and_reports_failures(qapp, controller, monkeypatch) -> None:
    answers = iter([GfgLockError("Wrong password."), {"ok": True, "name": "Personal", "drive": "V:"}])

    def unlock(lock, vault, password):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(vault_ctrl.gfglock, "unlock", unlock)
    failed, done = [], []
    controller.failed.connect(lambda vault_id, message: failed.append(message))
    controller.done.connect(lambda vault_id, message: done.append(message))
    controller.unlock("a1", "nope")
    assert wait_for(qapp, lambda: failed) and failed == ["Wrong password."] and controller.busyVault == ""
    controller.unlock("a1", "right")
    assert wait_for(qapp, lambda: done) and done == ["Personal is open as V:."]
