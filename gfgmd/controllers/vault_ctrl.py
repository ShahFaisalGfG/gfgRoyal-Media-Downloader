# vault_ctrl.py - the Vault tab: gfgLock's vaults, getting gfgLock, and saving downloads into a vault
#
# Vaults belong to gfgLock (services/gfglock.py): this tab lists them, unlocks and locks them through
# gfgLock's command line (the password goes to it on stdin and is never kept here; gfgLock's window
# stays out of sight), and picks the vault new downloads are sealed into (Preferences'
# downloads.vault), after checking its password, pinning the key that password opened. Only vaults
# that take files while locked are listed: a sealed vault (gfgLock's default) takes nothing without
# its password, so downloads can't go into it. Create opens gfgLock's own dialog for a vault of the
# first kind, where its recovery key is saved. Without gfgLock, one Download gets the kind matching
# this copy of the app and installs it without further questions. Everything that runs gfgLock runs
# off the GUI thread.

from __future__ import annotations

import threading
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from gfgmd.config.defaults import GfgLockInfo
from gfgmd.services import gfglock, update_install
from gfgmd.services.update_install import DownloadCancel
from gfgmd.utils.logging import write_log
from gfgmd.utils.settings import load_settings, save_settings


class VaultController(QObject):
    """The Vault tab's state and actions."""

    changed = Signal()
    notice = Signal(str)
    # A password dialog waits on these: done(vaultId, message) closes it; failed(vaultId, message) shows why.
    done = Signal(str, str)
    failed = Signal(str, str)
    _done = Signal(object)  # a callable to run on the GUI thread

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._done.connect(lambda work: work())
        self._lock: gfglock.GfgLock | None = None
        self._state = "checking"
        self._vaults: list[dict[str, Any]] = []
        self._progress = 0.0
        self._cancel: DownloadCancel | None = None
        self._busy = False
        self._busy_vault = ""

    def _later(self, work) -> None:
        self._done.emit(work)

    def _thread(self, name: str, work) -> None:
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
        return self._busy

    @Property(str, constant=True)
    def packageText(self) -> str:
        """What Download gets, matching this copy of the app."""
        kind = gfglock.package_kind()
        if kind == update_install.SYSTEM:
            return "gfgLock's installer for every account on this PC (Windows asks for administrator approval once)"
        if kind == update_install.USER:
            return "gfgLock's installer for your account (no administrator approval)"
        return "the portable gfgLock, kept with this app's data"

    @Property(list, notify=changed)
    def vaults(self) -> list[dict[str, Any]]:
        """The vaults downloads can go into: those that take files while locked."""
        chosen = self._chosen()
        return [{"vaultId": v.get("vault_id", ""), "name": v.get("name", ""), "open": bool(v.get("open")),
                 "found": bool(v.get("found", True)), "chosen": v.get("vault_id") == chosen}
                for v in self._vaults if v.get("takes_locked_files")]

    @Property(int, notify=changed)
    def sealedCount(self) -> int:
        """How many of gfgLock's vaults are sealed, so not listed here."""
        return sum(1 for v in self._vaults if not v.get("takes_locked_files"))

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
        starts that while its splash shows) or the one found stops answering: starting its command
        line once per candidate takes seconds."""
        if self._busy:
            return
        self._busy = True
        self.changed.emit()
        known = self._lock if self._state == "ready" else None

        def work() -> None:
            lock, vaults, error = known, [], ""
            if lock is not None:
                try:
                    vaults = gfglock.vaults(lock)
                except gfglock.GfgLockError:
                    lock = None  # moved, removed, or replaced: look again
            if lock is None:
                lock, vaults, error = self._find()

            def finish() -> None:
                self._lock = lock
                self._vaults = vaults
                self._state = "missing" if lock is None else "old" if not lock.new_enough else "ready"
                self._busy = False
                if error:
                    self.notice.emit(error)
                elif self._state == "ready":
                    self._drop_unusable_choice()
                self.changed.emit()
            self._later(finish)
        self._thread("gfglock-find", work)

    @staticmethod
    def _find() -> tuple[gfglock.GfgLock | None, list[dict[str, Any]], str]:
        """Look for gfgLock and read its vaults: (gfgLock or None, vaults, why they couldn't be read)."""
        try:
            lock = gfglock.find()
        except (OSError, ValueError) as failure:  # a registry entry or version that can't be read
            write_log(f"Looking for gfgLock failed: {failure}", "critical")
            return None, [], ""
        if lock is None or not lock.new_enough:
            return lock, [], ""
        try:
            return lock, gfglock.vaults(lock), ""
        except gfglock.GfgLockError as failure:
            return lock, [], str(failure)

    # ── Getting gfgLock ───────────────────────────────────────────────

    @Slot()
    def download(self) -> None:
        """Download and install the matching gfgLock; no further clicks."""
        if self._state == "downloading":
            return
        self._state = "downloading"
        self._progress = 0.0
        self._cancel = DownloadCancel()
        self.changed.emit()
        cancel = self._cancel

        def progress(done: int, total: int) -> None:
            fraction = done / total if total else 0.0
            self._later(lambda: self._set_progress(fraction))

        def work() -> None:
            try:
                lock = gfglock.download_and_install(progress, cancel)
                message = f"gfgLock {lock.version} is ready. Create a vault in gfgLock, then choose it here."
            except gfglock.GfgLockError as error:
                lock, message = None, str(error)
            except update_install.UpdateCancelled:
                lock, message = None, "The gfgLock download was cancelled."

            def finish() -> None:
                self._cancel = None
                self.notice.emit(message)
                self._state = "checking"
                self.changed.emit()
                self.refresh()
            self._later(finish)
        self._thread("gfglock-download", work)

    def _set_progress(self, fraction: float) -> None:
        self._progress = fraction
        self.changed.emit()

    @Slot()
    def cancelDownload(self) -> None:
        if self._cancel is not None:
            self._cancel.cancel()

    # ── Vaults ────────────────────────────────────────────────────────

    @Slot(str, str)
    def unlock(self, vault_id: str, password: str) -> None:
        """Unlock a vault in gfgLock with the password typed here; gfgLock's window stays out of sight."""
        lock = self._lock
        if lock is None:
            return
        self._working(vault_id)

        def work() -> None:
            try:
                state = gfglock.unlock(lock, vault_id, password)
            except gfglock.GfgLockError as error:
                failure = str(error)
                self._later(lambda: self._failed(vault_id, failure))
                return
            drive = str(state.get("drive") or "")
            message = f"{state.get('name') or 'The vault'} is open as {drive}" if drive else \
                f"{state.get('name') or 'The vault'} is open with temporary copies in gfgLock"
            self._later(lambda: self._succeeded(vault_id, message + "."))
        self._thread("gfglock-unlock", work)

    @Slot(str)
    def lock(self, vault_id: str) -> None:
        """Ask gfgLock to lock the vault (it waits for files still open for writing)."""
        lock = self._lock
        if lock is None:
            return
        self._working(vault_id)

        def work() -> None:
            try:
                answer = gfglock.lock_vault(lock, vault_id)
            except gfglock.GfgLockError as error:
                failure = str(error)
                self._later(lambda: self._failed(vault_id, failure))
                return
            message = "It locks once its files are closed." if answer.get("waiting") else "Locked."
            self._later(lambda: self._succeeded(vault_id, message))
        self._thread("gfglock-lock", work)

    @Slot()
    def openGfgLock(self) -> None:
        if self._lock is None:
            return
        try:
            gfglock.open_window(self._lock)
        except gfglock.GfgLockError as error:
            self.notice.emit(str(error))

    @Slot(str, str)
    def useForDownloads(self, vault_id: str, password: str) -> None:
        """Seal new downloads into this vault. Its password is checked first (so downloads never go into a
        vault that can't be opened), and the key it opens is the one pinned."""
        lock = self._lock
        if lock is None:
            return
        self._working(vault_id)

        def work() -> None:
            try:
                info = gfglock.check(lock, vault_id, password)
            except gfglock.GfgLockError as error:
                failure = str(error)
                self._later(lambda: self._failed(vault_id, failure))
                return

            def finish() -> None:
                name = str(info.get("name") or "")
                self._save_choice(str(info.get("vault_id") or vault_id), name, str(info.get("fingerprint") or ""))
                self._succeeded(vault_id, f"New downloads are saved into {name}, locked or not. "
                                          "This app keeps no record of them.")
            self._later(finish)
        self._thread("gfglock-check", work)

    def _drop_unusable_choice(self) -> None:
        """New downloads stop going into a vault that was sealed or taken off gfgLock's list since it
        was chosen; they would only fail to go in."""
        chosen = self._chosen()
        if not chosen:
            return
        listed = next((v for v in self._vaults if v.get("vault_id") == chosen), None)
        if listed is not None and listed.get("takes_locked_files"):
            return
        name = self.chosenName or "The vault"
        self._save_choice("", "", "")
        self.notice.emit(f"{name} is sealed or no longer in gfgLock, so new downloads are saved in your download "
                         "folders again.")

    @Slot()
    def createVault(self) -> None:
        """Open gfgLock's Create a vault dialog for a vault downloads can go into."""
        lock = self._lock
        if lock is None:
            return

        def work() -> None:
            try:
                gfglock.create_window(lock)
            except gfglock.GfgLockError as error:
                failure = str(error)
                self._later(lambda: self.notice.emit(failure))
        self._thread("gfglock-create", work)

    @Slot()
    def stopUsingForDownloads(self) -> None:
        """New downloads stay in the download folders again (no password: nothing is revealed)."""
        self._save_choice("", "", "")
        self.notice.emit("New downloads are saved in your download folders again.")

    def _working(self, vault_id: str) -> None:
        self._busy_vault = vault_id
        self.changed.emit()

    def _succeeded(self, vault_id: str, message: str) -> None:
        self._busy_vault = ""
        self.done.emit(vault_id, message)
        self.notice.emit(message)
        self.refresh()

    def _failed(self, vault_id: str, message: str) -> None:
        self._busy_vault = ""
        self.failed.emit(vault_id, message)
        self.changed.emit()

    @Property(str, notify=changed)
    def busyVault(self) -> str:
        """The vault an unlock, lock, or password check is working on ("" when none)."""
        return self._busy_vault

    def _save_choice(self, vault_id: str, name: str, pin: str) -> None:
        settings = load_settings()
        downloads = dict(settings.get("downloads", {}))
        downloads.update(vault=vault_id, vault_name=name, vault_pin=pin)
        settings["downloads"] = downloads
        if not save_settings(settings):
            write_log("Saving the vault choice failed", "critical")
            self.notice.emit("The choice couldn't be saved. Check that the settings folder can be written.")
        self.changed.emit()
