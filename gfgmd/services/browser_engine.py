# browser_engine.py - the Browser's engine on this system: Microsoft's WebView2 on Windows, Qt WebEngine on Linux
#
# The controllers take from here whatever differs: the browser and its pages, the place they are drawn in, and the
# ad blocking, which on Windows is two extensions and on Linux the app's own (page_blocker.py).

from __future__ import annotations

import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from gfgmd.core.blockers import BlockerSource
from gfgmd.services.context import AppContext

# Whether the browser runs in the app's own process. Its profile then can't be open twice, and it needs no copy of
# one to start an Incognito that blocks.
IN_PROCESS = sys.platform != "win32"

if sys.platform == "win32":
    from gfgmd.core import blockers
    from gfgmd.services.blocker_setup import BlockerSetup, has_blockers
    from gfgmd.services.page_place import PagePlace
    from gfgmd.services.webview2 import Browser, WebView, runtime_version

    make_browser = Browser

    def blocker_source(_context: AppContext) -> BlockerSource:
        """Where the blockers come from."""
        return BlockerSource(len(blockers.BLOCKERS), blockers.installed, blockers.update)
else:
    from importlib.util import find_spec

    from gfgmd.core import filter_lists
    from gfgmd.core.tool_install import ToolMissingError
    from gfgmd.services.page_blocker import BlockerSetup, has_blockers, library
    from gfgmd.services.page_place_linux import PagePlace
    from gfgmd.services.web_page import WebViewError
    from gfgmd.utils.helpers import resource_path

    if TYPE_CHECKING:
        from gfgmd.services.webengine import Browser, WebView
    else:
        Browser = WebView = object

    def make_browser(profile: Path, private: bool, exited: Callable[[], None] = lambda: None, proxy: str = "",
                     dns: str = "") -> Browser:
        """Start a browser. The first one loads Chromium, which is why nothing imports it before."""
        try:
            from gfgmd.services import webengine
        except ImportError as error:
            raise WebViewError("The browser's files are missing. Install the newest version of the app.") from error
        return webengine.Browser(profile, private, exited, proxy, dns)

    def runtime_version() -> str:
        """Something when the engine is there: it comes with the app."""
        return "Qt" if find_spec("PySide6.QtWebEngineQuick") is not None else ""

    def blocker_source(context: AppContext) -> BlockerSource:
        """Where the filter lists come from. Deno, one of the app's tools, reads uBlock Origin's scripts."""
        def convert(unpacked: Path) -> str:
            deno = context.tool_paths().get("deno", "")
            if not deno:
                raise ToolMissingError("Deno isn't installed yet")
            return filter_lists.convert_scripts(deno, Path(resource_path("gfgmd/assets/scripts.js")), unpacked)

        return BlockerSource(1, filter_lists.installed, partial(filter_lists.update, library=library(), convert=convert))

__all__ = ["IN_PROCESS", "BlockerSetup", "Browser", "PagePlace", "WebView", "blocker_source", "has_blockers", "make_browser",
           "runtime_version"]
