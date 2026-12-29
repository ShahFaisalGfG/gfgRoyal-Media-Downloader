# vault_ctrl.py - the Vaults tab: gfgLock's vaults, getting gfgLock, and saving downloads into a vault
#
# Vaults belong to gfgLock (services/gfglock.py), and everything here goes through its command line, never
# its window: making, unlocking, locking, and changing vaults, and picking the one new downloads are sealed
# into (Preferences' downloads.vault), after checking its password and pinning the key that password opened.
# Passwords go to gfgLock on stdin and are never kept. A vault made here always takes files while locked, as
# downloads need, and only gfgLock's own window can seal it again. An open vault is held by a gfgLock
# without a window, which locks it on its own and once this app ends; its warnings show here. Without
# gfgLock, one Download gets the kind matching this copy of the app and installs it without further
# questions. Everything that runs gfgLock runs off the GUI thread.

from __future__ import annotations

import os
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QStandardPaths, QTimer, QUrl, Signal, Slot

from gfgmd.config.defaults import GfgLockInfo
from gfgmd.controllers.app_ctrl import open_path, select_in_folder
from gfgmd.core import passwords
from gfgmd.models.list_model import DictListModel
from gfgmd.services import gfglock, update_install
from gfgmd.services.update_install import DownloadCancel
from gfgmd.system import SYSTEM_NAME, TRASH, desktop
from gfgmd.utils.format import format_bytes
from gfgmd.utils.helpers import DOT
from gfgmd.utils.logging import write_log
from gfgmd.utils.secret_clipboard import SecretClipboard
from gfgmd.utils.settings import load_settings, save_settings

# gfgLock's own choices (its config/defaults.py AUTO_LOCK_CHOICES); 0 is never, and -1 its Preferences'.
AUTO_LOCK_CHOICES = (5, 15, 30, 60, 120, 0)
AS_PREFERENCES = -1
# How long before a vault locks itself its warning shows.
_UNEXPECTED = "gfgLock didn't do that. Try again."
WARN_S = 120
_COUNT_EVERY_MS = 30_000
# What gfgLock tells of an open vault, as in `vault list`.
_OPEN_STATE = ("mode", "path", "drive", "files", "size", "minutes", "seconds_left", "locking")

_RECOVERY_TEXT = """gfgLock recovery key

Vault: {name}
Vault id: {vault_id}
Saved: {saved}

Recovery key:
{key}

If you forget this vault's password, open gfgLock or gfgRoyal Media Downloader, choose the vault's
More actions > Recover access, and type the key above. You then choose a new password.

Anyone who has this key can open the vault. Keep a copy off this PC: print it, or move it to a USB
drive or a password manager, and delete this file once it is safe elsewhere.
"""


def local_path(url_or_path: str) -> str:
    """A folder picker's answer as a path."""
    url = QUrl(url_or_path)
    return os.path.normpath(url.toLocalFile() if url.isLocalFile() else url_or_path)


