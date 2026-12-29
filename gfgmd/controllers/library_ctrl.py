# library_ctrl.py - finished downloads: search, filters, paging, playlist groups, and actions on files
#
# A playlist's or channel's files show as one group row (they share a folder under the download
# root), opening into its files in playlist order; files saved on their own are rows of their own.
# Groups and single files are paged together, newest first.

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QModelIndex, QObject, QPersistentModelIndex, QTimer, Signal, Slot

from gfgmd.controllers.queue_rows import record_facts, saved_picture
from gfgmd.core.naming import format_label, group_of
from gfgmd.core.store import TRASH
from gfgmd.models.list_model import DictListModel
from gfgmd.services.context import AppContext
from gfgmd.services.recycle import failure_notice, recycle_saved
from gfgmd import system
from gfgmd.utils.format import count_media, format_bytes, format_duration
from gfgmd.utils.logging import write_log
from gfgmd.utils.paths import file_url
from gfgmd.utils.settings import load_settings, save_settings

PAGE = 100
# The most files the players get as a playlist from the library (newest first).
PLAYLIST_LIMIT = 500
ROLES = ("rowKey", "rowType", "historyId", "groupKey", "title", "uploader", "site", "kind", "path", "fileName",
         "sizeText", "dateText", "durationText", "qualityText", "url", "thumbnail", "format", "number",
         "countText", "fileCount", "expanded", "inGroup", "facts")
BLANK_ROW: dict[str, Any] = {
    "rowKey": "", "rowType": "file", "historyId": 0, "groupKey": "", "title": "", "uploader": "", "site": "",
    "kind": "video", "path": "", "fileName": "", "sizeText": "", "dateText": "", "durationText": "",
    "qualityText": "", "url": "", "thumbnail": "", "format": "", "number": 0, "countText": "",
    "fileCount": 0, "expanded": False, "inGroup": False, "facts": [],
}

_Index = QModelIndex | QPersistentModelIndex
# The Library's categories, as tabs above its list: (label, kind filter, icon); All is the default.
_CATEGORIES = (("All", "", "library"), ("Videos", "video", "video"), ("Audio", "audio", "audio"),
               ("Pictures", "photo", "photo"))
# Not a kind of file: gfgLock's vaults (controllers/vault_files_ctrl.py).
VAULTS = "vaults"


