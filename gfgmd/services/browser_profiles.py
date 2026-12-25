# browser_profiles.py - where the Browser page keeps its data: a lasting folder for Normal, and a new
# folder for each Incognito session that is deleted once the browser's process has let go of it

from __future__ import annotations

import ctypes
import secrets
import shutil
import sys
import time
from pathlib import Path

from gfgmd.utils.logging import write_log

_SYNCHRONIZE = 0x00100000
_TRIES, _WAIT_S = 20, 0.25


class BrowserProfiles:
    """The Browser page's profile folders."""

    def __init__(self, root: Path) -> None:
        self.normal = root / "web-profile"
        self._private = root / "web-private"
        # A profile with only the blockers in it, that one while it is made, and its copy for the next Incognito.
        self.prepared = root / "web-prepared"
        self.preparing = root / "web-prepared.part"
        self.spare = root / "web-spare"

    def new_private(self, blocks: bool = False) -> Path:
        """A folder for one Incognito session: with the blockers in place, where one is ready."""
        folder = self._private / secrets.token_hex(6)
        self._private.mkdir(parents=True, exist_ok=True)
        if blocks and self.spare.is_dir():
            try:
                self.spare.rename(folder)
                return folder
            except OSError:
                write_log("The profile prepared for Incognito couldn't be used", "critical")
        folder.mkdir()
        return folder

    def leftovers(self) -> list[Path]:
        """The folders a crash left of Incognito sessions: every one there is before the first opens."""
        return list(self._private.iterdir()) if self._private.is_dir() else []


def drop(folder: Path, tries: int = _TRIES) -> bool:
    """On the pool: delete a profile, waiting a few seconds for a browser that is still closing. One
    that can't be deleted now goes when the app next starts."""
    for attempt in range(tries):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return True
        if attempt < tries - 1:
            time.sleep(_WAIT_S)
    write_log("A closed browser session's folder is still in use; the app deletes it at its next start.", "critical")
    return False


def wait_for_exit(process: int, seconds: float) -> None:
    """Wait for a browser's process to end, when the app quits with its message loop already over."""
    if sys.platform != "win32" or not process:
        return
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(_SYNCHRONIZE, False, process)
    if handle:
        kernel.WaitForSingleObject(ctypes.c_void_p(handle), int(seconds * 1000))
        kernel.CloseHandle(ctypes.c_void_p(handle))
