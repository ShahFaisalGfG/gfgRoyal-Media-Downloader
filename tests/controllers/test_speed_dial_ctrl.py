"""The speed dial's tiles and their icons, which only come from the sites themselves."""

import time

import pytest

from gfgmd.controllers.speed_dial_ctrl import SpeedDialController
from gfgmd.core.speed_dial import START_PAGES
from gfgmd.services.context import AppContext


@pytest.fixture
def context(tmp_path):
    context = AppContext(tmp_path / "local")
    yield context
    context.close()


def wait_for(qapp, condition, timeout=10.0):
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
    dial.addPage("https://b.test/", "B - the best films")
    dial.addPage("https://b.test/film", "A film")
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


def test_an_icon_is_asked_for_once_and_goes_with_its_tile(qapp, context):
    asked = []

    def fetch(address, target):
        asked.append(address)
        if "vimeo" not in address:
            return False
        target.write_bytes(b"icon")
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
    assert dial.iconFor("https://vimeo.com/1") == ""
    dial.shutdown()
