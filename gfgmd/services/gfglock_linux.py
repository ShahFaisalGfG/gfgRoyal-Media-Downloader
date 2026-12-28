# gfglock_linux.py - the Linux side of gfglock.py
#
# gfgLock's package puts gfglock on PATH. An AppImage can be anywhere, so gfgLock notes where its own is.

from __future__ import annotations

import os
import sys

assert sys.platform != "win32"  # tells pyright whose code this is

from gfgmd.system.linux import local_folder

PORTABLE_NAME = "gfgLock.AppImage"
# What gfgLock opens vaults through.
DRIVER = "FUSE 3"
_NOTE = "program"  # gfglock/system/linux.py writes it


def installed() -> list[tuple[str, ...]]:
    """The command line of the AppImage gfgLock last ran from, while it is there."""
    try:
        with open(os.path.join(local_folder("gfgLock"), _NOTE), encoding="utf-8") as note:
            program = note.read().strip()
    except (OSError, UnicodeDecodeError):
        return []
    return [(program, "cli")] if os.path.isabs(program) and os.access(program, os.X_OK) else []


def run_installer(program: str, log: str) -> str:  # noqa: ARG001 - as on Windows
    """There is no installer on Linux: gfglock.py always gets the AppImage."""
    raise OSError("no installer runs on Linux")
