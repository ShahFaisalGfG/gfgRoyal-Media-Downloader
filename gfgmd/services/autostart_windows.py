# autostart_windows.py - the Windows side of autostart.py: the current user's Run key
#
# The app needs no administrator rights, so a per-user Run entry is enough (gfgShield, which runs
# elevated, needs a scheduled task instead). Task Manager's Startup tab can disable the entry without
# deleting it; is_on() honors that.

from __future__ import annotations

import sys
import winreg

assert sys.platform == "win32"  # tells pyright whose code this is

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def is_on(name: str, _command: tuple[str, ...]) -> bool:
    """True when the Run entry exists and Task Manager hasn't disabled it."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            winreg.QueryValueEx(key, name)
    except OSError:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _APPROVED_KEY) as key:
            state, _ = winreg.QueryValueEx(key, name)
        # The first byte is 2 (or 6) when enabled and 3 (or 7) when disabled in Task Manager.
        return not (isinstance(state, bytes) and state and state[0] & 1)
    except OSError:
        return True


def turn_on(name: str, command: tuple[str, ...]) -> None:
    """Add the Run entry; raises OSError when Windows doesn't allow it."""
    program, *arguments = command
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, " ".join([f'"{program}"', *arguments]))
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _APPROVED_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)  # clear a "disabled" left by Task Manager
    except OSError:
        pass


def turn_off(name: str) -> None:
    """Remove the Run entry; raises OSError when Windows doesn't allow it."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
    except FileNotFoundError:
        pass
