# history_ctrl.py - the pages opened on the Browser page in Normal: listed by day, searched, and forgotten

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from gfgmd.core.store import MAX_VISITS
from gfgmd.models.list_model import DictListModel
from gfgmd.services.context import AppContext

PAGE_ROLES = ("address", "title", "day", "time")


def day_name(day: date, today: date) -> str:
    """A day as the history's headings name it: Today, Yesterday, or its date."""
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return f"{day:%A}, {day.day} {day:%B}" + ("" if day.year == today.year else f" {day.year}")


class HistoryController(QObject):
    """The Browser's history, which Incognito leaves no trace in."""

    # Everything was forgotten here, so the tabs that can be opened again are to be forgotten too.
    cleared = Signal()

    def __init__(self, context: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._store = context.store
        self._pages = DictListModel(PAGE_ROLES, "address", self)

    @Property(QObject, constant=True)
    def pages(self) -> DictListModel:
        """The pages last searched for, the latest first."""
        return self._pages

    @Slot(str)
    def find(self, words: str) -> None:
        """List the pages whose address or title holds every one of these words ("" for all of them)."""
        today = date.today()
        self._pages.reset(_row(record, today) for record in self._store.latest_visits(words, MAX_VISITS))

    @Slot("QVariantList")
    def forget(self, addresses: list[str]) -> None:
        """Take pages out of the history."""
        gone = set(addresses)
        self._store.forget_visits(gone)
        self._pages.sync([row for row in self._pages.rows() if row["address"] not in gone])

    @Slot()
    def clear(self) -> None:
        """Forget every page; sign-ins and site data stay."""
        self._store.clear_visits()
        self._pages.reset([])
        self.cleared.emit()


def _row(record: dict[str, Any], today: date) -> dict[str, str]:
    opened = datetime.fromtimestamp(record["updated"])
    return {"address": record["address"], "title": record["title"] or record["address"],
            "day": day_name(opened.date(), today), "time": f"{opened:%H:%M}"}
