"""The order of the Browser page's tabs, and which is in front."""

from gfgmd.core.tabs import SET_COLORS, TabGroup, TabSet, next_color


def group(*tabs: str) -> TabGroup[str]:
    made: TabGroup[str] = TabGroup()
    for tab in tabs:
        made.add(tab)
    return made


def test_a_link_opens_beside_its_tab():
    tabs = group("a", "b")
    tabs.add("c", beside="a")
    tabs.add("d", beside="gone")
    assert tabs.tabs == ["a", "c", "b", "d"] and tabs.front == "a"


def test_closing_shows_the_tab_that_opened_it_or_the_neighbour():
    tabs = group("a", "b", "c", "d")
    tabs.show("d")
    tabs.remove("d", opener="a")
    assert tabs.front == "a"
    tabs.remove("a", opener="d")
    assert tabs.front == "b"
    tabs.show("c")
    tabs.remove("b")
    assert tabs.front == "c"
    tabs.remove("c")
    assert tabs.tabs == [] and tabs.front is None


def test_restored_tabs_go_before_the_ones_there():
    tabs = group("new")
    tabs.add_first(["a", "b"])
    assert tabs.tabs == ["a", "b", "new"] and tabs.front == "new"
    tabs.show("gone")
    assert tabs.front == "new"


def test_a_groups_tabs_stand_together():
    tabs = group("a", "b1", "c", "b2", "d")
    tabs.gather(lambda tab: 1 if tab[0] == "b" else 0)
    assert tabs.tabs == ["a", "b1", "b2", "c", "d"]
    tabs.move(["d", "a"], beside="b1")
    assert tabs.tabs == ["b1", "a", "d", "b2", "c"] and tabs.front == "a"


def test_groups_made_one_after_the_other_look_different():
    made: list[TabSet] = []
    for key in range(1, SET_COLORS + 2):
        made.append(TabSet(key, color=next_color(made)))
    assert [known.color for known in made] == [*range(SET_COLORS), 0]
