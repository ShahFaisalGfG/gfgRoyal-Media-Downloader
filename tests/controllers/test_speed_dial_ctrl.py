"""The speed dial's tiles and their icons, which only come from the sites themselves."""

import io
import os
import struct
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QByteArray
from PySide6.QtGui import QImage

from gfgmd.controllers.speed_dial_ctrl import SpeedDialController
from gfgmd.core.speed_dial import START_PAGES
from gfgmd.services import site_icons
from gfgmd.services.context import AppContext
from gfgmd.services.site_icons import largest_picture


@pytest.fixture
def context(tmp_path):
    context = AppContext(tmp_path / "local")
    yield context
    context.close()


def wait_for(qapp, condition, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def test_tiles_are_added_changed_moved_and_removed(qapp, context):
    dial, said = SpeedDialController(context, fetch=lambda _address, _target: False), []
    dial.notice.connect(said.append)
    assert not dial.add("two words", "") and not dial.add("javascript:alert(1)", "")
    assert dial.add("a.test/films", "") and dial.add("https://a.test/films", "Again")
    dial.togglePage("https://b.test/", "B - the best films")
    dial.togglePage("https://b.test/film", "A film")
    rows = dial.tiles.rows()[len(START_PAGES):]
    assert [(row["title"], row["address"]) for row in rows] == [
        ("a.test", "https://a.test/films"), ("b.test", "https://b.test/"), ("A film", "https://b.test/film")]
    assert said == ["Added to the speed dial.", "Already on the speed dial.", "Added to the speed dial.", "Added to the speed dial."]
    first = dial.tiles.get(0)["dialId"]
    dial.move(first, -1)
    dial.move(first, 1)
    assert dial.tiles.row_of(first) == 1
    assert not dial.change(first, "", "Nothing") and dial.change(first, "c.test", " C ")
    assert dial.tiles.get(1)["title"] == "C" and dial.tiles.get(1)["address"] == "https://c.test"
    dial.remove(first)
    assert dial.tiles.row_of(first) == -1 and len(context.store.speed_dial()) == len(START_PAGES) + 2
    dial.shutdown()


def test_the_heart_puts_a_page_on_the_speed_dial_and_takes_it_off(qapp, context):
    dial, said = SpeedDialController(context, fetch=lambda _address, _target: False), []
    dial.notice.connect(said.append)
    assert not dial.holds("https://a.test/film?v=1") and not dial.holds("")
    dial.togglePage("https://a.test/film?v=1", "A film")
    assert dial.holds("https://www.a.test/film/?v=1#part") and not dial.holds("https://a.test/film?v=2")
    assert dial.holds(START_PAGES[0][1])
    dial.togglePage("https://www.a.test/film?v=1", "A film")
    assert not dial.holds("https://a.test/film?v=1") and len(context.store.speed_dial()) == len(START_PAGES)
    assert said == ["Added to the speed dial.", "Removed from the speed dial."]
    dial.shutdown()


def test_an_icon_is_asked_for_once_and_goes_with_its_tile(qapp, context):
    asked = []

    def fetch(address, target):
        asked.append(address)
        if "vimeo" not in address:
            return False
        QImage(120, 120, QImage.Format.Format_ARGB32).save(str(target), "PNG")
        return True

    for row in context.store.speed_dial()[2:]:
        if "vimeo" not in row["address"]:
            context.store.remove_dial(row["id"])
    dial = SpeedDialController(context, fetch=fetch)
    assert asked == [] and dial.iconFor("https://vimeo.com/1") == ""  # nothing before the speed dial is seen
    dial.prepare()
    dial.prepare()
    assert wait_for(qapp, lambda: dial.iconFor("https://vimeo.com/1", dial.revision) and len(list(context.site_icons_dir.glob("*.none"))) == 2)
    dial.prepare()
    assert len(asked) == 3
    dial.remove(dial.tiles.get(2)["dialId"])
    # A virus scanner may hold the new file for a moment; then it goes the next time.
    assert wait_for(qapp, lambda: dial.prepare() or dial.iconFor("https://vimeo.com/1") == "")
    dial.shutdown()


def test_an_old_icon_in_use_does_not_stop_the_others(qapp, context, monkeypatch):
    def held(path, missing_ok=False):
        raise PermissionError(13, "in use", str(path))

    context.site_icons_dir.mkdir(parents=True, exist_ok=True)
    old = context.site_icons_dir / "old.example.png"
    old.write_bytes(b"")
    asked = []
    dial = SpeedDialController(context, fetch=lambda address, target: bool(asked.append(address)))
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", held)
        dial.prepare()
    assert old.exists() and wait_for(qapp, lambda: len(asked) == dial.tiles.rowCount())
    dial.prepare()
    assert not old.exists()
    dial.shutdown()


def test_a_small_icon_is_asked_for_again_later_and_an_old_file_goes(qapp, context):
    asked = []

    def fetch(address, target):
        asked.append(address)
        return QImage(32, 32, QImage.Format.Format_ARGB32).save(str(target), "PNG")

    for row in context.store.speed_dial()[1:]:
        context.store.remove_dial(row["id"])
    context.site_icons_dir.mkdir(parents=True, exist_ok=True)
    old = context.site_icons_dir / "www.youtube.com.img"
    old.write_bytes(b"from the version before")
    dial = SpeedDialController(context, fetch=fetch)
    dial.prepare()
    missing = context.site_icons_dir / "www.youtube.com.none"
    assert wait_for(qapp, missing.is_file)
    assert dial.iconFor("https://www.youtube.com/") and not old.exists()  # a small icon is shown meanwhile
    dial.prepare()
    assert len(asked) == 1
    os.utime(missing, (0, 0))
    dial.prepare()
    assert wait_for(qapp, lambda: len(asked) == 2)
    dial.shutdown()


def png(side):
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image = QImage(side, side, QImage.Format.Format_ARGB32)
    image.fill(0xFFCC0000)
    image.save(buffer, "PNG")
    return data.data()


def ico(*sides):
    pictures, place = [png(side) for side in sides], 6 + 16 * len(sides)
    entries = b""
    for side, picture in zip(sides, pictures, strict=True):
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(picture), place)
        place += len(picture)
    return struct.pack("<HHH", 0, 1, len(sides)) + entries + b"".join(pictures)


def test_the_largest_picture_of_an_icon_file_is_used():
    assert largest_picture(ico(16, 32, 48)).width() == 48
    assert largest_picture(b"<html>").isNull()


@pytest.mark.parametrize(("files", "width"), [
    ({"/192.png": png(32), "/apple-touch-icon.png": png(180), "/favicon.ico": ico(16, 48)}, 180),  # said to be 192 wide
    ({"/192.png": png(32), "/favicon.ico": ico(16, 48)}, 48),
    ({}, 0),
])
def test_an_icon_is_as_sharp_as_the_site_has(monkeypatch, tmp_path, files, width):
    page = io.BytesIO(b'<link rel="icon" sizes="192x192" href="/192.png">')
    page.geturl = lambda: "https://site.test/"
    monkeypatch.setattr(site_icons.web, "open_url", lambda _request, _timeout: page)

    def read(link):
        if (path := link.removeprefix("https://site.test")) not in files:
            raise OSError("404")
        return files[path]

    monkeypatch.setattr(site_icons, "read_image", read)
    target = tmp_path / "site.test.png"
    assert site_icons.fetch_icon("https://site.test/", target) is (width > 0)
    assert QImage(str(target)).width() == width
    assert [kept.name for kept in tmp_path.iterdir()] == (["site.test.png"] if width else [])
