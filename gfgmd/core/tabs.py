"""The Browser page's tabs of one mode, in their order, and which of them is in front."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar("T")
SET_COLORS = 6


@dataclass(frozen=True)
class TabSet:
    """A group the user made of some of a mode's tabs: its name, the place of its color among the choices, and
    whether its tabs are folded away."""

    key: int
    name: str = ""
    color: int = 0
    folded: bool = False


def next_color(others: Iterable[TabSet]) -> int:
    """The color fewest of the others have, so groups made one after the other look different."""
    used = [other.color for other in others]
    return min(range(SET_COLORS), key=used.count)


class TabGroup(Generic[T]):
    """Tabs in their order; the front one stays chosen while others come and go."""

    def __init__(self) -> None:
        self.tabs: list[T] = []
        self.front: T | None = None

    def add(self, tab: T, beside: T | None = None) -> None:
        """Add a tab at the end, or right after `beside`."""
        place = self.tabs.index(beside) + 1 if beside in self.tabs else len(self.tabs)
        self.tabs.insert(place, tab)
        if self.front is None:
            self.front = tab

    def add_first(self, tabs: Iterable[T]) -> None:
        """Put tabs before those there are."""
        self.tabs[:0] = tabs
        if self.front is None and self.tabs:
            self.front = self.tabs[0]

    def move(self, tabs: list[T], beside: T) -> None:
        """Move tabs, in their order, right after another one."""
        moving = [tab for tab in self.tabs if tab in tabs and tab is not beside]
        self.tabs = [tab for tab in self.tabs if tab not in moving]
        place = self.tabs.index(beside) + 1
        self.tabs[place:place] = moving

    def gather(self, set_of: Callable[[T], int]) -> None:
        """Bring the tabs of each group (0 for none) together, where its first one stands."""
        first: dict[int, int] = {}
        for place, tab in enumerate(self.tabs):
            first.setdefault(set_of(tab), place)
        places = {id(tab): first[set_of(tab)] if set_of(tab) else place for place, tab in enumerate(self.tabs)}
        self.tabs.sort(key=lambda tab: places[id(tab)])

    def show(self, tab: T) -> None:
        if tab in self.tabs:
            self.front = tab

    def remove(self, tab: T, opener: T | None = None) -> None:
        """Take a tab out. In front comes the one that opened it (`opener`), or else its neighbour."""
        if tab not in self.tabs:
            return
        place = self.tabs.index(tab)
        del self.tabs[place]
        if self.front is tab:
            neighbour = self.tabs[min(place, len(self.tabs) - 1)] if self.tabs else None
            self.front = opener if opener in self.tabs else neighbour
