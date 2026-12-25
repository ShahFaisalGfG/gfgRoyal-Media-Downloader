"""The Browser page's tabs of one mode, in their order, and which of them is in front."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Generic, TypeVar

T = TypeVar("T")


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
