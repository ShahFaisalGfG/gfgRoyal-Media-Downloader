"""A file's own picture: its cover first, else a frame from inside the video, and the Library's cache of them."""

import base64
import subprocess
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QIODevice, QUrl
from PySide6.QtGui import QImage

from gfgmd.services import thumbnails
from gfgmd.services.thumbnails import ThumbnailCache, cache_file, picture_in_memory, picture_of, saved_file
from gfgmd.services.video_frame import PLACES

ABOUT = """  Duration: 00:00:{length}, start: 0.000000, bitrate: 1980 kb/s
  Stream #0:0[0x1](und): Video: h264, 640x360, 25 fps (default)
"""
COVER = "  Stream #0:2[0x0]: Video: mjpeg (Baseline), 300x300, 90k tbn (attached pic)\n"


@pytest.fixture
def ffmpeg(monkeypatch):
    """A stand-in for ffmpeg: what it says of the file, and which of its streams have a picture."""

    class Ffmpeg:
        about, empty, calls, near = ABOUT.format(length="42.00"), (), [], set()

    def run(command, **_options):
        if command[-2] == "-i":
            return subprocess.CompletedProcess(command, 1, b"", Ffmpeg.about.encode())
        start = command[command.index("-ss") + 1] if "-ss" in command else ""
        asked = (command[command.index("-map") + 1], start)
        Ffmpeg.calls.append(asked)
        if start:
            Ffmpeg.near.add("-noaccurate_seek" in command)
        assert command[-1] == "pipe:1"
        return subprocess.CompletedProcess(command, 0, b"" if asked in Ffmpeg.empty else b"jpeg", b"")

    Ffmpeg.calls, Ffmpeg.near = [], set()
    monkeypatch.setattr(thumbnails.subprocess, "run", run)
    return Ffmpeg


def test_a_video_shows_a_frame_from_inside_it(ffmpeg) -> None:
    """A long video's key frames are near enough; a short one may have a single key frame, so it is decoded up to the time."""
    ffmpeg.about = ABOUT.format(length="42.00").replace("00:00", "00:10")
    ffmpeg.empty = tuple(("0:V:0", f"{642 * place:.3f}") for place in (0.2, 0.35))
    assert picture_in_memory("ffmpeg", "V:/a.mp4", "video") == "data:image/jpeg;base64,anBlZw=="
    assert ffmpeg.calls[0] == ("0:V:0", "128.400") and ffmpeg.near == {True}
    ffmpeg.near.clear()
    ffmpeg.about = ABOUT.format(length="08.00")
    picture_of("ffmpeg", "V:/a.mp4", "video")
    assert ("0:V:0", "1.600") in ffmpeg.calls and ffmpeg.near == {False}


def test_its_own_cover_comes_first(ffmpeg) -> None:
    ffmpeg.about += COVER
    assert picture_of("ffmpeg", "V:/a.mp4", "video") == b"jpeg" and picture_of("ffmpeg", "V:/a.m4a", "audio") == b"jpeg"
    assert ffmpeg.calls == [("0:2", "")] * 2


def test_a_video_that_cant_seek_shows_its_first_frame_and_a_song_without_a_cover_nothing(ffmpeg) -> None:
    ffmpeg.empty = tuple(("0:V:0", f"{42 * place:.3f}") for place in PLACES)
    assert picture_of("ffmpeg", "V:/a.mp4", "video") == b"jpeg" and ffmpeg.calls[-1] == ("0:V:0", "")
    ffmpeg.calls.clear()
    assert picture_in_memory("ffmpeg", "V:/a.mp3", "audio") == "" and ffmpeg.calls == []


def test_a_saved_file_without_a_thumbnail_gets_its_own_picture_once(qapp, ffmpeg, tmp_path: Path) -> None:
    tool = [""]
    cache = ThumbnailCache(tmp_path, ffmpeg=lambda: tool[0])
    address = saved_file("C:\\Videos\\a: b.mp4", "video", 1_700_000_000.4)
    assert cache.localFor(address) == "" and ffmpeg.calls == []  # the download tools aren't there yet
    tool[0] = "ffmpeg"
    assert cache.localFor(address) == ""
    deadline = time.monotonic() + 60
    while cache.revision == 0 and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    kept = cache_file(tmp_path, address)
    assert kept.read_bytes() == b"jpeg" and cache.localFor(address) == QUrl.fromLocalFile(str(kept)).toString()
    assert ffmpeg.calls[0] == ("0:V:0", "8.400")
    cache.shutdown()


def test_a_saved_pictures_small_copy_outlives_it(qapp, tmp_path: Path) -> None:
    """Made without the download tools, and shown on once the picture is deleted."""
    photo = tmp_path / "a.png"
    picture = QImage(1200, 600, QImage.Format.Format_RGB32)
    picture.fill(0xFF336699)
    picture.save(str(photo))
    cache = ThumbnailCache(tmp_path / "cache")
    address = saved_file(str(photo), "photo", 1.0)
    assert cache.localFor(address) == ""
    deadline = time.monotonic() + 60
    while cache.revision == 0 and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    photo.unlink()
    assert QImage(QUrl(cache.localFor(address)).toLocalFile()).width() == 384
    cache.shutdown()


def test_a_vault_downloads_picture_stays_in_memory_until_its_vault_locks(qapp, monkeypatch, tmp_path: Path) -> None:
    picture = QImage(800, 450, QImage.Format.Format_RGB32)
    picture.fill(0xFF336699)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    picture.save(buffer, "PNG")
    asked, logged = [], []

    def read(url: str) -> bytes:
        asked.append(url)
        if "gone" in url:
            raise OSError("404 " + url)
        return bytes(buffer.data().data())
    monkeypatch.setattr(thumbnails, "read_image", read)
    monkeypatch.setattr(thumbnails, "write_log", lambda text, *_args, **_more: logged.append(text))
    cache = ThumbnailCache(tmp_path)
    url = "https://img.fake.test/secret.png"
    assert cache.privateFor(url) == "" and cache.privateFor("file:///C:/a.png") == ""
    cache.privateFor("https://img.fake.test/gone.png")
    deadline = time.monotonic() + 60
    while (cache.revision == 0 or not logged) and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    shown = QImage.fromData(base64.b64decode(cache.privateFor(url).split(",")[1]))
    assert (shown.width(), shown.height()) == (384, 216) and asked.count(url) == 1
    assert list(tmp_path.glob("*.img")) == [] and "fake.test" not in str(logged)
    cache.forget_private()
    assert cache._private == {}
    cache.shutdown()
