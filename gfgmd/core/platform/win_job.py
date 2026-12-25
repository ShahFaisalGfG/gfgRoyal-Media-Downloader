"""Run a program and every process it starts inside one Windows Job Object.

yt-dlp starts ffmpeg for merging and live streams. Killing only yt-dlp would leave ffmpeg running
and holding the files open, so each download runs in a job with KILL_ON_JOB_CLOSE: terminating the
job, or this app dying for any reason, ends the whole tree. The program starts suspended and is
resumed only after it joins the job, so not even its first child can start outside it.

A responsive group (Keep the PC responsive) keeps one processor thread free for Windows and the
app: the job's affinity leaves out the first processor, for every process in it. Its finishing steps
also take turns with every other responsive group's (FinishingTurns): ffmpeg joining video and audio,
converting, or writing details into a file copies the whole file at the drive's full speed, and a
few at once leave Windows waiting on the drive. Downloading goes on meanwhile.
"""

from __future__ import annotations

import ctypes
import subprocess
import threading
import time
from collections.abc import Callable, Hashable
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import PureWindowsPath
from typing import Any, Mapping, Sequence, TypeVar

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_ntdll = ctypes.WinDLL("ntdll")

K = TypeVar("K", bound=Hashable)

_JOB_OBJECT_BASIC_PROCESS_ID_LIST_CLASS = 3
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
_JOB_OBJECT_LIMIT_AFFINITY = 0x0010
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_TH32CS_SNAPTHREAD = 0x00000004
_THREAD_SUSPEND_RESUME = 0x0002
_PROCESS_SUSPEND_RESUME = 0x0800
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_PROCESS_COMMAND_LINE_INFORMATION = 60  # NtQueryInformationProcess, Windows 8.1 and later
_INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
_CREATE_SUSPENDED = 0x00000004
# The most processes one job lists; a download runs two or three (yt-dlp's launcher, yt-dlp, ffmpeg).
_MAX_PROCESS_IDS = 64
_COMMAND_LINE_BYTES = 64 * 1024 + 64

# How many finishing steps run at once across all downloads; the drive is the limit while they run,
# so more at once would not finish sooner.
FINISHING_AT_ONCE = 1


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _BasicLimit(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _ExtendedLimit(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimit),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _ProcessIdList(ctypes.Structure):
    _fields_ = [
        ("NumberOfAssignedProcesses", wintypes.DWORD),
        ("NumberOfProcessIdsInList", wintypes.DWORD),
        ("ProcessIdList", ctypes.c_size_t * _MAX_PROCESS_IDS),
    ]


class _UnicodeString(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT), ("Buffer", ctypes.c_void_p)]


class _ThreadEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ThreadID", wintypes.DWORD),
        ("th32OwnerProcessID", wintypes.DWORD),
        ("tpBasePri", wintypes.LONG),
        ("tpDeltaPri", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
    ]


def _api(name: str, restype: Any, *argtypes: Any) -> Any:
    function = getattr(_kernel32, name)
    function.restype = restype
    function.argtypes = argtypes
    return function


def _nt(name: str, *argtypes: Any) -> Any:
    """An ntdll function, returning an NTSTATUS (negative on failure)."""
    function = getattr(_ntdll, name)
    function.restype = ctypes.c_long
    function.argtypes = argtypes
    return function


_CreateJobObjectW = _api("CreateJobObjectW", wintypes.HANDLE, wintypes.LPVOID, wintypes.LPCWSTR)
_SetInformationJobObject = _api("SetInformationJobObject", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int,
                                wintypes.LPVOID, wintypes.DWORD)
