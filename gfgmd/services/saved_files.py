# saved_files.py - which files the Library knows are still on disk
#
# A file deleted or moved away in Explorer leaves the Library and shows as Deleted in Downloads; put back, it
# shows as before. Folders are listed on a worker thread, each once, so a slow drive never holds up the window.
# While the window shows, that is every few seconds: Explorer can be beside it, and a watch on the folders would
# miss a whole folder that comes back.

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal

from gfgmd.services.context import AppContext
from gfgmd.services.tasks import TaskRunner
from gfgmd.utils.logging import write_log

_EVERY_MS = 4000


def gone_from_disk(paths: Iterable[str]) -> set[str]:
    """Those of these files that aren't where they were saved."""
    folders: dict[str, list[str]] = defaultdict(list)
    for path in paths:
        folders[os.path.dirname(path)].append(path)
    gone: set[str] = set()
    for folder, files in folders.items():
        try:
            with os.scandir(folder) as entries:
                present = {os.path.normcase(entry.name) for entry in entries}
        except (FileNotFoundError, NotADirectoryError):
            present = set()
        except OSError:
            # A folder that can't be listed says nothing of its files; each is asked for by name.
            gone.update(path for path in files if not os.path.exists(path))
            continue
        gone.update(path for path in files if os.path.normcase(os.path.basename(path)) not in present)
    return gone


class SavedFiles(QObject):
    """Keeps the library's records in step with what is on disk; `changed` when some files went or came back."""

    changed = Signal()

    def __init__(self, context: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._store = context.store
        self._runner = TaskRunner(1, self)
        self._checking = False
        self._timer = QTimer(self)
        self._timer.setInterval(_EVERY_MS)
        self._timer.timeout.connect(self.check)

    def watch(self, shown: bool) -> None:
        """Check now and every few seconds while the window shows; not at all while it doesn't."""
        if shown and not self._timer.isActive():
            self._timer.start()
            self.check()
        elif not shown:
            self._timer.stop()

    def check(self) -> None:
        """Look for every file once more, unless a look is still under way."""
        if self._checking:
            return
        self._checking = True
        self._runner.start(self._look, on_done=self._looked, on_error=self._failed)

    def _look(self) -> bool:
        """Update the records whose file went or came back; True when there were any."""
        records = self._store.saved_files()
        gone = gone_from_disk(record["filepath"] for record in records)
        turned: dict[bool, list[int]] = {True: [], False: []}
        for record in records:
            missing = record["filepath"] in gone
            if missing != bool(record["missing"]):
                turned[missing].append(int(record["id"]))
        for missing, ids in turned.items():
            if ids:
                self._store.set_missing(ids, missing)
        return any(turned.values())

    def _looked(self, any_turned: Any) -> None:
        self._checking = False
        if any_turned:
            self.changed.emit()

    def _failed(self, error: Any) -> None:
        self._checking = False
        write_log(f"Looking for the saved files failed: {error}", "critical")

    def shutdown(self) -> None:
        """Stop looking, and let a look under way end."""
        self._timer.stop()
        self._runner.shutdown(3000)
