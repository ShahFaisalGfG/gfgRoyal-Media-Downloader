# speed_dial_ctrl.py - the tiles of a new tab's page: sites to open, with their icons

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from gfgmd.controllers.browser_tab import host_of
from gfgmd.core.sources import web_address
from gfgmd.models.list_model import DictListModel
from gfgmd.services.context import AppContext
from gfgmd.services.site_icons import FetchIcon, SiteIcons, fetch_icon

TILE_ROLES = ("dialId", "title", "address", "siteIcon")


class SpeedDialController(QObject):
    """The speed dial, which QML shows in every new tab."""

    iconsChanged = Signal()
    notice = Signal(str)

    def __init__(self, context: AppContext, parent: QObject | None = None, fetch: FetchIcon = fetch_icon) -> None:
        super().__init__(parent)
        self._store = context.store
        self._icons = SiteIcons(context.site_icons_dir, fetch, self)
        self._icons.changed.connect(self._show)
        self._tiles = DictListModel(TILE_ROLES, "dialId", self)
        self._revision = 0
        self._show()

    def _show(self) -> None:
        self._tiles.sync([{"dialId": row["id"], "title": row["title"], "address": row["address"],
                           "siteIcon": self.iconFor(row["address"])} for row in self._store.speed_dial()])
        self._revision += 1
        self.iconsChanged.emit()

    @Property(QObject, constant=True)
    def tiles(self) -> DictListModel:
        """The tiles, in their order."""
        return self._tiles

    @Property(int, notify=iconsChanged)
    def revision(self) -> int:
        """Bumped whenever a tile changes or an icon arrives."""
        return self._revision

    @Slot(str, result=str)
    @Slot(str, int, result=str)
    def iconFor(self, address: str, revision: int = 0) -> str:  # noqa: ARG002 - revision drives QML re-evaluation
        """The file with a site's icon, or ""; it never asks the site for one."""
        icon = self._icons.path(address)
        return QUrl.fromLocalFile(str(icon)).toString() if icon is not None else ""

    @Slot()
    def prepare(self) -> None:
        """The speed dial is on the screen: get the icons it misses."""
        self._icons.keep(row["address"] for row in self._store.speed_dial())

    @Slot(str, str, result=bool)
    def add(self, typed: str, title: str) -> bool:
        """Add a site at the end; False when what was typed isn't an address."""
        address = web_address(typed)
        if not address:
            return False
        added = self._store.add_dial(address, title.strip() or host_of(address))
        self.notice.emit("Added to the speed dial." if added else "Already on the speed dial.")
        self._changed()
        return True

    @Slot(str, int, result=bool)
    def holds(self, address: str, revision: int = 0) -> bool:  # noqa: ARG002 - revision drives QML re-evaluation
        """Whether an open page has a tile."""
        return bool(self._tiles_of(address))

    @Slot(str, str)
    def togglePage(self, address: str, title: str) -> None:
        """Add an open page, or take it off again; a site's first page is named after the site."""
        there = self._tiles_of(address)
        if not there:
            self.add(address, title if len(urlsplit(address).path) > 1 else "")
            return
        for dial in there:
            self._store.remove_dial(dial)
        self.notice.emit("Removed from the speed dial.")
        self._changed()

    def _tiles_of(self, address: str) -> list[int]:
        """The tiles that open a page."""
        return [row["dialId"] for row in self._tiles.rows() if _page_key(row["address"]) == _page_key(address)] if address else []

    @Slot(int, str, str, result=bool)
    def change(self, dial: int, typed: str, title: str) -> bool:
        """Change a tile's address and name; False when what was typed isn't an address."""
        address = web_address(typed)
        if not address:
            return False
        if not self._store.change_dial(dial, address, title.strip() or host_of(address)):
            self.notice.emit("Already on the speed dial.")
        self._changed()
        return True

    @Slot(int)
    def remove(self, dial: int) -> None:
        self._store.remove_dial(dial)
        self._changed()

    @Slot(int, int)
    def move(self, dial: int, step: int) -> None:
        """Move a tile a place on (1) or back (-1)."""
        order: list[Any] = [row["dialId"] for row in self._tiles.rows()]
        place = self._tiles.row_of(dial)
        if place >= 0 and 0 <= place + step < len(order):
            order.insert(place + step, order.pop(place))
            self._store.arrange_dials(order)
            self._show()

    def _changed(self) -> None:
        self._show()
        self.prepare()

    def shutdown(self) -> None:
        """Stop fetching icons."""
        self._icons.shutdown()


def _page_key(address: str) -> tuple[str, str, str]:
    """What tells one page from another: "http", "www.", and a last slash don't, nor does a place on the page."""
    parts = urlsplit(address)
    return host_of(address), parts.path.rstrip("/"), parts.query
