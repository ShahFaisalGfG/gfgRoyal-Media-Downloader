# spare_profile.py - a browser profile with the blockers in place, kept ready for the next Incognito
#
# A blocker needs many seconds for its first start in a new profile, and Incognito's is new each time. So one
# profile is prepared out of sight, where nothing but the blockers' own pages is ever opened, and each
# Incognito gets a copy of it. It follows the allowed sites, and is made anew when a blocker has another version.

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject

from gfgmd.services.blocker_setup import blocks_as, holds
from gfgmd.services.browser_engine import BlockerSetup, Browser
from gfgmd.services.browser_profiles import BrowserProfiles, drop
from gfgmd.services.tasks import TaskRunner
from gfgmd.services.web_page import Outcome, Wanted, WebViewError
from gfgmd.utils.logging import write_log

MakeBrowser = Callable[[Path, bool, Callable[[], None], str, str], Browser]
MakeSetup = Callable[[Browser, Any, Path, Callable[[Outcome], None], QObject], BlockerSetup]

# What a browser makes again by itself, and what it only writes for its maker.
_LEFT_OUT = shutil.ignore_patterns("*ShaderCache", "GraphiteDawnCache", "GPUCache", "Crashpad", "BrowserMetrics*", "*.pma")


class SpareProfile(QObject):
    """Keeps a profile ready for the next Incognito."""

    def __init__(self, profiles: BrowserProfiles, runner: TaskRunner, make_browser: MakeBrowser, make_setup: MakeSetup,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._profiles = profiles
        self._runner = runner
        self._make_browser = make_browser
        self._make_setup = make_setup
        self._browser: Browser | None = None
        self._setup: BlockerSetup | None = None
        self._copying = False
        self._worked = False

    def keep(self, wanted: Wanted, window: Any, proxy: str, dns: str) -> None:
        """Prepare a profile that blocks as wanted, unless one is there; for a moment with little else to do."""
        if self._browser is not None or self._copying or not wanted.on:
            return
        prepared, folder = self._profiles.prepared, self._profiles.preparing
        if blocks_as(prepared, wanted):
            if not blocks_as(self._profiles.spare, wanted):
                self._copy()
            return
        if folder.exists() and not drop(folder, tries=1):
            return
        self._worked = False
        try:
            if holds(prepared, wanted.blockers):
                prepared.rename(folder)  # only its settings are old
            else:
                folder.mkdir(parents=True)
            self._browser = self._make_browser(folder, False, self._exited, proxy, dns)
        except (OSError, WebViewError) as error:
            write_log(f"A profile for Incognito couldn't be prepared: {type(error).__name__}", "critical")
            return
        self._setup = self._make_setup(self._browser, window, folder, self._prepared, self)
        self._setup.apply(wanted)

    def stop(self, seconds: float) -> None:
        """Quit: an unfinished profile is prepared anew the next time."""
        self._worked = False
        browser = self._browser
        self._close()
        if browser is not None:
            browser.wait_closed(seconds)

    def _prepared(self, outcome: Outcome) -> None:
        self._worked = outcome.working
        self._close()

    def _close(self) -> None:
        setup, self._setup = self._setup, None
        if setup is not None:
            setup.stop()
            setup.deleteLater()
        if self._browser is not None:
            self._browser.close()

    def _exited(self) -> None:
        """Its browser has let go of the profile, so everything in it is written."""
        self._close()
        self._browser = None
        if self._worked:
            self._worked = False
            self._copy(self._profiles.preparing)

    def _copy(self, finished: Path | None = None) -> None:
        self._copying = True

        def done(_result: object) -> None:
            self._copying = False

        self._runner.start(_make_spare, self._profiles, finished, on_done=done, on_error=done)


def _make_spare(profiles: BrowserProfiles, finished: Path | None) -> None:
    """On the pool: put the finished profile in place, and copy it for the next Incognito."""
    if not drop(profiles.spare):
        return
    try:
        if finished is not None:
            if not drop(profiles.prepared):
                return
            finished.rename(profiles.prepared)
        # Under another name until it is whole.
        part = profiles.spare.with_name(profiles.spare.name + ".part")
        shutil.rmtree(part, ignore_errors=True)
        shutil.copytree(profiles.prepared, part, ignore=_LEFT_OUT)
        part.rename(profiles.spare)
    except OSError as error:
        write_log(f"A profile for Incognito couldn't be copied: {type(error).__name__}", "critical")
