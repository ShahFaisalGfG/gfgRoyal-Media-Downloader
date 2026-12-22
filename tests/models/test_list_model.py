"""The keyed list model: a new order arrives as row moves (QML keeps its rows and place), not a reset."""

import random

import pytest

from gfgmd.models.list_model import MAX_MOVES, DictListModel, move_plan


def rows(keys: list[str]) -> list[dict]:
    return [{"key": key, "title": key.upper()} for key in keys]


class Recorded(DictListModel):
    """The model, noting each move and reset it signals."""

    def __init__(self) -> None:
        super().__init__(("key", "title"), "key")
        self.events: list[str] = []
        self.rowsMoved.connect(lambda *_args: self.events.append("move"))
        self.modelReset.connect(lambda: self.events.append("reset"))


@pytest.fixture
def model(qapp) -> Recorded:
    return Recorded()


def keys_of(model: DictListModel) -> list[str]:
    return [row["key"] for row in model.rows()]


@pytest.mark.parametrize("before, after, moves", [
    ("abcdef", "eabcdf", 1),   # one row to the top
    ("eabcdf", "abcdef", 1),   # and back down
    ("abcdef", "defabc", 3),   # a block of three passing a block of three
    ("aBBBBBc", "BBBBBac", 1),  # one row passing a long block moves alone
    ("BBBBBac", "aBBBBBc", 1),
])
def test_a_new_order_takes_the_fewest_row_moves(before, after, moves):
    plan = move_plan(list(before), list(after))
    assert len(plan) == moves
    keys = list(before)
    for source, target in plan:
        keys.insert(target, keys.pop(source))
    assert keys == list(after)


def test_sync_moves_rows_and_keeps_every_value(model: Recorded):
    model.sync(rows(list("abcdef")))
    model.events.clear()
    model.sync(rows(list("ebacdf")))
    assert keys_of(model) == list("ebacdf") and model.events == ["move", "move"]
    assert [model.row_of(key) for key in "ebacdf"] == list(range(6))
    assert model.get(0) == {"key": "e", "title": "E"}


def test_sync_resets_only_for_a_wholesale_reorder(model: Recorded):
    keys = [f"k{n}" for n in range(3 * MAX_MOVES)]
    model.sync(rows(keys))
    model.events.clear()
    model.sync(rows(keys[1::2] + keys[::2]))
    assert model.events == ["reset"] and keys_of(model) == keys[1::2] + keys[::2]


def test_sync_reaches_any_order_with_rows_coming_and_going(model: Recorded):
    shuffle = random.Random(7)
    pool = [f"k{n}" for n in range(40)]
    for _ in range(200):
        wanted = shuffle.sample(pool, shuffle.randint(0, len(pool)))
        if shuffle.random() < 0.5:  # half the rounds move one row, as a live list does
            wanted = keys_of(model)
            if wanted:
                wanted.insert(shuffle.randrange(len(wanted) + 1), wanted.pop(shuffle.randrange(len(wanted))))
        model.sync(rows(wanted))
        assert keys_of(model) == wanted
        assert all(model.row_of(key) == place for place, key in enumerate(wanted))
