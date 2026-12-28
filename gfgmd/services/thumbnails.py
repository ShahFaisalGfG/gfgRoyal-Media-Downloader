# thumbnails.py - a disk cache of video thumbnails for the lists
#
# QML asks for a thumbnail with localFor(url, thumbnails.revision): a cached file comes back at
# once; otherwise "" comes back and a background fetch starts. Each finished fetch bumps
# `revision`, which re-evaluates those bindings so the image appears. Fetches use HTTPS only (through
# the app's proxy), stop at a size limit, and must decode as an image; the cache prunes itself to a
# size cap. A saved file without a thumbnail from its site gets its own cover, or a frame from inside the
# video (services/video_frame.py).

from __future__ import annotations

import base64
import hashlib
import os
import re
import subprocess
import urllib.request
from collections.abc import Callable
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import Property, QBuffer, QIODevice, QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QImage

from gfgmd.core import web
from gfgmd.core.platform import hidden_window_flags
from gfgmd.services.tasks import TaskRunner
from gfgmd.services.video_frame import SHORT_S, best_frame
from gfgmd.utils.logging import write_log

MAX_IMAGE_BYTES = 3 * 1024 * 1024
CACHE_LIMIT = 200 * 1024 * 1024
CACHE_TARGET = 150 * 1024 * 1024
_TIMEOUT_S = 15
_PICTURE_TIMEOUT_S = 30
# What ffmpeg says of a file: its length, and the stream that is its cover.
_LENGTH = re.compile(r"Duration: (\d+):(\d+):([\d.]+)")
_COVER = re.compile(r"Stream #0:(\d+)[^\n]*\(attached pic\)")
_SAVED = "picture:"
# How wide a picture made here is.
_PICTURE_WIDTH = 384


def cache_file(folder: Path, url: str) -> Path:
    """Where the cache keeps a thumbnail's image (it may not be fetched yet)."""
    return folder / (hashlib.sha1(url.encode("utf-8")).hexdigest() + ".img")


def read_image(url: str) -> bytes:
    """An image file's bytes, up to the size limit; raises on any failure."""
    request = urllib.request.Request(url, headers={"User-Agent": web.USER_AGENT})
    # Through the app's proxy; a redirect away from HTTPS is refused before it is followed.
    with web.open_url(request, _TIMEOUT_S) as response:
        data = response.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("image too large")
    return data


def fetch_image(url: str, target: Path) -> Path:
    """Download one image to target (written atomically); raises on any failure."""
    data = read_image(url)
    image = QImage()
    if not image.loadFromData(data):
        raise ValueError("not an image")
    temp = target.with_suffix(".tmp")
    temp.write_bytes(data)
    os.replace(temp, target)
    return target


def fetch_in_memory(url: str) -> str:
    """One image as a small data: address, never written to disk; raises on any failure."""
    image = QImage()
    if not image.loadFromData(read_image(url)):
        raise ValueError("not an image")
    if image.width() > _PICTURE_WIDTH:
        image = image.scaledToWidth(_PICTURE_WIDTH, Qt.TransformationMode.SmoothTransformation)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "JPEG"):  # type: ignore[call-overload]
        raise ValueError("not an image")
    return _data_address(bytes(buffer.data().data()))


