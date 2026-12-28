# web_page.py - what the Browser's two engines share: WebView2 on Windows, and Qt WebEngine on Linux
#
# Both define the same classes, Browser and WebView (services/webview2.py and services/webengine.py), and tell the
# app what a page does through WebViewEvents. services/browser_engine.py picks the one for this system.

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from gfgmd.core.blockers import Blocker
from gfgmd.utils.helpers import resource_path


class WebViewError(RuntimeError):
    """The browser couldn't be started; the message is plain enough to show."""


def _ignore(*_args: Any) -> None:
    return None


@dataclass
class WebViewEvents:
    """What a page tells the app; each is called on the GUI thread."""

    ready: Callable[[], None] = _ignore
    failed: Callable[[str], None] = _ignore
    crashed: Callable[[bool], None] = _ignore  # the whole browser ended (True), or only the page
    address: Callable[[str, bool], None] = _ignore  # and whether it is a new page, not a place in the same one
    title: Callable[[str], None] = _ignore
    history: Callable[[bool, bool], None] = _ignore  # whether the page can go back, and forward
    started: Callable[[str], None] = _ignore
    finished: Callable[[bool], None] = _ignore
    unresolved: Callable[[], None] = _ignore  # the page didn't open: the DNS gave no address for its site
    # Address, HTTP status, content type, and the request's own Referer and Origin.
    response: Callable[[str, int, str, str, str], None] = _ignore
    fullscreen: Callable[[bool], None] = _ignore
    # Address, whether a click asked for it, and whether that was to wait in a new tab (Ctrl or the middle button).
    new_window: Callable[[str, bool, bool], None] = _ignore
    file_offered: Callable[[str, str], None] = _ignore  # address and content type of a file the page would save
    # A key with Ctrl, Shift, and Alt; True when the app takes it. Only where the page has a window of its own.
    key: Callable[[int, bool, bool, bool], bool] = field(default=lambda *_pressed: False)
    focused: Callable[[], None] = _ignore  # the page has the keyboard
    left: Callable[[bool], None] = _ignore  # Tab went past the page's last control (True), or before its first
    sounded: Callable[[bool], None] = _ignore  # the page began to make sound, or stopped
    said: Callable[[str], None] = _ignore  # what page.js tells by itself, from the page or one of its frames


@dataclass(frozen=True)
class Wanted:
    """How a browser is to block: with which blockers, whether at all, and where not."""

    blockers: tuple[Blocker, ...]
    on: bool
    allowed: tuple[str, ...]


@dataclass(frozen=True)
class Outcome:
    """What came of it: whether the blockers work, and those the browser refused to load."""

    working: bool
    refused: tuple[str, ...] = ()


@cache
def script_file(name: str) -> str:
    """One of the scripts the app puts into pages."""
    return Path(resource_path(f"gfgmd/assets/{name}")).read_text(encoding="utf-8")


def page_script() -> str:
    """page.js, a function that both asks a page for its players and puts Download on its videos."""
    return script_file("page.js")
