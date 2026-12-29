# gfglock_windows.py - the Windows side of gfglock.py: installed copies through the registry, and running
# an installer

from __future__ import annotations

import ctypes
import os
import sys
import winreg
from ctypes import wintypes

assert sys.platform == "win32"  # tells pyright whose code this is

from gfgmd.system.windows import api

PORTABLE_NAME = "gfgLock.exe"
# What gfgLock opens vaults through.
DRIVER = "WinFsp"
_INNO_APP_ID = "{B9A3F7D2-8C4E-4A5B-93C6-123456789ABC}_is1"
_INSTALL_MS = 900_000  # how long gfgLock's installer may take
_WAIT_TIMEOUT = 0x102
_ERROR_CANCELLED = 1223
_SEE_MASK_NOCLOSEPROCESS = 0x00000040


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_ShellExecuteExW = api(_shell32, "ShellExecuteExW", wintypes.BOOL, ctypes.POINTER(_ShellExecuteInfo))
_WaitForSingleObject = api(_kernel32, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
_GetExitCodeProcess = api(_kernel32, "GetExitCodeProcess", wintypes.BOOL, wintypes.HANDLE,
                          ctypes.POINTER(wintypes.DWORD))
_CloseHandle = api(_kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)


def installed() -> list[tuple[str, ...]]:
    """The command line of every gfgLock its installers put on this PC."""
    folders = []
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        folders.append(os.path.dirname(_registry(root, r"SOFTWARE\gfgRoyal\gfgLock", "ExePath")))
        folders.append(_registry(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{_INNO_APP_ID}",
                                 "InstallLocation"))
    programs = [os.path.join(folder, "bin", "gfglock.exe") for folder in folders if folder]
    return [(program,) for program in programs if os.path.isfile(program)]


def _registry(root: int, key: str, value: str) -> str:
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(root, key, 0, winreg.KEY_READ | view) as handle:
                data, _ = winreg.QueryValueEx(handle, value)
            if isinstance(data, str) and data:
                return data.strip('"')
        except OSError:
            continue
    return ""


def run_installer(program: str, log: str) -> str:
    """Run gfgLock's installer without questions and wait for it; why it failed, or ""."""
    code = _run_and_wait(program, f'/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="{log}"')
    if code == _ERROR_CANCELLED:
        return "gfgLock wasn't installed: the Windows administrator prompt was declined."
    if code == _WAIT_TIMEOUT:
        return "gfgLock's installer is taking too long. Close gfgLock if it is open, then try again."
    return f"gfgLock's installer stopped with code {code}. Its log is {log}." if code else ""


def _run_and_wait(program: str, parameters: str) -> int:
    """Start an installer through the shell (which shows Windows' prompt when it needs administrator
    rights), wait for it, and return its exit code (_ERROR_CANCELLED when the prompt was declined,
    _WAIT_TIMEOUT when it doesn't end)."""
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = _SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "open"
    info.lpFile = program
    info.lpParameters = parameters
    info.nShow = 0
    if not _ShellExecuteExW(ctypes.byref(info)):
        return ctypes.get_last_error()
    try:
        if _WaitForSingleObject(info.hProcess, _INSTALL_MS) == _WAIT_TIMEOUT:
            return _WAIT_TIMEOUT
        code = wintypes.DWORD()
        _GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return code.value
    finally:
        _CloseHandle(info.hProcess)
