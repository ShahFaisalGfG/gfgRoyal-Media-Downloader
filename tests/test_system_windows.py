# test_system_windows.py - the Windows side of gfgmd.system

import ctypes
import sys
import uuid
from ctypes import wintypes

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from gfgmd.system import windows


@pytest.fixture
def names(monkeypatch):
    """Mutex names of the test's own, let go of afterwards."""
    own = (f"gfgmdTestMutex-{uuid.uuid4().hex}", f"Global\\gfgmdTestMutex-{uuid.uuid4().hex}")
    monkeypatch.setattr(windows, "APP_MUTEXES", own)
    monkeypatch.setattr(windows, "_app_mutexes", [])
    yield own
    windows.release_app_marks()


def _exists(name: str) -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenMutexW.restype = wintypes.HANDLE
    kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.OpenMutexW(0x00100000, False, name)  # SYNCHRONIZE
    return bool(handle and kernel32.CloseHandle(handle))


def test_the_installers_see_a_running_app(names) -> None:
    windows.hold_app_marks()
    assert _exists(names[0])  # the Global one may be refused in some sessions; the local one never is
    windows.release_app_marks()
    assert not _exists(names[0])


def test_a_second_window_holds_them_too(names, monkeypatch) -> None:
    """A second window (or session) gets a handle too, and nothing is refused."""
    monkeypatch.setattr(windows, "APP_MUTEXES", names[:1])
    assert windows.hold_app_marks() == [] and windows.hold_app_marks() == []
    assert len(windows._app_mutexes) == 2 and all(windows._app_mutexes)