def duration(seconds: float) -> str:
    """A time left in words: "1 h 59 min", "59 min", "less than a minute"."""
    minutes = max(0, int(seconds // 60))
    if minutes >= 60:
        return f"{minutes // 60} h {minutes % 60} min" if minutes % 60 else f"{minutes // 60} h"
    return f"{minutes} min" if minutes else "less than a minute"


def extend_text(minutes: int) -> str:
    """What adding one more auto-lock period is called: "Extend by 1 hour", "Extend by 15 minutes"."""
    if minutes % 60 == 0 and minutes >= 60:
        return "Extend by 1 hour" if minutes == 60 else f"Extend by {minutes // 60} hours"
    return f"Extend by {minutes} minutes"


def _safe_name(name: str) -> str:
    return "".join(c for c in name.strip() if c not in '<>:"/\\|?*' and ord(c) >= 32).strip(" .")


class VaultController(QObject):
    """The Vaults tab's state and actions."""

    changed = Signal()
    refreshed = Signal()  # the vaults are as gfgLock has them now
    choiceChanged = Signal()  # another vault, or none, takes new downloads
    notice = Signal(str)
    # A password dialog waits on these: done(vaultId) closes it; failed(vaultId, message) shows why.
    done = Signal(str)
    failed = Signal(str, str)
    keyShown = Signal(str, str, str)  # vault id, name, and a recovery key gfgLock tells only now
    createFailed = Signal(str)
    unlocked = Signal(str, str, str)  # vault id, name, and the folder its files are in (gfglock.files_of)
    opening = Signal(str)  # a vault made or recovered here is being unlocked, for its files to show
    locking = Signal(str)  # a vault is about to lock: its files must be let go of
    lockWarning = Signal(str, str, int, str)  # vault id, name, seconds left, what extending it is called
    _done = Signal(object)  # a callable to run on the GUI thread

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._done.connect(lambda work: work())
        self._lock: gfglock.GfgLock | None = None
        self._state = "checking"
        self._overview = gfglock.Overview()
        self._rows: list[dict[str, Any]] = []
        self._model = DictListModel(("vaultId", "entry"), "vaultId", self)
        self._read_at = 0.0  # when the overview was read, for the time each vault has left
        self._progress = 0.0
        self._cancel: DownloadCancel | None = None
        self._reading = False
        self._read_again = False
        self._outdated = False  # the read under way began before a vault was locked, unlocked, or removed
        self._working: set[str] = set()
        self._creating = False
        self._driver_busy = False
        self._warned: set[str] = set()
        self._clipboard = SecretClipboard(self)
        self._pending_key: dict[str, tuple[str, str]] = {}  # vault id -> its name and the key shown
        self._counting = QTimer(self)
        self._counting.setInterval(_COUNT_EVERY_MS)
        self._counting.timeout.connect(self._tell)
        self._next_read = QTimer(self)
        self._next_read.setSingleShot(True)
        self._next_read.timeout.connect(self.refresh)

    def _tell(self) -> None:
        """Something changed: bring the vaults' rows up to date, and say so."""
        self._make_rows()
        self._model.sync([{"vaultId": row["vaultId"], "entry": row} for row in self._rows])
        self.changed.emit()

    def _make_rows(self) -> None:
        chosen = self._chosen()
        self._rows = [self._row(vault, chosen) for vault in self._overview.vaults]

    def _later(self, work: Callable[[], None]) -> None:
        self._done.emit(work)

    def _thread(self, name: str, work: Callable[[], None]) -> None:
        threading.Thread(target=work, name=name, daemon=True).start()

    # ── State ─────────────────────────────────────────────────────────

    @Property(str, notify=changed)
    def state(self) -> str:
        """checking, missing (no gfgLock), old (older than vaults), ready, or downloading."""
        return self._state

    @Property(str, notify=changed)
    def version(self) -> str:
        return self._lock.version if self._lock else ""

    @Property(str, constant=True)
    def minVersion(self) -> str:
        return GfgLockInfo.MIN_VERSION

    @Property(float, notify=changed)
    def progress(self) -> float:
        return self._progress

    @Property(bool, notify=changed)
    def busy(self) -> bool:
        return self._reading

    @Property(str, constant=True)
    def driverName(self) -> str:
        """What gfgLock opens vaults through."""
        return gfglock.DRIVER

    @Property(bool, notify=changed)
    def driverInstalled(self) -> bool:
        """What vaults open through is there; without it this app can't read a vault's files."""
        return self._overview.can_mount

    @Property(bool, notify=changed)
    def driverBusy(self) -> bool:
        return self._driver_busy

    @Property(list, constant=True)
    def autoLockOptions(self) -> list[dict[str, Any]]:
        return [{"label": f"After {m} minutes" if m else "Never", "code": m} for m in AUTO_LOCK_CHOICES]

    @Property(list, notify=changed)
    def vaults(self) -> list[dict[str, Any]]:
        """Every vault in gfgLock, in its order."""
        return self._rows

    @Property(QObject, constant=True)
    def model(self) -> DictListModel:
        """The same vaults for a list, whose cards stay while one of them changes ("entry" is its map)."""
        return self._model

    def _row(self, vault: dict[str, Any], chosen: str) -> dict[str, Any]:
        vault_id, problem, is_open = str(vault.get("vault_id") or ""), gfglock.problem_of(vault), bool(vault.get("open"))
        left = self._seconds_left(vault)
        waiting = int(vault.get("waiting_files") or 0)
        detail = "Locked"
        if problem:
            detail = problem
        elif is_open:
            files = int(vault.get("files") or 0)
            detail = f"{files} file{'s' if files != 1 else ''}{DOT}{format_bytes(int(vault.get('size') or 0))}"
        elif waiting:
            detail = f"{waiting} new file{'s' if waiting != 1 else ''} waiting for the next unlock"
        return {
            "vaultId": vault_id, "name": str(vault.get("name") or ""), "folder": str(vault.get("folder") or ""),
            "state": "missing" if problem else "busy" if vault_id in self._working else "open" if is_open else "locked",
            "open": is_open, "problem": problem, "detail": detail,
            "locksIn": "" if not is_open else "Locks once its files are closed" if vault.get("locking")
            else f"Locks in {duration(left)}" if left is not None else "",
            "extendText": extend_text(int(vault.get("minutes") or 0)) if is_open and left is not None else "",
            "letter": str(vault.get("drive") or "").rstrip(":"), "path": gfglock.files_of(vault),
            "needsPassword": gfglock.needs_password(vault), "sealed": not vault.get("takes_locked_files"),
            "chosen": bool(chosen) and vault_id == chosen, "showDrive": bool(vault.get("show_drive")),
            "closeFiles": bool(vault.get("close_files")),
            "ownMinutes": int(vault.get("auto_lock_minutes", AS_PREFERENCES)), "canDelete": not problem,
        }

    def _seconds_left(self, vault: dict[str, Any]) -> float | None:
        """How long an open vault has until it locks itself, as gfgLock last told; None for never."""
        left = vault.get("seconds_left") if vault.get("open") else None
        return None if left is None else max(0.0, float(left) - (time.monotonic() - self._read_at))

    def vault(self, vault_id: str) -> dict[str, Any] | None:
        """One of the vaults, or None."""
        return next((vault for vault in self._rows if vault["vaultId"] == vault_id), None)

    def names(self) -> dict[str, str]:
        """What each vault is called, by its id."""
        return {vault["vaultId"]: vault["name"] for vault in self._rows}

    def unlocked_here(self) -> set[str]:
        """The vaults this app may show things of: open, with their password given here where that is needed."""
        return {vault["vaultId"] for vault in self._rows if vault["open"] and not vault["problem"] and not vault["needsPassword"]}

    def share(self, vault_id: str, item: str) -> str:
        """Let other programs open one of an open vault's files; where it is. For a worker thread."""
        if self._lock is None:
            raise gfglock.GfgLockError("gfgLock couldn't be found.")
        return gfglock.share(self._lock, vault_id, item)

    @Property(str, notify=changed)
    def chosenName(self) -> str:
        """The vault new downloads go into ("" when they stay in the download folders)."""
        downloads = load_settings().get("downloads", {})
        return str(downloads.get("vault_name") or "") if downloads.get("vault") else ""

    def _chosen(self) -> str:
        return str(load_settings().get("downloads", {}).get("vault") or "")

    # ── Finding gfgLock and its vaults ────────────────────────────────

    @Slot()
    def refresh(self) -> None:
        """Read gfgLock's vaults again. gfgLock is looked for only when none was found yet (the app
        starts that once its window shows) or the one found stops answering: starting its command
        line once per candidate takes seconds."""
        if self._reading:
            self._read_again = True  # something may have changed after this read began
            return
        self._reading = True
        self._tell()
        known = self._lock if self._state == "ready" else None

        def work() -> None:
            lock, overview, error = known, gfglock.Overview(), ""
            if lock is not None:
                try:
                    overview = gfglock.overview(lock)
                except gfglock.GfgLockError:
                    lock = None  # moved, removed, or replaced: look again
            if lock is None:
                lock, overview, error = self._find()
            self._later(lambda: self._read(lock, overview, error))
        self._thread("gfglock-find", work)

    def _read(self, lock: gfglock.GfgLock | None, overview: gfglock.Overview, error: str) -> None:
        self._lock = lock
        if not self._outdated or lock is None or error:
            self._overview = overview
            self._read_at = time.monotonic()
        self._outdated = False
        self._state = "missing" if lock is None else "old" if not lock.new_enough else "ready"
        self._reading = False
        for message in [error] if error else overview.notices:
            self.notice.emit(message)
        if self._state == "ready" and not error and not self._read_again:  # else a vault made since isn't in it
            self._drop_unusable_choice()
        self._watch()
        self._tell()
        if self._read_again:
            self._read_again = False
            self.refresh()
        else:
            self.refreshed.emit()

    def _learn(self, vault_id: str, state: dict[str, Any] | None) -> None:
        """Show what gfgLock just did with a vault (None: it is gone) at once: reading the vaults again takes
        seconds, in which a vault that was just locked would still show as open."""
        self._outdated = self._reading
        self._overview = replace(self._overview, vaults=[
            {**vault, **(state or {})} if vault.get("vault_id") == vault_id else vault
            for vault in self._overview.vaults if state is not None or vault.get("vault_id") != vault_id])
        self._make_rows()  # what is told next may ask for this vault, as for its drive

    def _learn_open(self, vault_id: str, state: dict[str, Any]) -> None:
        """A vault was unlocked; `state` is gfgLock's answer."""
        known = {key: state[key] for key in _OPEN_STATE if key in state}
        if known.get("seconds_left") is not None:
            known["seconds_left"] += time.monotonic() - self._read_at  # the rows count from the last read
        self._learn(vault_id, {**known, "open": True, "waiting_files": 0})

    @staticmethod
    def _find() -> tuple[gfglock.GfgLock | None, gfglock.Overview, str]:
        """Look for gfgLock and read its vaults: (gfgLock or None, its vaults, why they couldn't be read)."""
        nothing, error = gfglock.Overview(), ""
        lock: gfglock.GfgLock | None = None
        for again in (False, True):  # a second time without the remembered versions
            try:
                lock = gfglock.find(again)
            except (OSError, ValueError) as failure:  # a registry entry or version that can't be read
                write_log(f"Looking for gfgLock failed: {failure}", "critical")
                return None, nothing, ""
            if lock is None or not lock.new_enough:
                return lock, nothing, ""
            try:
                return lock, gfglock.overview(lock), ""
            except gfglock.GfgLockError as failure:
                error = str(failure)
        return lock, nothing, error

    def _watch(self) -> None:
        """Count down to the auto-locks, and warn before each unless gfgLock's own window does. Using a
        vault puts its auto-lock off, so gfgLock is asked again before a warning and once one is due."""
        left = {str(v.get("vault_id")): (v, seconds) for v in self._overview.vaults
                if (seconds := self._seconds_left(v)) is not None and not v.get("locking")}
        self._warned &= {vault_id for vault_id, (_vault, seconds) in left.items() if seconds <= WARN_S}
        for vault_id, (vault, seconds) in left.items():
            if seconds <= WARN_S and vault_id not in self._warned and not self._overview.window:
                self._warned.add(vault_id)
                self.lockWarning.emit(vault_id, str(vault.get("name") or ""), int(seconds),
                                      extend_text(int(vault.get("minutes") or 0)))
        if not left:
            self._counting.stop()
            self._next_read.stop()
            return
        self._counting.start()
        waits = [seconds - WARN_S if seconds > WARN_S else seconds + 2 for _vault, seconds in left.values()]
        self._next_read.start(int(max(5.0, min(waits)) * 1000))

    # ── Getting gfgLock ───────────────────────────────────────────────

    @Slot()
    def download(self) -> None:
        """Download and install the matching gfgLock; no further clicks."""
        if self._state == "downloading":
            return
        self._state = "downloading"
        self._progress = 0.0
        self._cancel = DownloadCancel()
        self._tell()
        cancel = self._cancel

        def progress(done: int, total: int) -> None:
            fraction = done / total if total else 0.0
            self._later(lambda: self._set_progress(fraction))

        def work() -> None:
            try:
                lock = gfglock.download_and_install(progress, cancel)
                message = f"gfgLock {lock.version} is ready."
            except gfglock.GfgLockError as error:
                message = str(error)
            except update_install.UpdateCancelled:
                message = "The gfgLock download was cancelled."
            except Exception as error:  # noqa: BLE001 - whatever it is, the tab must not stay at "downloading"
                write_log(f"Getting gfgLock failed: {error}\n{traceback.format_exc()}", "critical")
                message = "gfgLock couldn't be installed. Try again."

            def finish() -> None:
                self._cancel = None
                self.notice.emit(message)
                self._state = "checking"
                self._tell()
                self.refresh()
            self._later(finish)
        self._thread("gfglock-download", work)

    def _set_progress(self, fraction: float) -> None:
        self._progress = fraction
        self._tell()

    @Slot()
    def cancelDownload(self) -> None:
        if self._cancel is not None:
            self._cancel.cancel()

    @Slot()
    def installDriver(self) -> None:
        """Have gfgLock get WinFsp from its publisher and install it."""
        lock = self._lock
        if lock is None or self._driver_busy:
            return
        self._driver_busy = True
        self._tell()

        def work() -> None:
            try:
                gfglock.ask(lock, "winfsp", "--install", timeout=900)
                message = f"{gfglock.DRIVER} is installed."
            except gfglock.GfgLockError as error:
                message = str(error)

            def finish() -> None:
                self._driver_busy = False
                self.notice.emit(message)
                self.refresh()
            self._later(finish)
        self._thread("driver-install", work)

    # ── Asking gfgLock for something ──────────────────────────────────

    def _act(self, vault_id: str, work: Callable[[gfglock.GfgLock], dict[str, Any]],
             then: Callable[[dict[str, Any]], None], typed: bool = False) -> None:
        """Run `work` off this thread while the vault shows as busy, then `then` with gfgLock's answer. Why
        it failed goes to the dialog that asked for a password (`typed`), or in a notice."""
        lock = self._lock
        if lock is None or vault_id in self._working:
            return
        self._working.add(vault_id)
        self._tell()

        def end(finish: Callable[[], None]) -> None:
            self._working.discard(vault_id)
            finish()
            self._tell()
            self.refresh()

        def body() -> None:
            try:
                answer = work(lock)
            except gfglock.GfgLockError as error:
                message = str(error)
                self._later(lambda: end(lambda: self.failed.emit(vault_id, message) if typed else self.notice.emit(message)))
                return
            except Exception:  # noqa: BLE001 - whatever it is, the vault must not stay busy
                write_log(f"Asking gfgLock failed: {traceback.format_exc()}", "critical")
                self._later(lambda: end(lambda: self.failed.emit(vault_id, _UNEXPECTED) if typed else self.notice.emit(_UNEXPECTED)))
                return
            self._later(lambda: end(lambda: then(answer)))
        self._thread("gfglock-vault", body)

    @Property(list, notify=changed)
    def busyVaults(self) -> list[str]:
        """The vaults something is being done with."""
        return sorted(self._working)

    def _name(self, vault_id: str) -> str:
        return next((str(v.get("name")) for v in self._overview.vaults if v.get("vault_id") == vault_id), "") or "The vault"

    # ── Creating and adding ───────────────────────────────────────────

    @Slot(str, str, bool, result=str)
    def passwordBlocker(self, password: str, confirm: str, confirm_finished: bool) -> str:
        """What is still wrong with a new vault password, or "" (gfgLock's rules)."""
        return passwords.blocker("encrypt", password, confirm, confirm_finished)

    @Slot(str, str, bool, result=bool)
    def passwordMismatch(self, password: str, confirm: str, confirm_finished: bool) -> bool:
        return passwords.mismatch(password, confirm, confirm_finished)

    @Slot(str, result=str)
    def folderInside(self, parent: str) -> str:
        """A new vault's folder in the chosen folder: its first free "Vault N"."""
        number, folder = 1, Path(local_path(parent))
        while (folder / f"Vault {number}").exists():
            number += 1
        return str(folder / f"Vault {number}")

    @Property(bool, notify=changed)
    def creating(self) -> bool:
        return self._creating

    @Slot(str, str, str, bool)
    def createVault(self, name: str, folder: str, password: str, use_for_downloads: bool) -> None:
        """Make a vault ("" is gfgLock's own place for them), show its recovery key, and open it."""
        lock = self._lock
        if lock is None or self._creating:
            return
        self._creating = True
        self._tell()

        def ended(finish: Callable[[], None]) -> None:
            self._creating = False
            finish()
            self.refresh()

        def work() -> None:
            try:
                made = gfglock.create(lock, name, password, folder)
            except gfglock.GfgLockError as error:
                message = str(error)
                self._later(lambda: ended(lambda: self.createFailed.emit(message)))
                return

            def finish() -> None:
                vault_id = str(made.get("vault_id") or "")
                if use_for_downloads:
                    self._save_choice(vault_id, name, str(made.get("fingerprint") or ""))
                self._show_key(vault_id, name, str(made.get("recovery_key") or ""))
                self._open_quietly(vault_id, password)
            self._later(lambda: ended(finish))
        self._thread("gfglock-create", work)

    def _open_quietly(self, vault_id: str, password: str) -> None:
        """Unlock a vault whose password was just set, so it needn't be typed again."""
        if self._overview.can_mount:
            self.opening.emit(vault_id)
            self._act(vault_id, lambda lock: gfglock.unlock(lock, vault_id, password),
                      lambda state: self._learn_open(vault_id, state))

    @Slot(str)
    def addExisting(self, folder: str) -> None:
        """Put a vault folder made here or on another PC on gfgLock's list."""
        path = local_path(folder)
        self._act(path, lambda lock: gfglock.ask(lock, "register", "--", path),
                  lambda answer: self.notice.emit(f"{answer.get('name')} is in the list."))

    # ── The recovery key ──────────────────────────────────────────────

    def _show_key(self, vault_id: str, name: str, key: str) -> None:
        self._pending_key[vault_id] = (name, key)
        self.keyShown.emit(vault_id, name, key)

    @Slot(str, result=str)
    def saveRecoveryKey(self, vault_id: str) -> str:
        """Write the recovery key into Documents and show it in the file manager; returns the file's path."""
        name, key = self._pending_key.get(vault_id, ("", ""))
        if not key:
            return ""
        today = date.today().isoformat()
        documents = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))
        stem = f"gfgLock recovery key - {_safe_name(name) or 'vault'} - {today}"
        target, number = documents / f"{stem}.txt", 2
        while target.exists():
            target, number = documents / f"{stem} ({number}).txt", number + 1
        try:
            target.write_text(_RECOVERY_TEXT.format(name=name, vault_id=vault_id, key=key, saved=today), encoding="utf-8")
        except OSError as error:
            write_log(f"Saving a recovery key failed: {error.strerror}", "critical")  # its path names the vault
            self.notice.emit("The recovery key couldn't be saved in Documents. Copy it, or print it, instead.")
            return ""
        select_in_folder(str(target))
        return str(target)

    @Slot(str)
    def printRecoveryKey(self, vault_id: str) -> None:
        """Print the saved key file."""
        path = self.saveRecoveryKey(vault_id)
        if path:
            try:
                desktop.print_file(path)
            except OSError:
                self.notice.emit(f"Printing needs a printer set up in {SYSTEM_NAME}. The key is saved in Documents.")

    @Slot(str)
    def copyRecoveryKey(self, vault_id: str) -> None:
        key = self._pending_key.get(vault_id, ("", ""))[1]
        if key:
            self._clipboard.copy(key)
            self.notice.emit("Recovery key copied. It leaves the clipboard in 2 minutes.")

    @Slot(str)
    def finishRecoveryKey(self, vault_id: str) -> None:
        """The user saved the key: forget it here."""
        self._pending_key.pop(vault_id, None)

    @Slot(str, result=bool)
    def documentsSynced(self, _vault_id: str) -> bool:
        """True when Documents sits in a OneDrive folder, so a saved key syncs too."""
        documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        return "onedrive" in documents.casefold()

    # ── Unlocking and locking ─────────────────────────────────────────

    @Slot(str, str)
    def unlock(self, vault_id: str, password: str) -> None:
        """Unlock a vault with the password typed here; gfgLock holds it open without a window."""
        def opened(state: dict[str, Any]) -> None:
            self._learn_open(vault_id, state)
            self.done.emit(vault_id)
            self.unlocked.emit(vault_id, str(state.get("name") or self._name(vault_id)), gfglock.files_of(state))
        self._act(vault_id, lambda lock: gfglock.unlock(lock, vault_id, password), opened, typed=True)

    @Slot(str, str, str)
    def recover(self, vault_id: str, recovery_key: str, password: str) -> None:
        """Set a new password with the recovery key; gfgLock replaces that key, so the new one shows."""
        def recovered(answer: dict[str, Any]) -> None:
            self.done.emit(vault_id)
            self._show_key(vault_id, str(answer.get("name") or self._name(vault_id)), str(answer.get("recovery_key") or ""))
            self._open_quietly(vault_id, password)
        self._act(vault_id, lambda lock: gfglock.ask(lock, "recover", vault_id, secrets=(recovery_key, password)),
                  recovered, typed=True)

    @Slot(str, str, str)
    def changePassword(self, vault_id: str, current: str, new: str) -> None:
        def changed(_answer: dict[str, Any]) -> None:
            self.done.emit(vault_id)
            self.notice.emit(f"{self._name(vault_id)}'s password changed.")
        self._act(vault_id, lambda lock: gfglock.ask(lock, "password", vault_id, secrets=(current, new)), changed, typed=True)

    @Slot(str)
    def lock(self, vault_id: str) -> None:
        """Lock a vault; it waits for files other programs are writing."""
        self._lock_vault(vault_id)

    @Slot(str)
    def lockNow(self, vault_id: str) -> None:
        """Lock a vault, whatever is open from it."""
        self._lock_vault(vault_id, "--force")

    @Slot()
    def lockAll(self) -> None:
        for vault in self._rows:
            if vault["state"] == "open":
                self._lock_vault(vault["vaultId"])

    def _lock_vault(self, vault_id: str, *options: str) -> None:
        self.locking.emit(vault_id)
        name = self._name(vault_id)

        def told(answer: dict[str, Any]) -> None:
            if answer.get("waiting"):
                self._learn(vault_id, {"locking": True})
                self.notice.emit(f"{name} locks once its files are closed.")
            else:  # its card says so
                self._learn(vault_id, {"open": False, "path": "", "drive": ""})
        self._act(vault_id, lambda lock: gfglock.ask(lock, "lock", vault_id, *options), told)

    @Slot(str)
    def extend(self, vault_id: str) -> None:
        """Give an open vault one more auto-lock period."""
        self._act(vault_id, lambda lock: gfglock.ask(lock, "keep-open", vault_id), lambda _answer: None)

    # ── A vault's settings ────────────────────────────────────────────

    def _set(self, vault_id: str, option: str, value: str, message: str = "") -> None:
        self._act(vault_id, lambda lock: gfglock.ask(lock, "set", vault_id, option, value),
                  lambda _answer: self.notice.emit(message) if message else None)

    @Slot(str, int)
    def setAutoLock(self, vault_id: str, minutes: int) -> None:
        """This vault's own auto-lock (-1 follows gfgLock's Preferences)."""
        self._set(vault_id, "--auto-lock", "default" if minutes == AS_PREFERENCES else str(minutes))

    @Slot(str, bool)
    def setShowDrive(self, vault_id: str, on: bool) -> None:
        self._set(vault_id, "--show-drive", "on" if on else "off")

    @Slot(str, bool)
    def setCloseFiles(self, vault_id: str, on: bool) -> None:
        self._set(vault_id, "--close-files", "on" if on else "off")

    @Slot(str)
    def acceptFiles(self, vault_id: str) -> None:
        """Let a sealed vault take downloads while locked. Sealing one is for gfgLock's own window."""
        self._set(vault_id, "--takes-locked-files", "on", f"{self._name(vault_id)} now accepts files while locked.")

    @Slot(str)
    def removeFromList(self, vault_id: str) -> None:
        """Lock a vault and take it off gfgLock's list; its folder stays."""
        self._take_away(vault_id, "unregister", "is off the list. Its folder is untouched.")

    @Slot(str)
    def deleteVault(self, vault_id: str) -> None:
        """Lock a vault and move its encrypted folder to the trash."""
        self._take_away(vault_id, "delete", f"is in the {TRASH}.")

    def _take_away(self, vault_id: str, action: str, outcome: str) -> None:
        self.locking.emit(vault_id)
        name = self._name(vault_id)

        def gone(_answer: dict[str, Any]) -> None:
            self._learn(vault_id, None)
            self.notice.emit(f"{name} {outcome}")
        self._act(vault_id, lambda lock: gfglock.ask(lock, action, vault_id), gone)

    @Slot(str)
    def revealFolder(self, vault_id: str) -> None:
        """Show a vault's encrypted folder in the file manager."""
        vault = self.vault(vault_id)
        if vault is not None and vault["folder"]:
            open_path(vault["folder"])

    @Slot(str)
    def openDrive(self, vault_id: str) -> None:
        """Show a vault in File Explorer, when it is open as a drive."""
        vault = self.vault(vault_id)
        if vault is not None and vault["letter"]:
            open_path(f"{vault['letter']}:\\")

    # ── The vault downloads go into ───────────────────────────────────

    @Slot(str, str)
    def useForDownloads(self, vault_id: str, password: str) -> None:
        """Seal new downloads into this vault. Its password is checked first (so downloads never go into a
        vault that can't be opened), and the key it opens is the one pinned."""
        def checked(info: dict[str, Any]) -> None:
            name = str(info.get("name") or "")
            self._save_choice(str(info.get("vault_id") or vault_id), name, str(info.get("fingerprint") or ""))
            self.done.emit(vault_id)
            self.notice.emit(f"New downloads are saved into {name}, locked or not. This app keeps no record of them.")
        self._act(vault_id, lambda lock: gfglock.check(lock, vault_id, password), checked, typed=True)

    def _drop_unusable_choice(self) -> None:
        """New downloads stop going into a vault that was sealed or taken off gfgLock's list since it
        was chosen; they would only fail to go in. One whose folder can't be reached now (an unplugged
        drive) stays chosen, so nothing meant for it is saved unencrypted."""
        chosen = self._chosen()
        if not chosen:
            return
        listed = next((v for v in self._overview.vaults if v.get("vault_id") == chosen), None)
        if listed is not None and (listed.get("takes_locked_files") or gfglock.problem_of(listed)):
            return
        name = self.chosenName or "The vault"
        self._save_choice("", "", "")
        self.notice.emit(f"{name} is sealed or no longer in gfgLock, so new downloads are saved in your download "
                         "folders again.")

    @Slot()
    def stopUsingForDownloads(self) -> None:
        """New downloads stay in the download folders again (no password: nothing is revealed)."""
        self._save_choice("", "", "")
        self.notice.emit("New downloads are saved in your download folders again.")

    def _save_choice(self, vault_id: str, name: str, pin: str) -> None:
        settings = load_settings()
        downloads = dict(settings.get("downloads", {}))
        downloads.update(vault=vault_id, vault_name=name, vault_pin=pin)
        settings["downloads"] = downloads
        if not save_settings(settings):
            write_log("Saving the vault choice failed", "critical")
            self.notice.emit("The choice couldn't be saved. Check that the settings folder can be written.")
        self.choiceChanged.emit()
        self._tell()

    def shutdown(self) -> None:
        self._clipboard.clear()
        self._counting.stop()
        self._next_read.stop()