def _data_address(picture: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(picture).decode("ascii")


def prune(folder: Path, limit: int = CACHE_LIMIT, target: int = CACHE_TARGET) -> int:
    """Delete the oldest cached images while the folder is over `limit`; returns files removed."""
    files = [entry for entry in folder.glob("*.img") if entry.is_file()]
    total = sum(entry.stat().st_size for entry in files)
    if total <= limit:
        return 0
    removed = 0
    for entry in sorted(files, key=lambda item: item.stat().st_mtime):
        if total <= target:
            break
        try:
            size = entry.stat().st_size
            entry.unlink()
            total -= size
            removed += 1
        except OSError:
            continue
    return removed


def _run_ffmpeg(ffmpeg: str, *arguments: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([ffmpeg, "-hide_banner", "-nostdin", *arguments], capture_output=True, check=False,
                          timeout=_PICTURE_TIMEOUT_S, creationflags=hidden_window_flags())


def _extracted(ffmpeg: str, path: str, stream: str, width: int, *start: str) -> bytes | None:
    """One picture of a file's stream from ffmpeg as a JPEG; None for none."""
    result = _run_ffmpeg(ffmpeg, "-v", "error", *start, "-i", path, "-map", stream, "-frames:v", "1",
                         "-fps_mode", "passthrough",  # else a key frame before the time asked for is dropped
                         "-vf", f"scale='min({width},iw)':-2", "-f", "mjpeg", "pipe:1")
    return result.stdout or None if result.returncode == 0 else None


def _frame_of(ffmpeg: str, path: str, width: int, seconds: float) -> bytes | None:
    """The frame that shows a video best, as a JPEG."""
    # In a long video the key frame before the time asked for is near enough, and much faster to get.
    near = () if seconds < SHORT_S else ("-noaccurate_seek",)

    def frame_at(at: float) -> bytes | None:
        return _extracted(ffmpeg, path, "0:V:0", width, *((*near, "-ss", f"{at:.3f}") if at else ()))
    return best_frame(seconds, frame_at, QImage.fromData)


def picture_of(ffmpeg: str, path: str, kind: str, width: int = 384) -> bytes:
    """A song's or video's own cover as a JPEG, else a frame from inside the video; b"" for none."""
    try:
        about = _run_ffmpeg(ffmpeg, "-i", path).stderr.decode("utf-8", "replace")
        cover = _COVER.search(about)
        length = _LENGTH.search(about)
        seconds = sum(float(part) * unit for part, unit in zip(length.groups(), (3600, 60, 1))) if length else 0.0
        picture = _extracted(ffmpeg, path, f"0:{cover[1]}", width) if cover else None
        if picture is None and kind == "video":
            picture = _frame_of(ffmpeg, path, width, seconds)
        return picture or b""
    except (OSError, subprocess.TimeoutExpired):
        pass  # no picture: the row keeps its icon
    return b""


def picture_in_memory(ffmpeg: str, path: str, kind: str, width: int = 384) -> str:
    """The same picture as a data: address, never written to disk; "" for none."""
    picture = picture_of(ffmpeg, path, kind, width)
    return _data_address(picture) if picture else ""


def saved_file(path: str, kind: str, finished: float) -> str:
    """The address `localFor` takes for a saved file that has no thumbnail from its site."""
    return f"{_SAVED}{kind}:{finished:.0f}:{path}"


def save_picture(ffmpeg: str, address: str, target: Path) -> Path:
    """Keep a saved file's own picture (a `saved_file` address) in the cache; raises when it has none."""
    kind, _finished, path = address.removeprefix(_SAVED).split(":", 2)
    temp = target.with_suffix(".tmp")
    if kind == "photo":
        photo = QImage(path)
        if photo.isNull():
            raise ValueError("not an image")
        if photo.width() > _PICTURE_WIDTH:
            photo = photo.scaledToWidth(_PICTURE_WIDTH, Qt.TransformationMode.SmoothTransformation)
        if not photo.save(str(temp), "PNG" if photo.hasAlphaChannel() else "JPEG"):  # type: ignore[call-overload]
            raise OSError("the picture couldn't be kept")
    else:
        data = picture_of(ffmpeg, path, kind)
        if not data:
            raise ValueError("no picture in the file")
        temp.write_bytes(data)
    os.replace(temp, target)
    return target


class ThumbnailCache(QObject):
    """Cached thumbnails for QML lists."""

    revisionChanged = Signal()

    def __init__(self, folder: Path, parent: QObject | None = None, ffmpeg: Callable[[], str] = str) -> None:
        super().__init__(parent)
        self._ffmpeg = ffmpeg  # where ffmpeg is, "" while it isn't there
        self._folder = folder
        self._folder.mkdir(parents=True, exist_ok=True)
        self._runner = TaskRunner(4, self)
        self._pending: set[str] = set()
        self._failed: set[str] = set()
        # The pictures of downloads for a vault, by address ("" while one is fetched, or when it can't be).
        self._private: dict[str, str] = {}
        self._revision = 0
        self._runner.start(prune, self._folder)

    @Property(int, notify=revisionChanged)
    def revision(self) -> int:
        """Bumped whenever a thumbnail arrives."""
        return self._revision

    def _path(self, url: str) -> Path:
        return cache_file(self._folder, url)

    @Slot(str, int, result=str)
    def localFor(self, url: str, revision: int = 0) -> str:  # noqa: ARG002 - revision drives QML re-evaluation
        """The cached file's URL, or "" while it is being fetched (or when it can't be)."""
        saved = url.startswith(_SAVED)
        if not saved and urlsplit(url).scheme != "https":
            return ""
        path = self._path(url)
        if path.is_file():
            return QUrl.fromLocalFile(str(path)).toString()
        if url not in self._pending and url not in self._failed:
            ffmpeg = self._ffmpeg() if saved else ""
            if saved and not ffmpeg and not url.startswith(f"{_SAVED}photo:"):
                return ""  # asked again once the download tools are there
            self._pending.add(url)
            self._runner.start(partial(save_picture, ffmpeg) if saved else fetch_image, url, path, on_done=lambda _path, u=url: self._arrived(u),
                               on_error=lambda message, u=url: self._missed(u, message))
        return ""

    @Slot(str, int, result=str)
    def privateFor(self, url: str, revision: int = 0) -> str:  # noqa: ARG002 - as in localFor
        """The picture of a download for a vault, kept in memory only; "" while it is being fetched."""
        if urlsplit(url).scheme != "https":
            return ""
        if url not in self._private:
            self._private[url] = ""
            self._runner.start(fetch_in_memory, url, on_done=lambda picture, u=url: self._private_arrived(u, picture),
                               on_error=self._private_missed)
        return self._private[url]

    @staticmethod
    def _private_missed(_message: str) -> None:
        write_log("A vault download's thumbnail couldn't be loaded", "general")  # not which one

    def _private_arrived(self, url: str, picture: str) -> None:
        if url in self._private:  # else the vault locked meanwhile
            self._private[url] = picture
            self._revision += 1
            self.revisionChanged.emit()

    @Slot()
    def forget_private(self) -> None:
        """A vault locked: its downloads' pictures go."""
        self._private.clear()

    def _arrived(self, url: str) -> None:
        self._pending.discard(url)
        self._revision += 1
        self.revisionChanged.emit()

    def _missed(self, url: str, message: str) -> None:
        self._pending.discard(url)
        self._failed.add(url)
        write_log(f"Thumbnail not loaded ({message}): {url}", "general")

    def shutdown(self) -> None:
        """Stop pending fetches."""
        self._runner.shutdown(1000)
