# vault_files_ctrl.py - an open vault's files in the Vaults tab, browsed, played, and changed in the app
#
# gfgLock serves the open vault as a drive or in a private folder (services/gfglock.py); this lists it as
# rows like the Library's own, so both show the same way, and changes it with ordinary file operations
# (services/vault_files.py). Nothing about a vault's files is kept: no records, playback positions, or
# covers on disk, and pictures of them stay in memory until the folder is left. The vault is looked at
# again every few seconds, so files added meanwhile appear, and a vault that gfgLock locks closes here too.

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from gfgmd.controllers.library_ctrl import BLANK_ROW, ROLES
from gfgmd.controllers.vault_ctrl import VaultController, local_path
from gfgmd.core.naming import format_label
from gfgmd.core.tools import ToolsMissing
from gfgmd.models.list_model import DictListModel
from gfgmd.services import gfglock, vault_files
from gfgmd.services.context import AppContext
from gfgmd.services.tasks import TaskRunner, unnamed_errors
from gfgmd.services.thumbnails import picture_in_memory
from gfgmd.services.vault_files import Added, Item, VaultFileError
from gfgmd.utils.format import format_bytes
from gfgmd.utils.logging import write_log
from gfgmd.utils.paths import file_url
from gfgmd.utils.settings import load_settings, save_settings

LOOK_EVERY_MS = 4000
# How often an open vault that can't be read is tried again before saying so.
_READ_TRIES = 2
KINDS = ("", "video", "audio", "photo")


def row_of(item: Item) -> dict[str, Any]:
    """A file or folder as one of the Library's rows."""
    kind = item.kind
    return {
        **BLANK_ROW, "rowKey": item.path, "rowType": "folder" if item.is_dir else "file", "kind": kind,
        "title": item.name if kind in ("folder", "file") else Path(item.name).stem,
        "path": item.path, "fileName": item.name, "uploader": item.within,
        "sizeText": "" if item.is_dir else format_bytes(item.size), "dateText": vault_files.date_text(item.modified),
        "format": "" if item.is_dir else format_label(item.path),
        "thumbnail": file_url(item.path) if kind == "photo" else "",
    }


def _count(number: int, what: str = "file") -> str:
    return f"{number} {what}{'s' if number != 1 else ''}"


def added_text(result: Added, name: str, removed: bool) -> str:
    """What the person hears once files were added to a vault."""
    parts = []
    if result.files or not result.failed:
        parts.append(f"{'Moved' if removed and not result.kept else 'Added'} {_count(result.files)} to {name}.")
    if result.kept:
        parts.append("The original couldn't be removed." if result.kept == 1
                     else f"{result.kept} originals couldn't be removed.")
    if len(result.failed) == 1:
        parts.append(result.failed[0])
    elif result.failed:
        parts.append(f"{len(result.failed)} items couldn't be added.")
    if result.stopped:
        parts.append("The vault was locked before the rest was added.")
    return " ".join(parts)


def _root_of(path: str) -> str:
    """The folder or drive ("V:") an open vault is in, ending in a backslash."""
    return os.path.join(path + "\\" if path.endswith(":") else path, "")


