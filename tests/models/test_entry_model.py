"""A list's videos to choose from: whether any has a cover, which gives every row room for one."""

from gfgmd.core.analyze import Entry
from gfgmd.models.entry_model import EntryModel


def entry(number: int, thumbnail: str = "") -> Entry:
    return Entry(f"v{number}", f"Video {number}", number, 60, f"https://site.test/{number}", thumbnail=thumbnail)


def test_rows_have_room_for_covers_once_one_arrives(qapp):
    model, told = EntryModel(), []
    model.selectionChanged.connect(lambda: told.append(model.hasThumbnails))
    model.start(set())
    model.extend([entry(1)])
    assert model.hasThumbnails is False
    model.extend([entry(2, "https://site.test/2.jpg")])
    assert model.hasThumbnails and told[-1] is True
    model.load([entry(3)], set())
    assert model.hasThumbnails is False


def test_a_cover_learned_later_is_shown_and_told(qapp):
    model, told = EntryModel(), []
    model.load([entry(1)], set())
    model.selectionChanged.connect(lambda: told.append(model.hasThumbnails))
    model.refresh([entry(1, "https://site.test/1.jpg")])
    assert told == [True] and model.get(0)["thumbnail"] == "https://site.test/1.jpg"
