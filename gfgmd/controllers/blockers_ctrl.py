# blockers_ctrl.py - ad and tracker blocking on the Browser page: the switch, the sites it is off for, and updates
#
# The blockers are fetched when the Browser is first used, and looked after from then on: at every start and every
# three hours, whether or not Preferences > Tools updates tools by itself, because sites change to get around them.

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import date
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from gfgmd.core import blockers
from gfgmd.core.blockers import BLOCKERS, Blocker, Update
from gfgmd.services.blocker_setup import Wanted
from gfgmd.services.context import AppContext
from gfgmd.services.tasks import TaskRunner
from gfgmd.utils.logging import write_log
from gfgmd.utils.settings import load_settings, save_settings

FIRST_CHECK_MS = 20_000
CHECK_MS = 3 * 3600 * 1000
# After a check that failed (offline, mostly) or had to wait for a connection that isn't metered.
RETRY_MS = 10 * 60 * 1000

_FAILED = "Couldn't check for blocker updates. Check your internet connection and try again."

Updater = Callable[..., Update]


class BlockersController(QObject):
    """Whether the Browser blocks ads and trackers, where, and with which versions."""

    changed = Signal()
    wantedChanged = Signal()  # running browsers have to block differently
    notice = Signal(str)

    def __init__(self, context: AppContext, hold_updates: Callable[[], bool], parent: QObject | None = None,
                 updater: Updater = blockers.update) -> None:
        super().__init__(parent)
        self._root = context.blockers_root
        self._hold_updates = hold_updates
        self._updater = updater  # tests pass a stand-in
        self._runner = TaskRunner(1, self)
        self._cancel = threading.Event()
        self._installed = blockers.installed(self._root)
        self._private_allowed: tuple[str, ...] | None = None  # Incognito's own list, once it differs
        self._busy = self._asked = False
        self._on, self._allowed = self._read()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._check)
        if self._installed:
            self._timer.start(FIRST_CHECK_MS)

    @staticmethod
    def _read() -> tuple[bool, tuple[str, ...]]:
        prefs = load_settings().get("browser", {})
        return bool(prefs.get("block_ads", True)), tuple(str(site) for site in prefs.get("allowed_sites", []))

    # ── For the Browser ───────────────────────────────────────────────────

    @property
    def on(self) -> bool:
        """Whether sites are blocked at all."""
        return self._on

    @property
    def ready(self) -> bool:
        """True once both blockers are on this PC."""
        return len(self._installed) == len(BLOCKERS)

    @property
    def busy(self) -> bool:
        return self._busy

    def wanted(self, private: bool) -> Wanted:
        """How a mode's browser has to block."""
        return Wanted(tuple(self._installed), self._on, self._sites(private))

    def _sites(self, private: bool) -> tuple[str, ...]:
        return self._private_allowed if private and self._private_allowed is not None else self._allowed

    def allows(self, site: str, private: bool) -> bool:
        """Whether ads are let through on a site."""
        return any(_covers(allowed, site) for allowed in self._sites(private))

    def allow(self, site: str, allowed: bool, private: bool) -> None:
        """Let a site's ads through, or block them again. What is chosen in Incognito is forgotten with it."""
        sites = [other for other in self._sites(private) if not _covers(other, site)]
        if allowed:
            sites.append(site)
        if private:
            self._private_allowed = tuple(sites)
        else:
            self._save_allowed(sites)
        self.changed.emit()
        self.wantedChanged.emit()

    def forget_private(self) -> None:
        """Incognito has ended."""
        self._private_allowed = None

    def needed(self) -> None:
        """A browser starts: fetch the blockers if they aren't here."""
        if self._on and not self.ready and not self._busy:
            self._update()

    def refused(self, names: tuple[str, ...]) -> None:
        """The browser couldn't load these versions: go back to the ones before."""
        went_back = [name for name in names if blockers.refuse(self._root, name)]
        write_log(f"The browser refused the blockers {', '.join(names)}; back to the last version of {len(went_back)}",
                  "critical")
        if went_back:
            self._installed = blockers.installed(self._root)
            self.changed.emit()
            self.wantedChanged.emit()

    # ── Preferences ───────────────────────────────────────────────────────

    @Property(list, notify=changed)
    def allowedSites(self) -> list[str]:
        """The sites whose ads are let through."""
        return list(self._allowed)

    @Property(str, notify=changed)
    def versions(self) -> str:
        """Each blocker's version ("" before they are here)."""
        return "\n".join(f"{blocker.label} {blocker.version}  ·  {_when(blocker)}" for blocker in self._installed)

    @Property(bool, notify=changed)
    def updating(self) -> bool:
        return self._busy

    @Slot(str)
    def blockAgain(self, site: str) -> None:
        """Take a site off the list."""
        self._save_allowed([other for other in self._allowed if other != site])
        self.changed.emit()
        self.wantedChanged.emit()

    @Slot()
    def checkNow(self) -> None:
        """Check for updates: its outcome is told."""
        self._asked = True
        if not self._busy:
            self._update()

    @Slot()
    def preferencesChanged(self) -> None:
        now = self._read()
        if now != (self._on, self._allowed):
            self._on, self._allowed = now
            self.changed.emit()
            self.wantedChanged.emit()

    def _save_allowed(self, sites: list[str]) -> None:
        self._allowed = tuple(sites)
        settings = load_settings()
        settings["browser"]["allowed_sites"] = sites
        save_settings(settings)

    # ── Updates ───────────────────────────────────────────────────────────

    def _check(self) -> None:
        """The time for a check has come."""
        if self._busy:
            return
        if not self._on:
            self._timer.start(CHECK_MS)
        elif self.ready and self._hold_updates():
            self._timer.start(RETRY_MS)
        else:
            self._update()

    def _update(self) -> None:
        self._busy = True
        self._timer.stop()
        self._runner.start(self._updater, self._root, self._cancel, on_done=self._updated,
                           on_error=lambda message: self._updated(Update(failures=(message,))))
        self.changed.emit()

    def _updated(self, result: Update) -> None:
        self._busy = False
        self._installed = blockers.installed(self._root)
        for failure in result.failures:
            write_log(f"A blocker couldn't be updated: {failure}", "critical")
        self._timer.start(RETRY_MS if result.failures else CHECK_MS)
        if self._asked:
            self._asked = False
            self.notice.emit(_FAILED if result.failures else "The ad blockers are updated." if result.changed
                             else "The ad blockers are up to date.")
        self.changed.emit()
        if result.changed:
            write_log("Ad blockers updated: " + ", ".join(result.changed), "general")
            self.wantedChanged.emit()

    def shutdown(self) -> None:
        """Stop a download; it goes on from where it was the next time."""
        self._timer.stop()
        self._cancel.set()
        self._runner.shutdown(3000)


def _covers(allowed: str, site: str) -> bool:
    """Whether a site is an allowed one, or a part of it."""
    return site == allowed or site.endswith(f".{allowed}")


def _when(blocker: Blocker) -> str:
    try:
        day = date.fromisoformat(blocker.updated)
    except ValueError:
        return "installed"
    days = (date.today() - day).days
    return "updated today" if days <= 0 else "updated yesterday" if days == 1 else f"updated {day:%b} {day.day}, {day.year}"
