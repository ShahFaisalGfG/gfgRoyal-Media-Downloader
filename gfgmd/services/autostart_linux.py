# autostart_linux.py - the Linux side of autostart.py: an entry in ~/.config/autostart
#
# https://specifications.freedesktop.org/autostart-spec: every desktop starts what is listed there.

from __future__ import annotations

import os
import sys

assert sys.platform != "win32"  # tells pyright whose code this is

from gfgmd.system.linux import xdg_folder

_ESCAPED = str.maketrans({"\\": "\\\\\\\\", '"': '\\\\"', "`": "\\\\`", "$": "\\\\$", "%": "%%"})


def entry_file(name: str) -> str:
    return os.path.join(xdg_folder("XDG_CONFIG_HOME", ".config"), "autostart", f"{name.replace(' ', '-')}.desktop")


def _exec_line(command: tuple[str, ...]) -> str:
    return "Exec=" + " ".join([f'"{command[0].translate(_ESCAPED)}"', *command[1:]])


def is_on(name: str, command: tuple[str, ...]) -> bool:
    """True when the entry starts this program (an AppImage may have moved) and the desktop hasn't disabled it."""
    try:
        with open(entry_file(name), encoding="utf-8") as reader:
            lines = reader.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return False
    return _exec_line(command) in lines and "Hidden=true" not in lines \
        and "X-GNOME-Autostart-enabled=false" not in lines


def turn_on(name: str, command: tuple[str, ...]) -> None:
    """Write the entry; raises OSError when it can't be."""
    target = entry_file(name)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as writer:
        writer.write(f"[Desktop Entry]\nType=Application\nName={name}\n{_exec_line(command)}\nTerminal=false\n")


def turn_off(name: str) -> None:
    """Remove the entry; raises OSError when it can't be."""
    try:
        os.remove(entry_file(name))
    except FileNotFoundError:
        pass
