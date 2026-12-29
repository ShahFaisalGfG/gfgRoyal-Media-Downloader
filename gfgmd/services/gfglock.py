# gfglock.py - gfgLock, which keeps vaults: finding any copy of it, asking it about vaults, and
# downloading the right kind when there is none
#
# The Vaults tab and "Save new downloads in a vault" work through gfgLock's command line, whatever
# kind of gfgLock the PC has: an installed one (gfglock_windows.py, gfglock_linux.py), one on PATH, or
# the portable copy this app downloaded for itself. The portable gfgLock is one program, so it is called
# as "gfgLock.exe cli ..." (gfgLock.AppImage on Linux).
#
# Downloading gfgLock reuses this app's updater: gfgLock's own signed update list (checked against
# gfgLock's signing key) names the files with their SHA-256 checksums. An installed copy of this app gets
# the matching installer, run silently (an all-users one shows Windows' administrator prompt once); a
# portable copy, and every copy on Linux, gets the portable gfgLock, kept in its own data.

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gfgmd.config.defaults import GfgLockInfo
from gfgmd.services import update_install
from gfgmd.services.update_feed import FeedError, UpdateSource, fetch_release, is_newer, pick_package
from gfgmd.services.update_install import DownloadCancel, InstallError, download_package
from gfgmd.system import ON_WINDOWS, program_environment
from gfgmd.utils import paths
from gfgmd.utils.logging import write_log

if sys.platform == "win32":
    from gfgmd.services.gfglock_windows import DRIVER, PORTABLE_NAME, installed, run_installer
else:
    from gfgmd.services.gfglock_linux import DRIVER, PORTABLE_NAME, installed, run_installer

_TIMEOUT_S = 120
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class GfgLockError(RuntimeError):
    """gfgLock couldn't be found, run, downloaded, or installed; the message suits the user."""


@dataclass(frozen=True)
class GfgLock:
    """A copy of gfgLock this app can use: how to run its command line, and its version."""

    command: tuple[str, ...]
    version: str

    @property
    def new_enough(self) -> bool:
        return not is_newer(GfgLockInfo.MIN_VERSION, self.version)


# ── Finding gfgLock ───────────────────────────────────────────────────

def portable_copy() -> Path:
    """Where this app keeps the portable gfgLock it downloaded."""
    return paths.local_subdir("gfglock") / PORTABLE_NAME


def _candidates() -> list[tuple[str, ...]]:
    """The command line of every gfgLock the PC may have, most likely first."""
    found = installed()
    on_path = shutil.which("gfglock")
    if on_path:
        found.append((on_path,))
    portable = portable_copy()
    if portable.is_file():
        found.append((str(portable), "cli"))
    unique: dict[str, tuple[str, ...]] = {}
    for command in found:
        unique.setdefault(os.path.normcase(command[0]), command)
    return list(unique.values())


def find(again: bool = False) -> GfgLock | None:
    """The newest gfgLock on this PC that answers its command line, or None.

    Starting that command line takes seconds on a slow PC, so a copy's version is remembered until its
    file changes. `again` asks every copy anew, for when a remembered one doesn't work.
    """
    remembered = {} if again else _read_versions()
    answers: dict[str, list[Any]] = {}
    best: GfgLock | None = None
    for command in _candidates():
        key, stamp = "\n".join(command), _file_stamp(command[0])
        known = remembered.get(key)
        if stamp and isinstance(known, list) and len(known) == 3 and known[:2] == stamp:
            version = str(known[2])
        else:
            version = _version(command)
        if not version:
            continue
        lock = GfgLock(command, version)
        if stamp and lock.new_enough:  # an old one is asked each time, as an update is due
            answers[key] = [*stamp, version]
        if best is None or is_newer(version, best.version):
            best = lock
    if answers != remembered:
        _write_versions(answers)
    return best


