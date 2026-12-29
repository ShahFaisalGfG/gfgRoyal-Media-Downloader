# windows.py - the Windows side of gfgmd.system (ctypes and the standard library only)

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import uuid
from ctypes import wintypes
from typing import Any

assert sys.platform == "win32"  # tells pyright whose code this is

# Inno Setup's AppMutex waits while either exists, so the installers never replace a running copy.
APP_MUTEXES = ("gfgRoyalMediaDownloaderAppMutex", "Global\\gfgRoyalMediaDownloaderAppMutex")
# Everyone may open the installers' mutexes to wait on them (SYNCHRONIZE) and nothing more, so an
# installer running in another session or as another account still sees a running copy.
_APP_MUTEX_SDDL = "D:(A;;0x00100000;;;WD)"
_SDDL_REVISION_1 = 1
_SYNCHRONIZE = 0x00100000
_NOT_CONTENT_INDEXED = 0x2000
_INVALID_ATTRIBUTES = 0xFFFFFFFF
_FO_DELETE = 0x0003
_FOF_SILENT = 0x0004
_FOF_NOCONFIRMATION = 0x0010
_FOF_ALLOWUNDO = 0x0040
_FOF_NOERRORUI = 0x0400
# The known-folder IDs of the user's own folders.
_FOLDER_IDS = {"Videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC", "Music": "4BD8D571-6D19-48D3-BE97-422220080E43",
               "Pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB"}

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32")


def api(dll: ctypes.WinDLL, name: str, restype: Any, *argtypes: Any) -> Any:
    """A function of dll with its result and argument types declared."""
    function = getattr(dll, name)
    function.restype = restype
    function.argtypes = argtypes
    return function


class _SecurityAttributes(ctypes.Structure):
    """SECURITY_ATTRIBUTES for CreateMutexExW."""

    _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", wintypes.LPVOID),
                ("bInheritHandle", wintypes.BOOL)]


class _FileOp(ctypes.Structure):
    """SHFILEOPSTRUCTW."""

    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", wintypes.LPVOID),
                ("lpszProgressTitle", wintypes.LPCWSTR)]


