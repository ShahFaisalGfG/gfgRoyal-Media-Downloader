# site_icons.py - the icons of the sites on the speed dial
#
# An icon is asked of the site itself, once, without cookies: a service that hands out icons would learn
# which sites are on the speed dial. One a site doesn't have is asked for again after a week.

from __future__ import annotations

import time
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, Signal

from gfgmd.core import web
from gfgmd.core.speed_dial import icon_links
from gfgmd.services.tasks import TaskRunner
from gfgmd.services.thumbnails import fetch_image
from gfgmd.utils.logging import write_log

_TIMEOUT_S = 10
_MAX_PAGE_BYTES = 1024 * 1024
_RETRY_S = 7 * 86_400

FetchIcon = Callable[[str, Path], bool]


def fetch_icon(address: str, target: Path) -> bool:
    """On the pool: save the best icon the page at `address` names; False when none can be read."""
    page, html = address, ""
    try:
        with web.open_url(urllib.request.Request(address, headers={"User-Agent": web.USER_AGENT}), _TIMEOUT_S) as answer:
            page, html = answer.geturl(), answer.read(_MAX_PAGE_BYTES).decode("utf-8", "replace")
    except (OSError, ValueError) as error:
        write_log(f"A site's page couldn't be read for its icon: {type(error).__name__}", "general")
    for link in icon_links(html, page):
        try:
            fetch_image(link, target)
            return True
        except (OSError, ValueError):
            continue
    return False


class SiteIcons(QObject):
    """The icons there are, kept by site."""

    changed = Signal()

    def __init__(self, folder: Path, fetch: FetchIcon = fetch_icon, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._folder = folder
        self._fetch = fetch  # tests pass a stand-in
        self._runner = TaskRunner(3, self)
        self._pending: set[str] = set()

    def path(self, address: str) -> Path | None:
        """A site's icon, if there is one."""
        site = _site(address)
        icon = self._folder / f"{site}.img"
        return icon if site and icon.is_file() else None

    def keep(self, addresses: Iterable[str]) -> None:
        """Get the icons these sites still miss, and delete those of others."""
        wanted = {_site(address): address for address in addresses if address.startswith("https://")}
        self._folder.mkdir(parents=True, exist_ok=True)
        for kept in self._folder.iterdir():
            if kept.stem not in wanted:
                kept.unlink(missing_ok=True)
        for site, address in wanted.items():
            if site not in self._pending and self.path(address) is None and not self._tried(site):
                self._pending.add(site)
                self._runner.start(self._fetch, address, self._folder / f"{site}.img",
                                   on_done=lambda found, site=site: self._fetched(site, found),
                                   on_error=lambda _message, site=site: self._fetched(site, False))

    def _tried(self, site: str) -> bool:
        missing = self._folder / f"{site}.none"
        return missing.is_file() and time.time() - missing.stat().st_mtime < _RETRY_S

    def _fetched(self, site: str, found: bool) -> None:
        self._pending.discard(site)
        if found:
            self.changed.emit()
        else:
            (self._folder / f"{site}.none").write_bytes(b"")

    def shutdown(self) -> None:
        """Stop pending fetches."""
        self._runner.shutdown(1000)


def _site(address: str) -> str:
    """The name a site's icon is kept under: its server."""
    host = (urlsplit(address).hostname or "").lower()
    return "".join(letter for letter in host if letter.isalnum() or letter in ".-")