def _date(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%d %b %Y, %H:%M")


def _thumbnail(record: dict[str, Any]) -> str:
    """The row's picture: a saved picture shows itself (its file:// address), anything else its site's
    thumbnail, else the file's own cover or a frame of it."""
    if record["kind"] == "photo" and not record["missing"]:
        return file_url(str(record["filepath"]))
    return str(record["thumbnail"] or "") or saved_picture(record)


def _row(record: dict[str, Any], site_label: str, group_key: str = "", number: int = 0) -> dict[str, Any]:
    """One file's row; `group_key` is set (with its place, `number`) for a file shown inside its group."""
    path = record["filepath"]
    return {
        **BLANK_ROW,
        "rowKey": f"f:{record['id']}", "rowType": "file", "historyId": record["id"], "groupKey": group_key,
        "title": record["title"] or Path(path).stem, "uploader": record["uploader"], "site": site_label,
        "kind": record["kind"], "path": path, "fileName": Path(path).name,
        "sizeText": format_bytes(record["size"]) if record["size"] else "",
        "dateText": _date(record["finished"]),
        "durationText": format_duration(record["duration"]) if record["duration"] else "",
        "qualityText": f"{record['height']}p" if record["height"] else "",
        "url": record["url"], "thumbnail": _thumbnail(record),
        "format": format_label(path), "number": number, "inGroup": bool(group_key),
        # Kind and format, length, size, CC, lyrics, each with its icon (as Downloads shows them).
        "facts": record_facts(record),
    }


def _group_row(key: str, records: list[dict[str, Any]], site_label: str, expanded: bool) -> dict[str, Any]:
    """A playlist's, channel's, or post's folder row: its name, how many songs, videos, and pictures,
    and its newest cover (a picture's own)."""
    newest = max(records, key=lambda record: record["finished"])
    kinds = {kind: sum(1 for record in records if record["kind"] == kind) for kind in ("audio", "video", "photo")}
    counts = [count_media(number, kind) for kind, number in kinds.items() if number]
    only = [kind for kind, number in kinds.items() if number]
    return {
        **BLANK_ROW,
        "rowKey": f"g:{key}", "rowType": "group", "groupKey": key,
        "title": next((str(record["group_title"]) for record in records if record["group_title"]), "Playlist"),
        "site": site_label, "kind": only[0] if len(only) == 1 else "video",
        "path": str(Path(newest["filepath"]).parent), "thumbnail": _thumbnail(newest),
        "dateText": _date(newest["finished"]), "countText": " and ".join(counts), "fileCount": len(records),
        "expanded": expanded,
    }


class HistoryModel(DictListModel):
    """The Library's rows, newest first, loaded a page of groups and single files at a time."""

    def __init__(self, context: AppContext, parent: Any = None) -> None:
        super().__init__(ROLES, "rowKey", parent)
        self._context = context
        self._query = ""
        self._kind = ""
        self._site = ""
        self._total = 0
        self._units_total = 0
        self._units: list[dict[str, Any]] = []
        # Groups the user opened (or closed, while a search opens every group with a match).
        self._opened: set[str] = set()
        self._closed: set[str] = set()

    def set_filters(self, query: str, kind: str, site: str) -> None:
        self._query, self._kind, self._site = query, kind, site
        self._closed.clear()
        self.reload()

    def reload(self) -> None:
        """Start again from the newest row."""
        store = self._context.store
        self._total = store.history_count(self._query, self._kind, self._site)
        self._units_total = store.history_unit_count(self._query, self._kind, self._site)
        self._units = store.history_units(self._query, self._kind, self._site, 0, PAGE)
        self.reset(self._rows_for(self._units))

    def refresh(self) -> None:
        """Take in files that came or went, keeping the place in the list."""
        store = self._context.store
        self._total = store.history_count(self._query, self._kind, self._site)
        self._units_total = store.history_unit_count(self._query, self._kind, self._site)
        self._units = store.history_units(self._query, self._kind, self._site, 0, max(PAGE, len(self._units)))
        self.sync(self._rows_for(self._units))

    def is_open(self, key: str) -> bool:
        """True when a group shows its files: opened by the user, or holding a search match."""
        if key in self._closed:
            return False
        return key in self._opened or bool(self._query)

    def set_open(self, key: str, opened: bool) -> None:
        """Show or hide a group's files."""
        (self._opened.add if opened else self._opened.discard)(key)
        (self._closed.discard if opened else self._closed.add)(key)
        self.sync(self._rows_for(self._units))

    def group_records(self, key: str) -> list[dict[str, Any]]:
        """A group's files the filters show, in playlist order."""
        return self._context.store.group_history(key, self._query, self._kind, self._site)

    def _rows_for(self, units: list[dict[str, Any]]) -> list[dict[str, Any]]:
        store = self._context.store
        rows: list[dict[str, Any]] = []
        for unit in units:
            key = str(unit["group_key"] or "")
            if str(unit["unit"]).startswith("f:") or not key:
                record = store.history_record(int(unit["first_id"]))
                if record is not None:
                    rows.append(_row(record, self._label(record)))
                continue
            records = self.group_records(key)
            if not records:
                continue
            opened = self.is_open(key)
            rows.append(_group_row(key, records, self._label(records[0]), opened))
            if opened:
                rows += [_row(record, self._label(record), key, record["position"] or number)
                         for number, record in enumerate(records, start=1)]
        return rows

    def _label(self, record: dict[str, Any]) -> str:
        return self._context.site(record["site"]).label if record["site"] else ""

    @property
    def total(self) -> int:
        """How many files the filters match (a group's files each count)."""
        return self._total

    def canFetchMore(self, parent: _Index = QModelIndex()) -> bool:  # noqa: B008 - Qt's default argument
        return not parent.isValid() and len(self._units) < self._units_total

    def fetchMore(self, parent: _Index = QModelIndex()) -> None:  # noqa: B008 - Qt's default argument
        if parent.isValid():
            return
        more = self._context.store.history_units(self._query, self._kind, self._site, len(self._units), PAGE)
        self._units += more
        self.append(self._rows_for(more))


class LibraryController(QObject):
    """The Library page."""

    changed = Signal()
    viewChanged = Signal()
    notice = Signal(str)
    # Files went to the Recycle Bin, so their downloads leave the Downloads list too.
    filesRemoved = Signal()
    # Files left the Trash, and what is left of their downloads can go.
    trashChanged = Signal()

    def __init__(self, context: AppContext, parent: QObject | None = None,
                 release_files: Callable[[list[str]], None] | None = None) -> None:
        super().__init__(parent)
        self._context = context
        # Makes the players and audio extractions let go of files before they are deleted (the app
        # passes QueueController.release_files).
        self._release_files = release_files or (lambda _paths: None)
        self._fill_groups()
        self._model = HistoryModel(context, self)
        self._query = ""
        self._kind = ""
        self._site = ""
        self._reload_timer = QTimer(self)
        self._reload_timer.setSingleShot(True)
        self._reload_timer.setInterval(800)
        self._reload_timer.timeout.connect(self.refresh)
        # How many files each category holds with today's search and site.
        self._counts: dict[str, int] = {}
        self._model.reload()
        self._count_kinds()

    def _fill_groups(self) -> None:
        """Work out the playlist or channel folder of files saved before the Library grouped them.

        A file in a folder under its download (the job's, or today's video or audio folder) belongs to
        that folder's group; one in the download folder itself, or elsewhere, stands alone.
        """
        store = self._context.store
        records = store.history_without_group()
        if not records:
            return
        groups: list[tuple[int, str, str]] = []
        for record, root in zip(records, self._context.roots_of(records)):
            key, title = group_of(Path(record["filepath"]), root)
            groups.append((int(record["id"]), key, title))
        try:
            store.set_history_groups(groups)
        except sqlite3.Error as error:  # a library that can't be written still shows its files
            write_log(f"Library groups couldn't be saved: {error}", "critical")

    @Property(QObject, constant=True)
    def model(self) -> HistoryModel:
        return self._model

    @Property(int, notify=changed)
    def total(self) -> int:
        """How many files match the filters."""
        return self._model.total

    @Property(list, notify=changed)
    def categories(self) -> list[dict[str, Any]]:
        """The categories as tabs ({label, code, icon}), each label with how many files the search
        and site match ("Videos 29")."""
        return [{"label": f"{label} {self._counts.get(code, 0)}", "code": code, "icon": icon}
                for label, code, icon in _CATEGORIES] + [
                    {"label": "Vaults", "code": VAULTS, "icon": "shield"},
                    {"label": f"Trash {self._counts.get(TRASH, 0)}", "code": TRASH, "icon": "delete"}]

    @Property(bool, notify=viewChanged)
    def asGrid(self) -> bool:
        """Whether files show as a grid of cards; as a list otherwise."""
        return bool(load_settings().get("library", {}).get("grid"))

    @Slot(bool)
    def setAsGrid(self, grid: bool) -> None:
        settings = load_settings()
        settings.setdefault("library", {})["grid"] = grid
        try:
            save_settings(settings)
        except OSError as error:
            write_log(f"Saving the Library's view failed: {error}", "critical")
        self.viewChanged.emit()

    def _count_kinds(self) -> None:
        store = self._context.store
        self._counts = {code: store.history_count(self._query, code, self._site)
                        for code in (*(code for _label, code, _icon in _CATEGORIES), TRASH)}

    @Property(list, notify=changed)
    def siteOptions(self) -> list[dict[str, str]]:
        options = [{"label": "All sites", "code": ""}]
        for site in self._context.store.history_sites():
            options.append({"label": self._context.site(site).label, "code": site})
        return options

    @Slot(str, str, str)
    def setFilters(self, query: str, kind: str, site: str) -> None:
        """Show files matching the search text, type (video, audio), and site."""
        self._query, self._kind, self._site = query.strip(), kind, site
        self._model.set_filters(self._query, self._kind, self._site)
        self._count_kinds()
        self.changed.emit()

    @Slot()
    def reload(self) -> None:
        self._fill_groups()
        self._model.reload()
        self._count_kinds()
        self.changed.emit()

    def refresh(self) -> None:
        """Files were saved, or went from the disk or came back: show it without losing the place in the list."""
        self._fill_groups()
        self._model.refresh()
        self._count_kinds()
        self.changed.emit()

    def file_saved(self, _history_id: int, _path: str) -> None:
        """A download finished: refresh shortly (several files often finish together)."""
        self._reload_timer.start()

    def _record(self, history_id: int) -> dict[str, Any] | None:
        record = self._context.store.history_record(int(history_id))
        return _row(record, "") if record is not None else None

    @Slot(str, bool)
    def setExpanded(self, group_key: str, expanded: bool) -> None:
        """Show or hide a playlist's or channel's files under it."""
        self._model.set_open(group_key, expanded)

    @Slot(str, result="QVariantList")
    def groupIds(self, group_key: str) -> list[int]:
        """A group's files the filters show (picking the group picks them)."""
        return [int(record["id"]) for record in self._model.group_records(group_key)]

    @Slot(str, result="QVariantList")
    def groupPaths(self, group_key: str) -> list[str]:
        """A group's files that are still there, in playlist order (Play all)."""
        return [record["filepath"] for record in self._model.group_records(group_key)
                if os.path.isfile(record["filepath"])]

    @Slot(result=list)
    def playlist(self) -> list[str]:
        """The files the filters show that are still there, newest first, for the players' Previous and Next."""
        records = self._context.store.history(self._query, self._kind, self._site, 0, PLAYLIST_LIMIT)
        return [record["filepath"] for record in records if os.path.isfile(record["filepath"])]

    @Slot(result="QVariantList")
    def allIds(self) -> list[int]:
        """Every file the filters show, loaded into the list yet or not (Select all)."""
        return self._context.store.history_ids(self._query, self._kind, self._site)

    @Slot("QVariantList", result="QVariantList")
    def pathsOf(self, history_ids: list[int]) -> list[str]:
        """These files that are still there, newest first as the list shows them (Play the selection)."""
        wanted = {int(item) for item in history_ids}
        records = [self._context.store.history_record(history_id) for history_id in wanted]
        present = [record for record in records if record is not None and os.path.isfile(record["filepath"])]
        present.sort(key=lambda record: (record["finished"], record["id"]), reverse=True)
        return [record["filepath"] for record in present]

    @Slot(int, result=str)
    def pathOf(self, history_id: int) -> str:
        record = self._record(history_id)
        return record["path"] if record else ""

    @Slot("QVariantList")
    def remove(self, history_ids: list[int]) -> None:
        """Take files off the list (the files stay on disk)."""
        self._context.store.delete_history(int(item) for item in history_ids)
        self.reload()

    @Slot("QVariantList")
    def removeFromTrash(self, history_ids: list[int]) -> None:
        """Forget files that are gone."""
        self.remove(history_ids)
        self.trashChanged.emit()

    @Slot("QVariantList", result="QVariantMap")
    def linksOf(self, history_ids: list[int]) -> dict[str, list[str]]:
        """These files' links by the kind they were saved as, each once (Download again for several)."""
        links: dict[str, list[str]] = {}
        for history_id in history_ids:
            record = self._context.store.history_record(int(history_id))
            if record is not None and record["url"]:
                of_kind = links.setdefault(str(record["kind"]), [])
                if record["url"] not in of_kind:
                    of_kind.append(str(record["url"]))
        return links

    @Slot("QVariantList")
    def deleteFiles(self, history_ids: list[int]) -> None:
        """Move files (with their captions, lyrics, and covers) to the Recycle Bin, which takes them off the list.

        The players and any audio extraction let go of the files first. A playlist's or channel's
        folder goes too once it is empty; the download folder always stays. A file Windows couldn't
        move stays listed, and the notice names it.
        """
        found = (self._context.store.history_record(int(item)) for item in history_ids)
        records = [record for record in found if record is not None]
        paths = [str(record["filepath"]) for record in records]
        present = [path for path in paths if os.path.isfile(path)]
        self._release_files(present)
        failed = set(recycle_saved(list(zip(paths, self._context.roots_of(records)))))
        self._context.store.drop_recycled(record for record in records if record["filepath"] not in failed)
        moved = len(present) - len(failed)
        if failed:
            self.notice.emit(failure_notice(sorted(failed)))
        elif moved:
            self.notice.emit(f"Moved {moved} file{'s' if moved != 1 else ''} to the {system.TRASH}.")
        self.refresh()
        self.filesRemoved.emit()
