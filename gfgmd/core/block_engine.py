"""The ad blocking engine of the Browser on Linux: adblock-rust, as the Android app has it (android/blocker).

Qt WebEngine can't run the blockers that WebView2 does on Windows, so the app checks each request itself and
hides what is left of ads on a page. scripts/linux/Dockerfile builds the library this module calls.
"""

from __future__ import annotations

import ctypes
import json
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

BLOCKED = "-"  # what check() answers for a request that is stopped without a stand-in


class EngineError(Exception):
    """The engine or its rules can't be used; the message suits the log."""


@dataclass(frozen=True)
class PageRules:
    """What a page needs besides having its requests checked."""

    hide: tuple[str, ...] = ()  # selectors of what is hidden on it
    script: str = ""  # runs before the page's own
    general: bool = False  # whether the rules for all sites count here too
    spared: tuple[str, ...] = ()  # the selectors those leave alone here


@cache
def _load(library: str) -> ctypes.CDLL:
    try:
        engine = ctypes.CDLL(library)
        text, handle = ctypes.c_char_p, ctypes.c_void_p
        for name, result, taken in (
            ("build", ctypes.c_bool, (text, text)), ("open", handle, (text, text)),
            ("check", handle, (handle, text, text, text, text)), ("page", handle, (handle, text)),
            ("hide", handle, (handle, text, text, text)), ("free", None, (handle,)), ("close", None, (handle,)),
        ):
            function = getattr(engine, f"blocker_{name}")
            function.restype, function.argtypes = result, taken
    except (OSError, AttributeError) as error:
        raise EngineError(f"The ad blocking engine doesn't load: {error}") from error
    return engine


def _text(value: str) -> bytes:
    """As the engine takes it: UTF-8 that ends at its first zero, so none may be inside."""
    return value.replace("\0", "").encode("utf-8", "replace")


def build_rules(library: Path, lists: Path, into: Path) -> None:
    """Read a folder of filter lists and write them as one file that opens fast."""
    if not _load(str(library)).blocker_build(_text(str(lists)), _text(str(into))):
        raise EngineError("The filter lists couldn't be read")


class BlockEngine:
    """The engine with the rules of build_rules() and the scripts they name. Close it when it isn't used anymore."""

    def __init__(self, library: Path, rules: Path, scripts: Path) -> None:
        self._engine = None  # until the library has loaded
        self._library = _load(str(library))
        self._engine = self._library.blocker_open(_text(str(rules)), _text(str(scripts)))
        if not self._engine:
            raise EngineError("The filter lists can't be opened")

    def check(self, url: str, page: str, kind: str, method: str = "GET") -> str:
        """"" when a page may ask for `url`, BLOCKED when not, or the data: address of what it gets instead."""
        return self._ask("check", url, page, kind, method)

    def page(self, url: str) -> PageRules:
        """What a page, or a frame, needs before it opens."""
        told = self._ask("page", url)
        if not told:
            return PageRules()
        rules = json.loads(told)
        return PageRules(tuple(rules["hide"]), rules["script"], rules["general"], tuple(rules["except"]))

    def hide(self, classes: Iterable[str], ids: Iterable[str], spared: Iterable[str]) -> list[str]:
        """The selectors among the rules for all sites that hide something with one of these classes or IDs."""
        found = self._ask("hide", *("\n".join(names) for names in (classes, ids, spared)))
        return [selector for selector in found.split("\n") if selector]

    def _ask(self, function: str, *values: str) -> str:
        if not self._engine:
            return ""
        answer = getattr(self._library, f"blocker_{function}")(self._engine, *map(_text, values))
        try:
            return ctypes.string_at(answer).decode("utf-8", "replace") if answer else ""
        finally:
            self._library.blocker_free(answer)

    def close(self) -> None:
        """Free it; everything is allowed after that."""
        engine, self._engine = self._engine, None
        if engine:
            self._library.blocker_close(engine)

    def __del__(self) -> None:
        self.close()
