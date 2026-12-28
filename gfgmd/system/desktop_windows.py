# desktop_windows.py - the Windows side of gfgmd.system.desktop

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import winreg
from collections.abc import Callable
from ctypes import wintypes

assert sys.platform == "win32"  # tells pyright whose code this is

from gfgmd.system.windows import api

_VK_CAPITAL = 0x14
# SystemParametersInfoW: whether Windows animates (Settings > Accessibility > Visual effects >
# Animation effects).
_SPI_GETCLIENTAREAANIMATION = 0x1042
_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001

_user32 = ctypes.WinDLL("user32")
_shell32 = ctypes.WinDLL("shell32")
_GetKeyState = api(_user32, "GetKeyState", ctypes.c_short, ctypes.c_int)
_SystemParametersInfoW = api(_user32, "SystemParametersInfoW", wintypes.BOOL, wintypes.UINT, wintypes.UINT,
                             ctypes.c_void_p, wintypes.UINT)
_SetThreadExecutionState = api(ctypes.WinDLL("kernel32"), "SetThreadExecutionState", ctypes.c_uint, ctypes.c_uint)
_ILCreateFromPathW = api(_shell32, "ILCreateFromPathW", ctypes.c_void_p, wintypes.LPCWSTR)
_ILFree = api(_shell32, "ILFree", None, ctypes.c_void_p)
# Raises OSError for a failure code.
_SHOpenFolderAndSelectItems = api(_shell32, "SHOpenFolderAndSelectItems", ctypes.HRESULT, ctypes.c_void_p, wintypes.UINT,
                                  ctypes.c_void_p, wintypes.DWORD)


def prepare_app() -> None:
    """Nothing: Windows' windows are ready as they are."""


def open_path(path: str) -> None:
    """Open a file, a folder, or a web address with its usual program."""
    os.startfile(path)


def show_in_folder(path: str) -> None:
    """Open File Explorer at the file's folder with the file selected (Qt has initialised COM already)."""
    item = _ILCreateFromPathW(os.path.abspath(path))
    if not item:
        raise OSError(f"File Explorer can't find {path}")
    try:
        _SHOpenFolderAndSelectItems(item, 0, None, 0)
    finally:
        _ILFree(item)


def print_file(path: str) -> None:
    """Print a text file with Windows' default program for it (Notepad)."""
    os.startfile(path, "print")


def system_theme() -> str:
    """Windows' light or dark mode for apps; light, its default, on the editions without one."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return "light" if value == 1 else "dark"
    except OSError:
        return "light"


def animations_on() -> bool:
    """False while Windows' Animation effects setting is off; the app's controls then don't move."""
    enabled = wintypes.BOOL(True)
    return not _SystemParametersInfoW(_SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0) or bool(enabled.value)


def caps_lock_on() -> bool:
    return bool(_GetKeyState(_VK_CAPITAL) & 1)


def keep_awake(on: bool) -> None:
    """Stop Windows from sleeping on its own, or let it again."""
    _SetThreadExecutionState(_ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if on else 0))


def perform_power(action: str) -> None:
    """Sleep, hibernate, or shut the PC down."""
    if action in ("sleep", "hibernate"):
        # SetSuspendState(hibernate, force, wake events disabled)
        if not ctypes.windll.powrprof.SetSuspendState(action == "hibernate", False, False):
            raise ctypes.WinError()
    elif subprocess.run(["shutdown", "/s", "/t", "0"], check=False, creationflags=subprocess.CREATE_NO_WINDOW).returncode:
        raise OSError("Windows refused to shut down")


class QuitSignals:
    """Windows tells a window that the user signs out; there is no signal to wait for."""

    def __init__(self, quit_app: Callable[[], None]) -> None:  # noqa: ARG002
        pass

    def close(self) -> None:
        pass