_QueryInformationJobObject = _api("QueryInformationJobObject", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int,
                                  wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
_AssignProcessToJobObject = _api("AssignProcessToJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE)
_TerminateJobObject = _api("TerminateJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.UINT)
_CloseHandle = _api("CloseHandle", wintypes.BOOL, wintypes.HANDLE)
_CreateToolhelp32Snapshot = _api("CreateToolhelp32Snapshot", wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD)
_Thread32First = _api("Thread32First", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
_Thread32Next = _api("Thread32Next", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
_OpenThread = _api("OpenThread", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_ResumeThread = _api("ResumeThread", wintypes.DWORD, wintypes.HANDLE)
_OpenProcess = _api("OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_QueryFullProcessImageNameW = _api("QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD,
                                   wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
_GetCurrentProcess = _api("GetCurrentProcess", wintypes.HANDLE)
_GetProcessAffinityMask = _api("GetProcessAffinityMask", wintypes.BOOL, wintypes.HANDLE,
                               ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t))
_NtQueryInformationProcess = _nt("NtQueryInformationProcess", wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID,
                                 wintypes.ULONG, ctypes.POINTER(wintypes.ULONG))
_NtSuspendProcess = _nt("NtSuspendProcess", wintypes.HANDLE)
_NtResumeProcess = _nt("NtResumeProcess", wintypes.HANDLE)


def _error(action: str) -> OSError:
    code = ctypes.get_last_error()
    return OSError(code, f"{action} failed: {ctypes.FormatError(code).strip()}")


def spare_processor_mask() -> int:
    """The processors this app may use, less the first, which stays free for Windows and the app.

    0 when there is only one, or when the app spans processor groups (more than 64 processors),
    where a job's plain affinity mask can't say which.
    """
    process_mask, system_mask = ctypes.c_size_t(), ctypes.c_size_t()
    if not _GetProcessAffinityMask(_GetCurrentProcess(), ctypes.byref(process_mask), ctypes.byref(system_mask)):
        return 0
    mask = process_mask.value
    return mask & (mask - 1)  # without its lowest processor; 0 when that was the only one


class ProcessGroup:
    """One program and its descendants, started together and killed together.

    `responsive` keeps the PC responsive (see the module notes). `on_wait` hears True when the
    group's finishing step is held for another group's and False when it goes on, on the turns'
    thread. `turns` is the app-wide FinishingTurns unless a test gives its own.
    """

    def __init__(self, responsive: bool = False, on_wait: Callable[[bool], None] | None = None,
                 turns: FinishingTurns | None = None) -> None:
        self._job = _CreateJobObjectW(None, None)
        if not self._job:
            raise _error("CreateJobObject")
        spare = spare_processor_mask() if responsive else 0
        # The job that ends the tree matters more than a free processor, so a system that refuses
        # the affinity still gets the job without it.
        if not (spare and self._limit(spare)) and not self._limit(0):
            error = _error("SetInformationJobObject")
            _CloseHandle(self._job)
            raise error
        self.process: subprocess.Popen[bytes] | None = None
        self.on_wait = on_wait
        self._turns = (turns or TURNS) if responsive else None

    def _limit(self, affinity: int) -> bool:
        """Set the job's limits: end the tree with the job, and keep to `affinity` when it isn't 0."""
        info = _ExtendedLimit()
        info.BasicLimitInformation.LimitFlags = (_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                                                 | (_JOB_OBJECT_LIMIT_AFFINITY if affinity else 0))
        info.BasicLimitInformation.Affinity = affinity
        return bool(_SetInformationJobObject(self._job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                                             ctypes.byref(info), ctypes.sizeof(info)))

    def launch(self, argv: Sequence[str], env: Mapping[str, str] | None = None,
               cwd: str | None = None, capture: bool = True,
               inherit: Sequence[int] = (), feed: bool = False) -> subprocess.Popen[bytes]:
        """Start argv suspended (stdout and stderr piped when `capture`), put it in the job, then resume it.

        `inherit` lists inheritable handles the program gets besides its standard ones (and no others);
        `feed` pipes its input too, for the caller to write and close.
        """
        output = subprocess.PIPE if capture else subprocess.DEVNULL
        flags = subprocess.CREATE_NO_WINDOW | _CREATE_SUSPENDED
        startup = None
        if inherit:
            startup = subprocess.STARTUPINFO()
            startup.lpAttributeList = {"handle_list": list(inherit)}
        process = subprocess.Popen(
            list(argv), stdin=subprocess.PIPE if feed else subprocess.DEVNULL, stdout=output, stderr=output,
            env=dict(env) if env is not None else None, cwd=cwd, creationflags=flags, startupinfo=startup,
        )
        self.process = process
        handle = int(process._handle)  # type: ignore[attr-defined]  # the process handle Popen keeps
        if not _AssignProcessToJobObject(self._job, handle):
            error = _error("AssignProcessToJobObject")
            process.kill()
            raise error
        _resume_threads(process.pid)
        if self._turns is not None:
            self._turns.add(self)
        return process

    def process_ids(self) -> list[int]:
        """The processes in the job now: the program and whatever it started that still runs."""
        if not self._job:
            return []
        listing = _ProcessIdList()
        # A job with more processes than the list holds fails with the list filled as far as it goes.
        _QueryInformationJobObject(self._job, _JOB_OBJECT_BASIC_PROCESS_ID_LIST_CLASS, ctypes.byref(listing),
                                   ctypes.sizeof(listing), None)
        count = min(int(listing.NumberOfProcessIdsInList), _MAX_PROCESS_IDS)
        return [int(pid) for pid in listing.ProcessIdList[:count]]

    def kill(self) -> None:
        """End the program and everything it started."""
        if self._turns is not None:
            self._turns.remove(self)
        if self._job:
            _TerminateJobObject(self._job, 1)

    def close(self) -> None:
        """Release the job; any process still in it is ended (KILL_ON_JOB_CLOSE)."""
        if self._turns is not None:
            self._turns.remove(self)
        if self._job:
            _CloseHandle(self._job)
            self._job = None


def is_finishing_step(image: str, command_line: str | None) -> bool:
    """ffmpeg working on files on disk: joining, converting, or writing into them.

    One reading a link (a live recording, a part of a video) is downloading and never waits, nor
    does one whose command line can't be read, which might be either.
    """
    return (PureWindowsPath(image).name.lower() == "ffmpeg.exe" and command_line is not None
            and "://" not in command_line)


def turn_changes(steps: Sequence[tuple[K, float, bool]], now: float, at_once: int,
                 settle: float) -> tuple[list[K], list[K]]:
    """The finishing steps to hold and those to let go on, as (hold, release).

    `steps` holds (key, when first seen, held). The `at_once` oldest of those running `settle`
    seconds or more have the turn; the rest wait. A younger step is left alone: yt-dlp asks ffmpeg
    its version and makes small pictures, which end before they could matter.
    """
    ready = sorted((step for step in steps if now - step[1] >= settle), key=lambda step: step[1])
    turn, wait = ready[:max(at_once, 1)], ready[max(at_once, 1):]
    return [key for key, _seen, held in wait if not held], [key for key, _seen, held in turn if held]


@dataclass
class _Step:
    """A process in a responsive group, as the turns know it."""

    group: ProcessGroup
    handle: int  # 0 for a process that isn't a finishing step (or couldn't be opened)
    seen: float
    finishing: bool
    held: bool = False


class FinishingTurns:
    """Lets `at_once` finishing steps run across the registered groups and holds the rest, suspended,
    until a turn frees, oldest first.

    It looks every `interval` seconds on its own thread, which runs while any group is registered.
    `is_step` tells a finishing step from its program's image path and command line.
    """

    def __init__(self, at_once: int = FINISHING_AT_ONCE, interval: float = 0.25, settle: float = 0.5,
                 is_step: Callable[[str, str | None], bool] = is_finishing_step) -> None:
        self._at_once = at_once
        self._interval = interval
        self._settle = settle
        self._is_step = is_step
        self._lock = threading.Lock()
        self._groups: list[ProcessGroup] = []
        self._steps: dict[int, _Step] = {}  # by process ID
        self._waiting: dict[ProcessGroup, bool] = {}
        self._thread: threading.Thread | None = None

    def add(self, group: ProcessGroup) -> None:
        """Take part in the turns from now on."""
        with self._lock:
            if group in self._groups:
                return
            self._groups.append(group)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name="gfgmd-turns")
                self._thread.start()

    def remove(self, group: ProcessGroup) -> None:
        """Leave the turns; any of the group's steps on hold goes on."""
        with self._lock:
            if group in self._groups:
                self._groups.remove(group)
            for pid in [pid for pid, step in self._steps.items() if step.group is group]:
                self._forget(pid)
            self._waiting.pop(group, None)

    def _run(self) -> None:
        try:
            while True:
                time.sleep(self._interval)
                with self._lock:
                    if not self._groups:
                        self._thread = None
                        return
                self._check()
        except BaseException:
            # Whatever went wrong, no step may stay on hold with nobody left to let it go on.
            with self._lock:
                for pid in list(self._steps):
                    self._forget(pid)
                self._thread = None
            raise

    def _check(self) -> None:
        """Look at every group's processes, hold or release finishing steps, and tell the groups."""
        changed: list[tuple[ProcessGroup, bool]] = []
        with self._lock:
            now = time.monotonic()
            running: set[int] = set()
            for group in self._groups:
                for pid in group.process_ids():
                    running.add(pid)
                    if pid not in self._steps:
                        self._steps[pid] = self._look(pid, group, now)
            for pid in [pid for pid in self._steps if pid not in running]:
                self._forget(pid)  # it ended
            finishing = [(pid, step.seen, step.held) for pid, step in self._steps.items() if step.finishing]
            hold, release = turn_changes(finishing, now, self._at_once, self._settle)
            for pid in hold:
                step = self._steps[pid]
                step.held = _NtSuspendProcess(step.handle) >= 0
            for pid in release:
                step = self._steps[pid]
                step.held = not _NtResumeProcess(step.handle) >= 0
            for group in self._groups:
                waiting = any(step.held for step in self._steps.values() if step.group is group)
                if waiting != self._waiting.get(group, False):
                    self._waiting[group] = waiting
                    changed.append((group, waiting))
        for group, waiting in changed:
            if group.on_wait is not None:
                group.on_wait(waiting)

    def _look(self, pid: int, group: ProcessGroup, now: float) -> _Step:
        """A process seen for the first time: keep a handle only to a finishing step."""
        handle = _OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION | _PROCESS_SUSPEND_RESUME, False, pid)
        if handle and self._is_step(_image_path(handle), _command_line(handle)):
            return _Step(group, handle, now, True)
        if handle:
            _CloseHandle(handle)
        return _Step(group, 0, now, False)

    def _forget(self, pid: int) -> None:
        """Stop tracking a process, letting it go on first if it was held (the caller holds the lock)."""
        step = self._steps.pop(pid)
        if step.handle:
            if step.held:
                _NtResumeProcess(step.handle)
            _CloseHandle(step.handle)


def _image_path(handle: int) -> str:
    """The program file a process runs ("" when Windows won't say)."""
    size = wintypes.DWORD(1024)
    buffer = ctypes.create_unicode_buffer(size.value)
    return buffer.value if _QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)) else ""


def _command_line(handle: int) -> str | None:
    """A process's command line, or None when it can't be read."""
    buffer = ctypes.create_string_buffer(_COMMAND_LINE_BYTES)
    if _NtQueryInformationProcess(handle, _PROCESS_COMMAND_LINE_INFORMATION, buffer, _COMMAND_LINE_BYTES, None) < 0:
        return None
    text = _UnicodeString.from_buffer(buffer)
    return ctypes.wstring_at(text.Buffer, text.Length // 2) if text.Buffer else ""


def _resume_threads(pid: int) -> None:
    """Resume every thread of a process started suspended."""
    snapshot = _CreateToolhelp32Snapshot(_TH32CS_SNAPTHREAD, 0)
    if snapshot == _INVALID_HANDLE_VALUE or not snapshot:
        raise _error("CreateToolhelp32Snapshot")
    try:
        entry = _ThreadEntry()
        entry.dwSize = ctypes.sizeof(_ThreadEntry)
        resumed = 0
        more = _Thread32First(snapshot, ctypes.byref(entry))
        while more:
            if entry.th32OwnerProcessID == pid:
                thread = _OpenThread(_THREAD_SUSPEND_RESUME, False, entry.th32ThreadID)
                if thread:
                    _ResumeThread(thread)
                    _CloseHandle(thread)
                    resumed += 1
            more = _Thread32Next(snapshot, ctypes.byref(entry))
        if not resumed:
            raise OSError(f"Could not resume process {pid}")
    finally:
        _CloseHandle(snapshot)


# The turns every responsive group takes part in.
TURNS = FinishingTurns()
