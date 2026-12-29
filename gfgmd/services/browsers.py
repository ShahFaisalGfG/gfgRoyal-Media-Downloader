# browsers.py - the web browsers installed on this PC, for sign-ins and for the companion extension

from __future__ import annotations

import sys
from dataclasses import dataclass

if sys.platform == "win32":
    from gfgmd.services.browsers_windows import add_host, default_key, installed
else:
    from gfgmd.services.browsers_linux import add_host, default_key, installed

__all__ = ["Browser", "add_host", "default_browser_key", "installed_browsers"]


@dataclass(frozen=True)
class Browser:
    """An installed browser the app can open."""

    key: str
    label: str
    exe: str
    engine: str = "chromium"  # or "firefox"


def default_browser_key() -> str:
    """The key of the user's default web browser, or "" when it isn't one the app can open."""
    return default_key()


def installed_browsers() -> list[Browser]:
    """Every known browser on this PC, in the table's order."""
    return [Browser(*found) for found in installed()]
