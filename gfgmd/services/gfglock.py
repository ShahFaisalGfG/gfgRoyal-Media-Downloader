# gfglock.py - gfgLock, which keeps vaults: finding any copy of it, asking it about vaults, and
# downloading the right kind when there is none
#
# The Vault tab and "Save new downloads in a vault" work through gfgLock's command line, whatever
# kind of gfgLock the PC has: an all-users or per-user install (found through the registry keys its
# installers write), one on PATH, or the portable copy this app downloaded for itself. The portable
# gfgLock is one exe without bin\gfglock.exe, so it is called as "gfgLock.exe cli ...".
#
# Downloading gfgLock reuses this app's updater: gfgLock's own signed update.json (checked against
# gfgLock's signing key) lists the installer files with their SHA-256 checksums. An installed copy
# of this app gets the matching installer, run silently (an all-users one shows Windows'
# administrator prompt once); a portable copy gets gfgLock's portable exe, kept in its own data.

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gfgmd.config.defaults import GfgLockInfo
from gfgmd.services import update_install
from gfgmd.services.update_feed import FeedError, UpdateSource, fetch_release, is_newer, pick_package
from gfgmd.services.update_install import DownloadCancel, InstallError, download_package
from gfgmd.utils import paths

if sys.platform == "win32":
    import winreg

_INNO_APP_ID = "{B9A3F7D2-8C4E-4A5B-93C6-123456789ABC}_is1"
_PORTABLE_NAME = "gfgLock.exe"
_TIMEOUT_S = 120
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class GfgLockError(RuntimeError):
    """gfgLock couldn't be found, run, downloaded, or installed; the message suits the user."""


@dataclass(frozen=True)
class GfgLock:
    """A copy of gfgLock this app can use: how to run its command line, and its version."""

    command: tuple[str, ...]
    version: str
    window: str  # gfgLock.exe, for "Open gfgLock"

    @property
    def new_enough(self) -> bool:
        return not is_newer(GfgLockInfo.MIN_VERSION, self.version)


# ── Finding gfgLock ───────────────────────────────────────────────────

def portable_copy() -> Path:
    """Where this app keeps the portable gfgLock it downloaded."""
    return paths.local_subdir("gfglock") / _PORTABLE_NAME


def _candidates() -> list[tuple[tuple[str, ...], str]]:
    """(command line, window exe) for every gfgLock the PC may have, most likely first."""
    found: list[tuple[tuple[str, ...], str]] = []

    def installed(folder: str) -> None:
        cli = os.path.join(folder, "bin", "gfglock.exe")
        if os.path.isfile(cli):
            found.append(((cli,), os.path.join(folder, "gfgLock.exe")))

    if sys.platform == "win32":
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            exe = _registry(root, r"SOFTWARE\gfgRoyal\gfgLock", "ExePath")
            if exe:
                installed(os.path.dirname(exe))
            folder = _registry(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{_INNO_APP_ID}",
                               "InstallLocation")
            if folder:
                installed(folder)
    on_path = shutil.which("gfglock")
    if on_path:
        found.append(((on_path,), os.path.join(os.path.dirname(os.path.dirname(on_path)), "gfgLock.exe")))
    portable = portable_copy()
    if portable.is_file():
        found.append(((str(portable), "cli"), str(portable)))
    unique: dict[str, tuple[tuple[str, ...], str]] = {}
    for command, window in found:
        unique.setdefault(os.path.normcase(command[0]), (command, window))
    return list(unique.values())


def _registry(root: Any, key: str, value: str) -> str:
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(root, key, 0, winreg.KEY_READ | view) as handle:
                data, _ = winreg.QueryValueEx(handle, value)
            if isinstance(data, str) and data:
                return data.strip('"')
        except OSError:
            continue
    return ""


def find() -> GfgLock | None:
    """The newest gfgLock on this PC that answers its command line, or None."""
    best: GfgLock | None = None
    for command, window in _candidates():
        version = _version(command)
        if version and (best is None or is_newer(version, best.version)):
            best = GfgLock(command, version, window)
    return best