def _file_stamp(program: str) -> list[int]:
    """A program's size and time, which change with an update; empty when it can't be read."""
    try:
        found = os.stat(program)
    except OSError:
        return []
    return [found.st_size, found.st_mtime_ns]


def _versions_file() -> Path:
    return paths.local_subdir("gfglock") / "versions.json"


def _read_versions() -> dict[str, Any]:
    """The versions remembered by `find`: {command: [size, time, version]}."""
    try:
        found = json.loads(_versions_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):  # none yet, or cut short
        return {}
    return found if isinstance(found, dict) else {}


def _write_versions(versions: dict[str, list[Any]]) -> None:
    try:
        _versions_file().write_text(json.dumps(versions), encoding="utf-8")
    except OSError as error:
        write_log(f"gfgLock's version couldn't be remembered: {error}", "general")


def _version(command: tuple[str, ...]) -> str:
    try:
        result = subprocess.run([*command, "--version"], capture_output=True, text=True, timeout=30,
                                creationflags=_NO_WINDOW,
                                env=program_environment())
    except (OSError, subprocess.TimeoutExpired):
        return ""
    words = (result.stdout or "").split()
    return words[-1] if result.returncode == 0 and len(words) >= 2 and words[0] == "gfglock" else ""


# ── Asking gfgLock ────────────────────────────────────────────────────

def run(lock: GfgLock, *arguments: str, secrets: Sequence[str] = (), timeout: float = _TIMEOUT_S) -> dict[str, Any]:
    """Run `gfglock vault ...` with --json and return its answer; GfgLockError when it can't run.

    Passwords and recovery keys go to gfglock on stdin (--password-stdin), one a line, never on its command line.
    """
    # Its options come first, so a name after "--" can start with a hyphen.
    command = [*lock.command, "vault", arguments[0], "--json", *(["--password-stdin"] if secrets else []), *arguments[1:]]
    try:
        result = subprocess.run(command, input="".join(f"{s}\n" for s in secrets) if secrets else None, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=timeout, creationflags=_NO_WINDOW,
                                env=program_environment())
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


def ask(lock: GfgLock, *arguments: str, secrets: Sequence[str] = (), timeout: float = _TIMEOUT_S) -> dict[str, Any]:
    """`run` for a command that has to work: GfgLockError, in gfgLock's words, when it didn't."""
    answer = run(lock, *arguments, secrets=secrets, timeout=timeout)
    if not answer.get("ok"):
        raise GfgLockError(str(answer.get("message") or "gfgLock couldn't do that."))
    return answer


@dataclass(frozen=True)
class Overview:
    """What `vault list` tells."""

    # Each vault's name, vault_id, folder, open, found, takes_locked_files (False for a sealed vault, which
    # nothing can be added to without its password), settings, and, while open, files, size, and seconds_left.
    vaults: list[dict[str, Any]] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)  # what gfgLock would have said in its window
    window: bool = False  # gfgLock's window is there, and warns before a vault locks itself
    can_mount: bool = True  # what vaults open through (DRIVER) is installed


def overview(lock: GfgLock) -> Overview:
    """The vaults gfgLock knows, and what it has to say."""
    answer = run(lock, "list")
    return Overview([v for v in answer.get("vaults", []) if isinstance(v, dict)], [str(n) for n in answer.get("notices", [])],
                    bool(answer.get("window")), bool(answer.get("can_mount", answer.get("winfsp", True))))  # its name before Linux


# The slowest a file is expected to be read, encrypted, and written (an external hard disk).
_SEAL_BYTES_PER_S = 5_000_000


