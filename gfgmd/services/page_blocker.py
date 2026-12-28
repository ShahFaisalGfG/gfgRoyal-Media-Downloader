# page_blocker.py - ad and tracker blocking in the Browser on Linux, where the app checks every request itself
#
# The Android app works the same way (its browser/PageBlocker.kt). core/block_engine.py says what a page may ask
# for and what is hidden on it; services/webengine.py asks this for each request, page, and frame.

from __future__ import annotations

import json
import weakref
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from PySide6.QtCore import QObject

from gfgmd.core import filter_lists
from gfgmd.core.block_engine import BlockEngine, EngineError, PageRules
from gfgmd.core.blockers import covers
from gfgmd.services.tasks import TaskRunner
from gfgmd.services.web_page import Outcome, Wanted, script_file
from gfgmd.utils.helpers import resource_path
from gfgmd.utils.logging import write_log

if TYPE_CHECKING:
    from gfgmd.services.webengine import Browser

LIBRARY = "gfgmd/assets/blocker/libblocker.so"
# What a frame is told when nothing will ever be hidden on it.
NOTHING = "!"
_PARTS = "// ---- For one page or frame ----"
_MOST_RULES = 200

# The engines in use, by the folder of their lists: both modes share one, which closes with the last of them.
_open: weakref.WeakValueDictionary[Path, BlockEngine] = weakref.WeakValueDictionary()
_worked: set[Path] = set()  # the lists that have been opened


def library() -> Path:
    """The blocking engine, built from android/blocker."""
    return Path(resource_path(LIBRARY))


def origin_of(address: str) -> str:
    """The site of an address as scripts name it, "https://site.test:8080"; "" for anything but a web page."""
    try:
        parts = urlsplit(address)
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        return ""
    return f"{parts.scheme}://{parts.hostname}{port}" if parts.scheme in ("https", "http") and parts.hostname else ""


class Blocking:
    """What one browser blocks, but for the sites whose ads are let through."""

    def __init__(self, engine: BlockEngine, allowed: tuple[str, ...]) -> None:
        self._engine = engine
        self._allowed = allowed
        self._rules: dict[str, PageRules] = {}  # by origin

    def covers(self, page: str) -> bool:
        """Whether ads are blocked on a page."""
        site = urlsplit(origin_of(page)).hostname
        return bool(site) and not any(covers(allowed, site) for allowed in self._allowed)

    def answer(self, address: str, page: str, kind: str, method: str) -> str:
        """What the engine says of a request of `page` (BlockEngine.check)."""
        return self._engine.check(address, page, kind, method) if self.covers(page) else ""

    def _rules_of(self, origin: str) -> PageRules:
        rules = self._rules.get(origin)
        if rules is None:
            if len(self._rules) >= _MOST_RULES:
                self._rules.clear()
            rules = self._rules[origin] = self._engine.page(f"{origin}/")
        return rules

    def script(self, address: str) -> str:
        """What runs before a site's own scripts, in its pages and frames; "" when the lists have nothing for it.
        It is part of every page of the profile, so it looks where it is: a page whose ads are allowed keeps the
        ones in its frames too."""
        origin = origin_of(address)
        rules = self._rules_of(origin) if origin else PageRules()
        if not rules.hide and not rules.script:
            return ""
        style = "\n".join(f"{selector}{{display:none!important}}" for selector in rules.hide)
        # The rules are the site's, wherever it shows, so the script's question whether this is the page is moot.
        part = script_file("block.js").split(_PARTS)[1].replace("IS_PAGE", "(window === window.top)")
        body = part.replace("STYLE", json.dumps(style)).replace("SCRIPTS", rules.script)
        return f"if (location.origin === {json.dumps(origin)} && !({self._spared()})) {{{body}}}"

    def _spared(self) -> str:
        """An expression: whether the page around a frame, or the page itself, may show its ads."""
        return (f"(site => {json.dumps(self._allowed)}.some(allowed => site === allowed || site.endsWith('.' + allowed)))"
                "(new URL([...(location.ancestorOrigins || [])].pop() || location.origin).hostname)")

    def hidden(self, told: str, origin: str, page: str) -> str:
        """Which of the classes and IDs a frame tells of are hidden there: selectors, a line each, or NOTHING."""
        if not self.covers(page) or not origin_of(origin):
            return NOTHING
        rules = self._rules_of(origin)
        if not rules.general:
            return NOTHING
        names = json.loads(told)
        return "\n".join(self._engine.hide(names["classes"], names["ids"], rules.spared))


def hiding_script(speak: str) -> str:
    """The part of block.js that runs in every page and frame, in the app's own world beside the page's. `speak`
    is a function that takes the frame's own ID, its origin, and what it tells; blockAnswer brings the answer."""
    port = (f"const speak = {speak}, id = Math.random().toString(36).slice(2);"
            " const port = window.blockPort = { postMessage: text => speak(id, location.origin, text) };"
            " window.blockAnswer = (to, data) => { if (to === id && port.onmessage) port.onmessage({ data }); };")
    return f"(() => {{ {port} }})();\n{script_file('block.js').split(_PARTS)[0]}"


def has_blockers(_profile: Path) -> bool:
    """Whether a browser can block at once: the lists have been opened. A profile holds nothing of them."""
    return bool(_worked)


class BlockerSetup(QObject):
    """The blocking of one running browser. apply() can be called again at any time; the last call counts."""

    def __init__(self, browser: Browser, _place: object, _profile: Path, finished: Callable[[Outcome], None],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._browser = browser
        self._finished = finished
        self._runner = TaskRunner(1, self)
        self._wanted: Wanted | None = None

    def apply(self, wanted: Wanted) -> None:
        """Bring the browser's blocking to what is wanted; `finished` tells the outcome."""
        self._wanted = wanted
        self._runner.start(_engine_for, wanted, on_done=lambda engine: self._opened(wanted, engine),
                           on_error=lambda message: self._failed(wanted, message))

    def _opened(self, wanted: Wanted, engine: BlockEngine | None) -> None:
        if wanted is not self._wanted:
            return
        self._browser.block_with(Blocking(engine, wanted.allowed) if engine is not None else None)
        self._finished(Outcome(engine is not None or not wanted.on))

    def _failed(self, wanted: Wanted, message: str) -> None:
        if wanted is self._wanted:
            write_log(f"The ad blocker couldn't be started: {message}", "critical")
            self._finished(Outcome(False, tuple(blocker.name for blocker in wanted.blockers)))

    def forget_settings(self) -> None:
        """The profile's data was cleared, which holds nothing of the blocking."""

    def stop(self) -> None:
        """The browser is closing."""
        self._wanted = None
        self._runner.shutdown(0)


def _engine_for(wanted: Wanted) -> BlockEngine | None:
    """On the pool: the engine with the newest lists; None when nothing is to be blocked, or they aren't here yet."""
    if not wanted.on or not wanted.blockers:
        return None
    folder = wanted.blockers[0].folder
    engine = _open.get(folder)
    if engine is None:
        engine = _open[folder] = filter_lists.open_engine(library(), folder)
        _worked.add(folder)
    return engine


__all__ = ["BlockerSetup", "Blocking", "EngineError", "has_blockers", "hiding_script", "library", "origin_of"]