def _version(command: tuple[str, ...]) -> str:
    try:
        result = subprocess.run([*command, "--version"], capture_output=True, text=True, timeout=30,
                                creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    words = (result.stdout or "").split()
    return words[-1] if result.returncode == 0 and len(words) >= 2 and words[0] == "gfglock" else ""


# ── Asking gfgLock ────────────────────────────────────────────────────

def run(lock: GfgLock, *arguments: str, password: str = "", timeout: float = _TIMEOUT_S) -> dict[str, Any]:
    """Run `gfglock vault ...` with --json and return its answer; GfgLockError when it can't run.

    A password goes to gfglock on stdin (--password-stdin), never on its command line.
    """
    command = [*lock.command, "vault", *arguments, "--json"] + (["--password-stdin"] if password else [])
    try:
        result = subprocess.run(command, input=(password + "\n") if password else None, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=timeout, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired as error:
        raise GfgLockError("gfgLock didn't answer in time.") from error
    except OSError as error:
        raise GfgLockError(f"gfgLock couldn't be started: {error.strerror or error}.") from error
    lines = [line for line in (result.stdout or "").splitlines() if line.startswith("{")]
    if not lines:
        raise GfgLockError("gfgLock gave no answer. Update gfgLock, then try again.")
    try:
        answer = json.loads(lines[-1])
    except ValueError as error:
        raise GfgLockError("gfgLock's answer couldn't be read.") from error
    return answer if isinstance(answer, dict) else {}


def vaults(lock: GfgLock) -> list[dict[str, Any]]:
    """The vaults gfgLock knows: name, vault_id, folder, open, found, and takes_locked_files (False for a
    sealed vault, which nothing can be added to without its password)."""
    answer = run(lock, "list")
    return [v for v in answer.get("vaults", []) if isinstance(v, dict)]


def add(lock: GfgLock, vault: str, files: list[Path], into: str, pin: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Seal files into a vault (locked or not) and delete the originals; returns (added, failed)."""
    arguments = ["add", vault, *[str(f) for f in files], "--into", into, "--move"]
    if pin:
        arguments += ["--pin", pin]
    answer = run(lock, *arguments)
    failed = [f for f in answer.get("failed", []) if isinstance(f, dict)]
    return [str(a) for a in answer.get("added", [])], failed


def check(lock: GfgLock, vault: str, password: str) -> dict[str, Any]:
    """Check a vault's password (only its key is tried); its id, name, and key fingerprint, or GfgLockError."""
    answer = run(lock, "check", vault, password=password)
    if not answer.get("ok"):
        raise GfgLockError(str(answer.get("message") or "That password doesn't open the vault."))
    return answer


# Unlocking may first start gfgLock (minimized) to hold the vault open, then runs Argon2id and mounts it.
_UNLOCK_TIMEOUT_S = 180


def unlock(lock: GfgLock, vault: str, password: str) -> dict[str, Any]:
    """Unlock a vault in gfgLock without showing its window; its state (open, mode, drive), or GfgLockError."""
    answer = run(lock, "unlock", vault, password=password, timeout=_UNLOCK_TIMEOUT_S)
    if not answer.get("ok"):
        raise GfgLockError(str(answer.get("message") or "gfgLock couldn't unlock that vault."))
    return answer


def lock_vault(lock: GfgLock, vault: str) -> dict[str, Any]:
    """Ask gfgLock to lock a vault; it waits for files open for writing in other programs."""
    answer = run(lock, "lock", vault)
    if not answer.get("ok"):
        raise GfgLockError(str(answer.get("message") or "gfgLock couldn't lock that vault."))
    return answer


def open_window(lock: GfgLock) -> None:
    """Show gfgLock (on its own, as from the Start menu)."""
    if not os.path.isfile(lock.window):
        raise GfgLockError("gfgLock's window couldn't be found.")
    _let_gfglock_come_forward()
    subprocess.Popen([lock.window], close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


def create_window(lock: GfgLock) -> None:
    """Open gfgLock's Create a vault dialog for a vault this app can save into while it is locked; the
    recovery key is saved or printed there."""
    _let_gfglock_come_forward()
    answer = run(lock, "create", "--window", "--takes-locked-files")
    if not answer.get("ok"):
        raise GfgLockError(str(answer.get("message") or "gfgLock couldn't open its Create a vault dialog."))


def _let_gfglock_come_forward() -> None:
    """Let gfgLock's window take the front, which Windows allows only when the app in front lets it
    (gfgLock may already be running, started by something else)."""
    if sys.platform == "win32":
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY


# ── Getting gfgLock ───────────────────────────────────────────────────

def package_kind() -> str:
    """The gfgLock package matching this copy: the same installer kind, or the portable exe."""
    kind = update_install.detect_install_kind()
    if kind in (update_install.SYSTEM, update_install.USER):
        return kind
    if kind == update_install.SOURCE:
        return update_install.USER  # running from source: a per-user install, as a developer would
    return update_install.PORTABLE_EXE


def source() -> UpdateSource:
    return UpdateSource(GfgLockInfo.APP, "0.0.0", GfgLockInfo.REPO_URL, GfgLockInfo.PUBLIC_KEYS)


def download_and_install(progress: Callable[[int, int], None], cancel: DownloadCancel) -> GfgLock:
    """Download the matching gfgLock, check it, and install it without questions; returns it ready to use."""
    feed = source()
    try:
        release = fetch_release(feed)
    except FeedError as error:
        raise GfgLockError("gfgLock's release couldn't be checked. Check the internet connection, then try again.") from error
    if release is None:
        raise GfgLockError("No gfgLock release was found. Try again later.")
    kind = package_kind()
    package = pick_package(release, kind)
    if package is None or not package.files:
        raise GfgLockError(f"gfgLock {release.version} has no {kind} download.")
    folder = os.path.join(paths.updates_dir(), "gfgLock")
    try:
        files = download_package(feed, release.tag, package, folder, progress, cancel)
    except InstallError as error:
        raise GfgLockError(f"gfgLock couldn't be downloaded: {error}") from error
    if kind == update_install.PORTABLE_EXE:
        target = portable_copy()
        os.replace(files[0], target)
    else:
        log = os.path.join(folder, "install.log")
        code = _run_and_wait(files[0], f'/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="{log}"')
        if code == 1223:
            raise GfgLockError("gfgLock wasn't installed: the Windows administrator prompt was declined.")
        if code != 0:
            raise GfgLockError(f"gfgLock's installer stopped with code {code}. Its log is {log}.")
        for leftover in files:
            Path(leftover).unlink(missing_ok=True)
    lock = find()
    if lock is None:
        raise GfgLockError("gfgLock was installed but doesn't answer yet. Restart this app, then try again.")
    return lock


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def _run_and_wait(program: str, parameters: str) -> int:
    """Start an installer through the shell (which shows Windows' prompt when it needs administrator
    rights), wait for it, and return its exit code (1223 when the prompt was declined)."""
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_ShellExecuteInfo)]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "open"
    info.lpFile = program
    info.lpParameters = parameters
    info.nShow = 0
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return ctypes.get_last_error()
    try:
        kernel32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return code.value
    finally:
        kernel32.CloseHandle(info.hProcess)


__all__ = ["GfgLock", "GfgLockError", "add", "check", "create_window", "download_and_install", "find", "lock_vault",
           "open_window", "package_kind", "portable_copy", "run", "unlock", "vaults"]
