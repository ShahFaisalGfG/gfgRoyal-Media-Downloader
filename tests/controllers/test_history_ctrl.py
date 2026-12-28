# Tests for the Browser's history: listed by day, searched, and forgotten.

import itertools
from datetime import date, datetime

import pytest

from gfgmd.controllers.history_ctrl import HistoryController, day_name
from gfgmd.services.context import AppContext


def test_days_are_named_as_people_do():
    today = date(2027, 1, 2)
    assert [day_name(day, today) for day in (today, date(2027, 1, 1), date(2026, 12, 31))] == [
        "Today", "Yesterday", "Thursday, 31 December 2026"]
    assert day_name(date(2026, 3, 4), date(2026, 12, 26)) == "Wednesday, 4 March"


@pytest.fixture
def context(tmp_path):
    context = AppContext(tmp_path / "local")
    yield context
    context.close()


@pytest.fixture
def history(qapp, context, monkeypatch):
    times = itertools.count(datetime.now().replace(hour=0, minute=0, second=0).timestamp())
    monkeypatch.setattr("gfgmd.core.store.time.time", lambda: next(times))
    for name in ("harbour", "garden", "harbour-2"):
        context.store.note_visit(f"https://site.test/{name}", name.title())
    context.store.note_visit("https://site.test/untitled", "")
    context.store.note_visit("https://site.test/garden", "Garden")  # opened again, so it is the latest
    return HistoryController(context)


def addresses(history):
    return [row["address"].rsplit("/", 1)[1] for row in history.pages.rows()]


def test_the_latest_page_comes_first_and_words_narrow_the_list(history):
    history.find("")
    assert addresses(history) == ["garden", "untitled", "harbour-2", "harbour"]
    assert {row["day"] for row in history.pages.rows()} == {"Today"}
    assert history.pages.rows()[1]["title"] == "https://site.test/untitled"
    history.find("harb site.test")
    assert addresses(history) == ["harbour-2", "harbour"]


def test_a_page_and_the_whole_history_are_forgotten(history, context):
    cleared = []
    history.cleared.connect(lambda: cleared.append(True))
    history.find("")
    history.forget(["https://site.test/untitled"])
    assert addresses(history) == ["garden", "harbour-2", "harbour"] and not cleared
    assert "https://site.test/untitled" not in [row["address"] for row in context.store.visits("", 9)]
    history.clear()
    assert history.pages.count == 0 and context.store.visits("", 9) == [] and cleared
    history.find("")
    assert history.pages.count == 0