def add(lock: GfgLock, vault: str, files: list[Path], into: str, pin: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Seal files into a vault (locked or not) and delete the originals; returns (added, failed), a file whose
    original couldn't be deleted in both. GfgLockError when the vault can't be used."""
    arguments = ["add", vault, *[str(f) for f in files], "--into", into, "--move"]
    if pin:
        arguments += ["--pin", pin]
    answer = run(lock, *arguments, timeout=_TIMEOUT_S + sum(f.stat().st_size for f in files if f.exists()) / _SEAL_BYTES_PER_S)
    failed = [f for f in answer.get("failed", []) if isinstance(f, dict)]
    if not answer.get("ok") and not failed:
        raise GfgLockError(str(answer.get("message") or "gfgLock couldn't use that vault."))
    return [str(a) for a in answer.get("added", [])], failed


def check(lock: GfgLock, vault: str, password: str) -> dict[str, Any]:
    """Check a vault's password (only its key is tried); its id, name, and key fingerprint, or GfgLockError."""
    return ask(lock, "check", vault, secrets=(password,))


# Unlocking may first start gfgLock (without a window) to hold the vault open, then runs Argon2id and mounts it.
_UNLOCK_TIMEOUT_S = 180


def unlock(lock: GfgLock, vault: str, password: str) -> dict[str, Any]:
    """Unlock a vault in gfgLock without showing its window; its state (see `files_of`), or GfgLockError.
    With the password this app also sees the files of a vault that shows as no drive, until it locks or
    the app ends; gfgLock keeps them from every other program."""
    return ask(lock, "unlock", vault, "--share-with", str(os.getpid()), secrets=(password,), timeout=_UNLOCK_TIMEOUT_S)


def share(lock: GfgLock, vault: str, item: str) -> str:
    """Let other programs open one file of an open vault (`item`: its path there, with /); where it is."""
    return str(ask(lock, "share", vault, item).get("path") or "")


def problem_of(state: dict[str, Any]) -> str:
    """Why a vault can't be used, in gfgLock's words, or ""."""
    if state.get("found", True):
        return ""
    text = str(state.get("problem") or "folder missing")
    return text[:1].upper() + text[1:]


def files_of(state: dict[str, Any]) -> str:
    """The folder an open vault's files are in: its drive, or gfgLock's private folder for a vault that
    shows as none. "" when this app can't read them: it hasn't given the password (`needs_password`), or
    only gfgLock's window can open them (no DRIVER)."""
    return str(state.get("path") or state.get("drive") or "")


def needs_password(state: dict[str, Any]) -> bool:
    """True for a vault this app sees the files of only once it gives the password, open or not."""
    return not state.get("open") or state.get("mode") == "folder" and not files_of(state)


def create(lock: GfgLock, name: str, password: str, folder: str = "") -> dict[str, Any]:
    """Make a vault that takes files while locked, as downloads need; its vault_id, fingerprint, and the
    recovery_key, which gfgLock tells only now."""
    place = ["--folder", folder] if folder else []
    return ask(lock, "create", "--takes-locked-files", *place, "--", name, secrets=(password,))


# ── Getting gfgLock ───────────────────────────────────────────────────

def package_kind() -> str:
    """The gfgLock package matching this copy: the same installer kind, or the portable exe."""
    kind = update_install.detect_install_kind() if ON_WINDOWS else update_install.PORTABLE_EXE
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
        try:
            update_install.make_runnable(files[0])
            os.replace(files[0], portable_copy())
        except OSError as error:
            raise GfgLockError("gfgLock couldn't be replaced. Close it if it is open, then try again.") from error
    else:
        problem = run_installer(files[0], os.path.join(folder, "install.log"))
        if problem:
            raise GfgLockError(problem)
        for leftover in files:
            Path(leftover).unlink(missing_ok=True)
    lock = find()
    if lock is None:
        raise GfgLockError("gfgLock was installed but doesn't answer yet. Restart this app, then try again.")
    return lock


__all__ = ["DRIVER", "GfgLock", "GfgLockError", "Overview", "add", "ask", "check", "create", "download_and_install", "files_of",
           "find", "needs_password", "overview", "package_kind", "portable_copy", "problem_of", "run", "share", "unlock"]