_CloseHandle = api(_kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
_LocalFree = api(_kernel32, "LocalFree", wintypes.HLOCAL, wintypes.HLOCAL)
_OpenProcess = api(_kernel32, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_WaitForSingleObject = api(_kernel32, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
_GetFileAttributesW = api(_kernel32, "GetFileAttributesW", wintypes.DWORD, wintypes.LPCWSTR)
_SetFileAttributesW = api(_kernel32, "SetFileAttributesW", wintypes.BOOL, wintypes.LPCWSTR, wintypes.DWORD)
_CreateMutexExW = api(_kernel32, "CreateMutexExW", wintypes.HANDLE,
                      wintypes.LPVOID, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD)
_ConvertSddl = api(_advapi32, "ConvertStringSecurityDescriptorToSecurityDescriptorW", wintypes.BOOL,
                   wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.ULONG))
_SHFileOperationW = api(_shell32, "SHFileOperationW", ctypes.c_int, ctypes.POINTER(_FileOp))
_SHGetKnownFolderPath = api(_shell32, "SHGetKnownFolderPath", ctypes.c_long, ctypes.c_void_p, wintypes.DWORD,
                            wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p))
_CoTaskMemFree = api(ctypes.WinDLL("ole32"), "CoTaskMemFree", None, ctypes.c_void_p)


def last_error() -> OSError:
    """The error of the Windows call that just failed."""
    return ctypes.WinError(ctypes.get_last_error())


# ── Folders ───────────────────────────────────────────────────────────

def settings_folder(app: str) -> str:
    """The app's folder in %APPDATA%, for small files that may roam with the profile."""
    return os.path.join(os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config"), app)


def local_folder(app: str) -> str:
    """The app's folder in %LOCALAPPDATA%, for what is large or belongs to this PC."""
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share"), app)


def known_folder(name: str) -> str:
    """The user's Videos, Music, or Pictures folder, wherever Windows keeps it (moved or synced); else ~/<name>."""
    found = ctypes.c_void_p()
    folder_id = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(_FOLDER_IDS[name]).bytes_le)
    try:
        if _SHGetKnownFolderPath(folder_id, 0, None, ctypes.byref(found)) == 0 and found.value:
            return ctypes.wstring_at(found.value)
    finally:
        _CoTaskMemFree(found)
    return os.path.join(os.path.expanduser("~"), name)


def private_folder(folder: str) -> str:
    """Make a folder; the user's own folders are closed to other accounts already."""
    os.makedirs(folder, exist_ok=True)
    return folder


def skip_indexing(folder: str) -> None:
    """Keep Windows' search from reading the files of a folder."""
    attributes = _GetFileAttributesW(folder)
    if attributes != _INVALID_ATTRIBUTES:
        _SetFileAttributesW(folder, attributes | _NOT_CONTENT_INDEXED)


# ── Files ─────────────────────────────────────────────────────────────

def to_trash(paths: list[str]) -> None:
    """Move files and folders to the Recycle Bin in one operation; OSError when Windows didn't do all of it."""
    operation = _FileOp()
    operation.wFunc = _FO_DELETE
    operation.pFrom = "\0".join(paths) + "\0\0"
    operation.fFlags = _FOF_ALLOWUNDO | _FOF_NOCONFIRMATION | _FOF_SILENT | _FOF_NOERRORUI
    result = _SHFileOperationW(ctypes.byref(operation))
    if result != 0 or operation.fAnyOperationsAborted:
        # The code is Windows' reason (0x20, a sharing violation, means the file is open somewhere).
        raise OSError(result, f"the Recycle Bin refused (code {result:#x})")


# ── Processes ─────────────────────────────────────────────────────────

def app_program() -> str:
    """The program that starts this app, or the one of its programs that runs now."""
    return os.path.abspath(sys.executable)


def restore_environment() -> None:
    """Nothing to restore: starting this app changes nothing in the environment."""


def start_program(command: list[str]) -> None:
    """Start a program that lives on without this one."""
    subprocess.Popen(command, close_fds=True, creationflags=subprocess.DETACHED_PROCESS)


def program_environment() -> dict[str, str]:
    """The environment for a program of the system: on Windows this app changes nothing in it."""
    return dict(os.environ)


def wait_for_exit(process: int, seconds: float) -> None:
    """Wait for a process to end, at most this long."""
    handle = _OpenProcess(_SYNCHRONIZE, False, process) if process else 0
    if handle:
        _WaitForSingleObject(handle, int(seconds * 1000))
        _CloseHandle(handle)


# Handles of APP_MUTEXES, open until the process exits.
_app_mutexes: list[int] = []


def hold_app_marks() -> list[OSError]:
    """Create the mutexes the installers check (AppMutex) and keep them until this process exits; returns
    what went wrong. Creating the Global one can be refused in some sessions; the installers then see the
    other one."""
    problems: list[OSError] = []
    descriptor = wintypes.LPVOID()
    if not _ConvertSddl(_APP_MUTEX_SDDL, _SDDL_REVISION_1, ctypes.byref(descriptor), None):
        problems.append(last_error())
    attributes = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), descriptor, False)
    security = ctypes.cast(ctypes.pointer(attributes), wintypes.LPVOID) if descriptor else None
    try:
        for name in APP_MUTEXES:
            # Asking only for SYNCHRONIZE (all the access rules grant) also opens one that another
            # app window or session made; CreateMutexW would ask for full access and be refused.
            handle = _CreateMutexExW(security, name, 0, _SYNCHRONIZE)
            if handle:
                _app_mutexes.append(handle)
            else:
                problems.append(last_error())
    finally:
        if descriptor:
            _LocalFree(descriptor)
    return problems


def release_app_marks() -> None:
    """Let go of the installer mutexes early: an update's installer waits for them as the app exits."""
    while _app_mutexes:
        _CloseHandle(_app_mutexes.pop())
