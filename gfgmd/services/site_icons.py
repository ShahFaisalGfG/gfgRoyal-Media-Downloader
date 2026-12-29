# site_icons.py - the icons of the sites on the speed dial
#
# An icon is asked of the site itself, once, without cookies: a service that hands out icons would learn
# which sites are on the speed dial. One a site doesn't have, or only a small one, is asked for again
# after a week.

from __future__ import annotations

import contextlib
import os
import time
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QBuffer, QByteArray, QObject, Signal
from PySide6.QtGui import QImage, QImageReader, QImageWriter

from gfgmd.core import web
from gfgmd.core.speed_dial import SHARP, icon_links
from gfgmd.services.tasks import TaskRunner
from gfgmd.services.thumbnails import read_image
from gfgmd.utils.logging import write_log

_TIMEOUT_S = 10
_MAX_PAGE_BYTES = 1024 * 1024
_RETRY_S = 7 * 86_400
# Pages name their large icons to a phone, for its home screen; to a PC some name only a tab's.
_PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1"

FetchIcon = Callable[[str, Path], bool]


def fetch_icon(address: str, target: Path) -> bool:
    """On the pool: save the sharpest icon the page at `address` names; False when none can be read."""
    page, html = address, ""
    try:
        with web.open_url(urllib.request.Request(address, headers={"User-Agent": _PHONE}), _TIMEOUT_S) as answer:
            page, html = answer.geturl(), answer.read(_MAX_PAGE_BYTES).decode("utf-8", "replace")
    except (OSError, ValueError) as error:
        write_log(f"A site's page couldn't be read for its icon: {type(error).__name__}", "general")
    best = QImage()
    for link in icon_links(html, page):
        try:
            icon = largest_picture(read_image(link))
        except (OSError, ValueError):
            continue
        # What a page says of an icon's size isn't always so.
        if icon.width() > best.width():
            best = icon
        if best.width() >= SHARP:
            break
    temp = target.with_suffix(".tmp")
    if best.isNull() or not QImageWriter(str(temp), b"png").write(best):
        return False
    os.replace(temp, target)
    return True


def largest_picture(data: bytes) -> QImage:
    """The largest picture in an image file: an .ico holds one icon in several sizes, often the smallest first."""
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QBuffer.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    best = reader.read()
    for number in range(1, reader.imageCount()):
        if reader.jumpToImage(number) and (picture := reader.read()).width() > best.width():
            best = picture
    return best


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
        icon = self._folder / f"{site}.png"
        return icon if site and icon.is_file() else None

    def keep(self, addresses: Iterable[str]) -> None:
        """Get the icons these sites still miss, or have only small, and delete those of others."""
        wanted = {_site(address): address for address in addresses if address.startswith("https://")}
        self._folder.mkdir(parents=True, exist_ok=True)
        for kept in self._folder.iterdir():
            if kept.stem not in wanted or kept.suffix not in (".png", ".none", ".tmp"):
                with contextlib.suppress(PermissionError):  # another program, such as a virus scanner, is reading it: next time
                    kept.unlink(missing_ok=True)
        for site, address in wanted.items():
            if site not in self._pending and not self._sharp(address) and not self._tried(site):
                self._pending.add(site)
                self._runner.start(self._fetch, address, self._folder / f"{site}.png",
                                   on_done=lambda found, address=address: self._fetched(address, found),
                                   on_error=lambda _message, address=address: self._fetched(address, False))

    def _sharp(self, address: str) -> bool:
        icon = self.path(address)
        return icon is not None and QImageReader(str(icon)).size().width() >= SHARP

    def _tried(self, site: str) -> bool:
        missing = self._folder / f"{site}.none"
        return missing.is_file() and time.time() - missing.stat().st_mtime < _RETRY_S

    def _fetched(self, address: str, found: bool) -> None:
        self._pending.discard(_site(address))
        if found:
            self.changed.emit()
        if not self._sharp(address):
            (self._folder / f"{_site(address)}.none").write_bytes(b"")

    def shutdown(self) -> None:
        """Stop pending fetches."""
        self._runner.shutdown(1000)


def _site(address: str) -> str:
    """The name a site's icon is kept under: its server."""
    host = (urlsplit(address).hostname or "").lower()
    return "".join(letter for letter in host if letter.isalnum() or letter in ".-")