class VaultFilesController(QObject):
    """The Vaults tab's open vault: opening one, going through its folders, and changing its files."""

    changed = Signal()
    viewChanged = Signal()
    workChanged = Signal()
    notice = Signal(str)
    # The vault is locked: QML asks for its password (vaultController.unlock), and it opens here after.
    passwordNeeded = Signal(str, str)
    opened = Signal(str)  # the vault asked for is open: nothing to type any more
    _stepped = Signal(str)  # from the worker that is busy with the vault's files

    def __init__(self, context: AppContext, vaults: VaultController, parent: QObject | None = None,
                 release_files: Callable[[Callable[[str], bool]], None] | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._vaults = vaults
        # Makes the players let go of the files a test accepts, before they change or a vault locks.
        self._release_files = release_files or (lambda _holds: None)
        self._runner = TaskRunner(1, self)
        self._painters = TaskRunner(2, self)  # the pictures
        # Adding, exporting, and deleting: one at a time, beside the listing and the pictures.
        self._workers = TaskRunner(1, self)
        self._stop = threading.Event()
        self._work_text = ""
        self._stepped.connect(self._set_work)
        self._model = DictListModel(ROLES, "rowKey", self)
        self._vault_id = self._name = self._root = ""
        self._parts: list[str] = []
        self._kind = self._query = ""
        self._loading = False
        self._looking = False
        self._seen = 0  # which listing is awaited; an older one's answer is dropped
        self._was_read = False  # the vault shown was read at least once
        self._unread = 0  # how often in a row it couldn't be
        self._asking = False  # gfgLock is asked whether it is still open
        self._wanted = ""
        self._add_next: list[str] = []  # to add once the vault asked for is open
        self._pictures: dict[str, str] = {}
        self._timer = QTimer(self)
        self._timer.setInterval(LOOK_EVERY_MS)
        self._timer.timeout.connect(self.look)
        vaults.unlocked.connect(self._password_taken)
        vaults.opening.connect(self._want)
        vaults.changed.connect(self._vaults_changed)
        vaults.locking.connect(self._locking)
        vaults.refreshed.connect(self._still_open)

    # ── State ─────────────────────────────────────────────────────────

    @Property(str, notify=changed)
    def vaultId(self) -> str:
        """The vault shown, "" while the vaults themselves are."""
        return self._vault_id

    @Property(list, notify=changed)
    def trail(self) -> list[str]:
        """The vault's name and the folders down to the one shown."""
        return [self._name, *self._parts] if self._vault_id else []

    @Property(str, notify=changed)
    def kind(self) -> str:
        """The kind of file shown: "video", "audio", "photo", or "" for all."""
        return self._kind

    @Property(str, notify=changed)
    def query(self) -> str:
        return self._query

    @Property(bool, notify=changed)
    def loading(self) -> bool:
        return self._loading

    @Property(str, notify=workChanged)
    def workText(self) -> str:
        """"Adding 3 of 8..." while files are being added, exported, or deleted; "" otherwise."""
        return self._work_text

    @Property(QObject, constant=True)
    def model(self) -> DictListModel:
        return self._model

    @property
    def folder(self) -> str:
        return os.path.join(self._root, *self._parts)

    def holds(self, path: str) -> bool:
        """True for a file of the vault shown, about which nothing may be kept."""
        return bool(self._root) and os.path.normcase(path).startswith(os.path.normcase(self._root))

    @Slot(str, result=bool)
    def canReveal(self, path: str) -> bool:
        """False for a file of a vault that shows as no drive: File Explorer may not look in there."""
        return not self.holds(path) or not os.path.splitdrive(self._root)[1].strip("\\")

    def share(self, path: str) -> str:
        """Let other programs open one of the vault's files, before one does. For a worker thread."""
        if self.canReveal(path):
            return path
        return self._vaults.share(self._vault_id, os.path.relpath(path, self._root).replace("\\", "/")) or path

    # ── How it shows ──────────────────────────────────────────────────

    def _view(self, key: str, default: Any) -> Any:
        return load_settings().get("vaults", {}).get(key, default)

    @Property(bool, notify=viewChanged)
    def vaultsAsGrid(self) -> bool:
        """The vaults show as cards in a grid instead of a list."""
        return bool(self._view("list_grid", False))

    @Property(bool, notify=viewChanged)
    def asGrid(self) -> bool:
        """A vault's files show as cards in a grid instead of a list."""
        return bool(self._view("files_grid", False))

    @Property(str, notify=viewChanged)
    def sort(self) -> str:
        chosen = self._view("sort", "name")
        return chosen if chosen in vault_files.SORTS else "name"

    @Property(bool, notify=viewChanged)
    def showHidden(self) -> bool:
        return bool(self._view("show_hidden", False))

    @Property(bool, notify=viewChanged)
    def removeOriginals(self) -> bool:
        """What is added moves in: the originals go to the Recycle Bin."""
        return self._removes()

    def _removes(self) -> bool:
        return bool(self._view("remove_originals", True))

    @Slot(str, "QVariant")
    def remember(self, key: str, value: Any) -> None:
        """Keep one of the choices above (list_grid, files_grid, sort, show_hidden)."""
        settings = load_settings()
        settings.setdefault("vaults", {})[key] = value
        if not save_settings(settings):
            write_log("Saving the Vaults tab's view failed", "critical")
        self.viewChanged.emit()
        if key in ("sort", "show_hidden"):
            self._list_afresh()

    # ── Opening and closing ───────────────────────────────────────────

    @Slot(str)
    def open(self, vault_id: str) -> None:
        """Show a vault's files, asking for its password when it is locked, or open in gfgLock only."""
        vault = self._vaults.vault(vault_id)
        if vault is None or vault["problem"]:
            return
        self._wanted = vault_id
        if not vault["needsPassword"]:
            self._unlocked(vault_id, vault["name"], vault["path"])
        else:
            self.passwordNeeded.emit(vault_id, vault["name"])
            self._vaults.refresh()  # it may have been unlocked in gfgLock since: _vaults_changed

    def _vaults_changed(self) -> None:
        vault = self._vaults.vault(self._wanted) if self._wanted else None
        # One that is being unlocked with a typed password comes through _password_taken.
        if vault is not None and not vault["needsPassword"] and vault["state"] != "busy":
            self._unlocked(self._wanted, vault["name"], vault["path"])

    @Slot()
    def forgetWanted(self) -> None:
        """The password dialog was closed without unlocking."""
        self._wanted = ""
        self._add_next = []

    def _want(self, vault_id: str) -> None:
        self._wanted = vault_id

    def _password_taken(self, vault_id: str, name: str, path: str) -> None:
        """Unlocked with a password typed here: its files show, and its drive opens in File Explorer, unless
        it was unlocked only to add files or to see its downloads."""
        launches = vault_id == self._wanted and not self._add_next
        self._unlocked(vault_id, name, path)
        if launches:
            self._vaults.openDrive(vault_id)

    def _unlocked(self, vault_id: str, name: str, path: str) -> None:
        if vault_id != self._wanted:
            return
        self._wanted = ""
        self.opened.emit(vault_id)
        if path:
            self._show(vault_id, name, path)
            return
        # Without its driver, only gfgLock can read the vault's files.
        self._add_next = []
        self.notice.emit(f"Install {gfglock.DRIVER} to see {name}'s files here.")

    def _show(self, vault_id: str, name: str, path: str) -> None:
        self._vault_id, self._name = vault_id, name
        self._root = _root_of(path)
        self._kind = self._query = ""
        self._was_read, self._unread, self._asking = False, 0, False
        self._stop = threading.Event()
        self._go([])
        self._timer.start()
        if self._add_next:
            urls, self._add_next = self._add_next, []
            self.addFiles(urls)

    def _locking(self, vault_id: str) -> None:
        if vault_id == self._vault_id:
            self.close()

    @Slot()
    def close(self) -> None:
        """Back to the vaults; the players let go of this one's files, and work on them ends."""
        if not self._vault_id:
            return
        self._timer.stop()
        self._stop.set()
        self._release_files(self.holds)
        self._vault_id = self._name = self._root = ""
        self._parts = []
        self._kind = self._query = ""
        self._loading = False
        self._pictures.clear()
        self._model.reset([])
        self.changed.emit()

    # ── Folders ───────────────────────────────────────────────────────

    @Slot(str)
    def enter(self, path: str) -> None:
        """Open a folder of the list, which a search can have found further down."""
        self._kind = self._query = ""
        self._go([part for part in os.path.relpath(path, self._root).split(os.sep) if part not in ("", ".")])

    @Slot(int)
    def goTo(self, index: int) -> None:
        """Go to a step of the trail; 0 is the vault itself."""
        self._kind = self._query = ""
        self._go(self._parts[:max(index, 0)])

    @Slot()
    def up(self) -> None:
        """Up one folder, or back to the vaults from the top; first out of a search or a kind."""
        if self._query or self._kind:
            self.goTo(len(self._parts))
        elif self._parts:
            self._go(self._parts[:-1])
        else:
            self.close()

    @Slot(str)
    def setKind(self, kind: str) -> None:
        """Show one kind of file, from this folder and all under it; "" shows the folder."""
        if kind in KINDS and kind != self._kind:
            self._kind = kind
            self._list_afresh()

    @Slot(str)
    def setQuery(self, query: str) -> None:
        """Search this folder and all under it."""
        if query.strip() != self._query:
            self._query = query.strip()
            self._list_afresh()

    def _go(self, parts: list[str]) -> None:
        self._parts = parts
        self._list_afresh()

    def _list_afresh(self) -> None:
        """Another folder, kind, search, or order: start its list over."""
        if not self._vault_id:
            return
        self._loading = True
        self._pictures.clear()
        self._model.reset([])
        self.changed.emit()
        self._looking = False
        self.look()

    @Slot()
    def look(self) -> None:
        """Read the folder again."""
        if not self._vault_id or self._looking or self._asking:
            return
        self._looking = True
        self._seen += 1
        seen = self._seen
        self._runner.start(unnamed_errors(vault_files.list_items), self.folder, self._kind, self._query, self.sort,
                           self.showHidden, on_done=lambda items: self._listed(seen, items),
                           on_error=lambda _message: self._listed(seen, None))

    def _listed(self, seen: int, items: list[Item] | None) -> None:
        if not self._vault_id or seen != self._seen:
            return  # another folder is shown by now
        self._looking = False
        if items is None:
            if self._parts:
                self._go(self._parts[:-1])  # deleted or renamed elsewhere
                return
            # Locked, or only unreadable for a moment: gfgLock knows. Nothing of it shows meanwhile.
            self._unread += 1
            self._asking = self._loading = True
            self._model.reset([])
            self.changed.emit()
            self._vaults.refresh()
            return
        self._was_read, self._unread = True, 0
        rows = [row_of(item) for item in items]
        for row in rows:
            row["thumbnail"] = row["thumbnail"] or self._pictures.get(row["rowKey"], "")
        if self._loading:
            self._model.reset(rows)  # a whole new list, in one go
        else:
            self._model.sync(rows)
        if self._loading:
            self._loading = False
        self.changed.emit()

    def _still_open(self) -> None:
        """The vault shown couldn't be read, and gfgLock has told how it is now."""
        if not self._asking or not self._vault_id:
            return
        self._asking = False
        vault_id, name, vault = self._vault_id, self._name, self._vaults.vault(self._vault_id)
        if vault is not None and vault["path"] and not vault["needsPassword"] and self._unread <= _READ_TRIES:
            self._root = _root_of(vault["path"])
            self.look()
            return
        opening = not self._was_read
        self.close()
        if vault is not None and vault["open"] and not vault["needsPassword"]:
            self.notice.emit(f"{name}'s files couldn't be read. Quit the app, then open it again.")
        elif vault is not None and opening:
            self.open(vault_id)  # it locked itself before it was clicked: ask for its password
        else:
            self.notice.emit(f"{name} is locked.")

    @Slot(str)
    def wantPicture(self, path: str) -> None:
        """A row came into view: make its picture, once while this list shows."""
        kind = self._model.get(self._model.row_of(path)).get("kind")
        if kind not in ("audio", "video") or path in self._pictures or not self.holds(path):
            return
        try:
            ffmpeg = self._context.tools().ffmpeg
        except ToolsMissing:
            return
        self._pictures[path] = ""  # asked for
        self._painters.start(unnamed_errors(self._picture), ffmpeg, path, kind,
                             on_done=lambda picture: self._picture_found(path, picture))

    def _picture(self, ffmpeg: str, path: str, kind: str) -> str:
        """On the pool: a file's picture, unless its list was left meanwhile."""
        return picture_in_memory(ffmpeg, path, kind) if path in self._pictures else ""

    def _picture_found(self, path: str, picture: str) -> None:
        if picture and path in self._pictures:
            self._pictures[path] = picture
            self._model.update(path, {"thumbnail": picture})

    # ── Files ─────────────────────────────────────────────────────────

    @Slot(result=list)
    def playlist(self) -> list[str]:
        """The songs, videos, and pictures listed, for the players' Previous and Next."""
        return [row["path"] for row in self._model.rows() if row["kind"] in ("audio", "video", "photo")]

    @Slot(result=list)
    def paths(self) -> list[str]:
        """Everything listed, for Select all."""
        return [row["path"] for row in self._model.rows()]

    def _set_work(self, text: str) -> None:
        self._work_text = text
        self.workChanged.emit()

    def _work(self, text: str, work: Callable[[], Any], then: Callable[[Any], str]) -> None:
        """Do something with the vault's files off this thread, one thing at a time, then say how it went."""
        self._set_work(text)

        def end(message: str) -> None:
            if self._workers.active == 0:
                self._set_work("")
            self.notice.emit(message)
            self.look()
        self._workers.start(unnamed_errors(work), on_done=lambda result: end(then(result)),
                            on_error=lambda _message: end("Something went wrong with the vault's files."))

    def _step(self, what: str) -> vault_files.Step:
        return lambda done, total: self._stepped.emit(f"{what} {done + 1} of {total}..." if total > 1 else f"{what}...")

    @Slot(str, "QVariantList")
    def addTo(self, vault_id: str, urls: list[Any]) -> None:
        """Open a vault of the list and add files or folders to it."""
        if not urls:
            return
        if vault_id == self._vault_id:
            self.addFiles(urls)
            return
        self._add_next = [str(url.toString() if hasattr(url, "toString") else url) for url in urls]
        self.open(vault_id)

    @Slot("QVariantList")
    def addFiles(self, urls: list[Any]) -> None:
        """Add the chosen files or folders to the folder shown."""
        sources = [Path(local_path(url.toString() if hasattr(url, "toString") else str(url))) for url in urls]
        if not self._vault_id or not sources:
            return
        vault = self._vaults.vault(self._vault_id)
        folder, root, own, name = self.folder, self._root, vault["folder"] if vault else "", self._name
        remove, stop = self._removes(), self._stop.is_set
        self._work("Adding...", lambda: vault_files.add_sources(folder, sources, remove, root, own, self._step("Adding"), stop),
                   lambda result: added_text(result, name, remove))

    @Slot("QVariantList", str)
    def exportItems(self, paths: list[str], folder: str) -> None:
        """Save decrypted copies of the chosen files and folders."""
        target, stop = Path(local_path(folder)), self._stop.is_set
        if not paths or not self._vault_id:
            return
        if self.holds(os.path.join(str(target), "")):
            self.notice.emit("Choose a folder outside the vault.")
            return

        def told(result: tuple[int, int]) -> str:
            saved, failed = result
            if not failed:
                return f"Exported {_count(saved)} to {target.name or target}."
            return f"{_count(failed, 'item')} couldn't be exported."
        self._work("Exporting...", lambda: vault_files.export_items(paths, target, self._step("Exporting"), stop), told)

    @Slot("QVariantList")
    def deleteItems(self, paths: list[str]) -> None:
        """Delete files and folders from the vault for good."""
        inside = [path for path in paths if self.holds(path)]
        if not inside:
            return
        self._let_go(inside)

        def told(failed: int) -> str:
            return f"{_count(failed, 'item')} couldn't be deleted." if failed else f"Deleted {_count(len(inside), 'item')}."
        self._work("Deleting...", lambda: vault_files.delete_items(inside, self._step("Deleting")), told)

    def _let_go(self, paths: list[str]) -> None:
        """The players close these files, or those in these folders."""
        starts = [os.path.normcase(path) for path in paths]
        self._release_files(lambda path: any(os.path.normcase(path) == start or os.path.normcase(path).startswith(start + os.sep)
                                             for start in starts))

    @Slot(str, str, result=str)
    def renameItem(self, path: str, name: str) -> str:
        """Rename a file or folder; returns why it couldn't be, or ""."""
        if not self.holds(path):
            return "The vault is locked."
        self._let_go([path])
        return self._now(lambda: vault_files.rename(path, name))

    @Slot(str, result=str)
    def newFolder(self, name: str) -> str:
        """Make a folder in the one shown; returns why it couldn't be, or ""."""
        if not self._vault_id:
            return "The vault is locked."
        return self._now(lambda: vault_files.new_folder(self.folder, name))

    def _now(self, change: Callable[[], None]) -> str:
        try:
            change()
        except VaultFileError as error:
            return str(error)
        self._looking = False
        self.look()
        return ""

    def shutdown(self) -> None:
        self._timer.stop()
        self._stop.set()
        self._workers.shutdown(5000)
        self._painters.shutdown(3000)
        self._runner.shutdown(3000)
