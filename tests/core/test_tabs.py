"""The order of the Browser page's tabs, and which is in front."""

from gfgmd.core.tabs import TabGroup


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
