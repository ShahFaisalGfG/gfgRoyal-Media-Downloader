# helpers.py - small path utilities

import os
import sys
from pathlib import Path

# Between the facts of one line ("3 files  •  12 MB"); Theme.dot is the same in QML.
DOT = "  •  "


def resource_path(relative_path: str) -> str:
    """Return the absolute path to a bundled resource, for both source and PyInstaller builds."""
    base = getattr(sys, "_MEIPASS", None)
    if base is None:
        utils_dir = os.path.dirname(os.path.abspath(__file__))
        base = os.path.dirname(os.path.dirname(utils_dir))  # project root
    return os.path.normpath(os.path.join(base, relative_path))


def replace_text(path: Path, text: str) -> None:
    """Write a small file in one step, so a crash or a full drive leaves the old one or the new one."""
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)
