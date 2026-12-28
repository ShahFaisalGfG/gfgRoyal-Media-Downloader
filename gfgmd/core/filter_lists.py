"""The Browser's ad and tracker blocking on Linux: which lists it uses, where they come from, and their updates.

uBlock Origin's lists and scripts and Ghostery's list of trackers, for core/block_engine.py; the Android app uses
the same ones (its core/Blocking.kt and engine/BlockerFiles.kt). Each file comes from its makers' project on GitHub
and must have the checksum GitHub gives for it. A new set is built and opened beside the one in use before it takes
its place, and the one before stays for the case that it is refused after all. core/blockers.py is the Windows side.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterable
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from gfgmd.core.block_engine import BlockEngine, EngineError, build_rules
from gfgmd.core.blockers import Blocker, Update
from gfgmd.core.tool_install import (ALLOWED_HOSTS, MAX_RELEASE_BYTES, Opener, Package, ToolInstallCancelled,
                                     ToolInstallError, ToolMissingError, ToolVerifyError, download, open_url, read_text, remove_unused,
                                     resolve, safe_extract, update_manifest)
from gfgmd.core.tools import read_manifest

NAME = "lists"  # the one entry in the blockers' manifest
RULES, SCRIPTS, _LISTS = "rules.dat", "scripts.json", "lists"
_MAX_LIST_BYTES = 24 * 1024 * 1024
_CONVERT_S = 60
# uBlock Origin has well over a hundred scripts: far less text means that their format has changed.
_LEAST_SCRIPTS = 100_000

_UBLOCK = Package("ublock", "uBlock Origin", "", "", (r"uBlock0_[0-9.]+\.chromium\.zip",), {}, 4,
                  release_api="https://api.github.com/repos/gorhill/uBlock/releases/latest")
_TRACKERS = Package("ghostery", "Ghostery", "", "", (r"trackerdb\.txt",), {}, 1,
                    release_api="https://api.github.com/repos/ghostery/trackerdb/releases/latest")
_REPOSITORY = "uBlockOrigin/uAssetsCDN"
_BRANCH = f"https://api.github.com/repos/{_REPOSITORY}/branches/main"
_TREE = f"https://api.github.com/repos/{_REPOSITORY}/git/trees/%s?recursive=1"
_FILE = f"https://raw.githubusercontent.com/{_REPOSITORY}/%s/%s"
_open_list = partial(open_url, hosts=(*ALLOWED_HOSTS, "raw.githubusercontent.com"))

# uBlock Origin's own lists, whose scripts the engine trusts by the start of their name, and the two it uses by
# default: the name here, the place among the newest lists, and the place in a release.
FILTER_LISTS = (
    *((f"ublock-{name}.txt", f"filters/{name}.min.txt", f"assets/ublock/{name}.min.txt")
      for name in ("filters", "badware", "privacy", "quick-fixes", "unbreak")),
    *((f"{name}.txt", f"thirdparties/{name}.txt", f"assets/thirdparties/easylist/{name}.txt")
      for name in ("easylist", "easyprivacy")),
)
_TRACKER_LIST = "ghostery.txt"
_SHA1 = re.compile(r"[0-9a-f]{40}")

# What Ghostery itself blocks by default. Its list knows hosting services, payment pages, and logins too.
_TRACKING = {"advertising", "site_analytics", "pornvertising"}
_TRACKER_KIND = re.compile(r"trackerdb_category:([a-z_]+) trackerdb_filter")

Convert = Callable[[Path], str]


def tracker_rules(text: str) -> str:
    """The rules of Ghostery's list about advertising and analytics, for other sites' pages only. Its
    "trackerdb_domain" lines aren't rules: they say what a company owns, such as all of google.com."""
    rules, tracking = [], False
    for line in text.splitlines():
        if line.startswith("!"):
            kind = _TRACKER_KIND.search(line)
            tracking = kind is not None and kind[1] in _TRACKING
        elif tracking and line.strip():
            rules.append(line if "$" in line else f"{line}$third-party")
    return "".join(f"{rule}\n" for rule in rules)


def convert_scripts(deno: str, script: Path, unpacked: Path) -> str:
    """uBlock Origin's scripts as the engine reads them. Deno runs their file, which may only read the package."""
    folder = unpacked.resolve()
    command = [deno, "run", "--no-prompt", "--no-config", "--no-lock", "--no-remote", "--no-npm",
               f"--allow-read={folder}", str(script), f"{folder.as_uri()}/"]
    try:
        done = subprocess.run(command, capture_output=True, check=False, timeout=_CONVERT_S)
    except (OSError, subprocess.SubprocessError) as error:
        raise ToolInstallError(f"uBlock Origin's scripts couldn't be read: {type(error).__name__}") from error
    if done.returncode or len(done.stdout) < _LEAST_SCRIPTS:
        said = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise ToolVerifyError(f"uBlock Origin's scripts couldn't be read: {said[0] if said else 'too few'}")
    return done.stdout.decode("utf-8")


def installed(root: Path) -> list[Blocker]:
    """The lists on this PC, as one blocker."""
    entry = read_manifest(root).get(NAME)
    path = entry.get("path") if isinstance(entry, dict) else None
    if not isinstance(entry, dict) or not isinstance(path, str) or not (root / path).is_file():
        return []
    return [Blocker(NAME, "uBlock Origin's lists", (root / path).parent, str(entry.get("version", "")),
                    str(entry.get("updated", "")))]


def open_engine(library: Path, folder: Path) -> BlockEngine:
    """The engine with one set of lists. An update of the app can bring an engine that wants them built anew."""
    rules, scripts = folder / RULES, folder / SCRIPTS
    try:
        return BlockEngine(library, rules, scripts)
    except EngineError:
        build_rules(library, folder / _LISTS, rules)
        return BlockEngine(library, rules, scripts)


def update(root: Path, cancel: threading.Event | None = None, opener: Opener = _open_list, *, library: Path,
           convert: Convert) -> Update:
    """Fetch what is new. The first time it goes on without the parts that can't be fetched, but for uBlock's own."""
    here = installed(root)
    old = read_manifest(root).get(NAME, {}) if here else {}
    failures: list[str] = []
    work = root / ".staging" / NAME
    shutil.rmtree(work, ignore_errors=True)
    lists = work / "new" / _LISTS
    lists.mkdir(parents=True)
    if here:
        shutil.copytree(here[0].folder / _LISTS, lists, dirs_exist_ok=True)
        shutil.copyfile(here[0].folder / SCRIPTS, work / "new" / SCRIPTS)
    now: dict[str, Any] = {"ublock": old.get("ublock", ""), "version": old.get("version", ""),
                           "sums": dict(old.get("sums", {})), "trackers": old.get("trackers", "")}
    before = json.dumps(now, sort_keys=True)
    parts: Iterable[tuple[str, Callable[[], None]]] = (
        ("uBlock Origin", lambda: _take_ublock(now, root, work, cancel, opener, convert)),
        ("The newest filter lists", lambda: _take_newest(now, lists, cancel, opener)),
        ("Ghostery's trackers", lambda: _take_trackers(now, root, lists, cancel, opener)),
    )
    try:
        for name, take in parts:
            try:
                take()
            except ToolInstallCancelled:
                return Update()
            except (ToolInstallError, OSError, ValueError) as error:
                failures.append(f"{name}: {error}")
                if not now["ublock"]:  # nothing works without its scripts and lists
                    return Update(failures=tuple(failures), waits=isinstance(error, ToolMissingError))
        state = json.dumps(now, sort_keys=True)
        refused = old.get("refused", "")
        if state == before or _name(state) == refused:
            return Update(failures=tuple(failures))
        folder = work / "new"
        try:
            build_rules(library, lists, folder / RULES)
            BlockEngine(library, folder / RULES, folder / SCRIPTS).close()
        except EngineError as error:
            return Update(failures=(*failures, f"The new filter lists don't work: {error}"))
        final = root / NAME / _name(state)
        shutil.rmtree(final, ignore_errors=True)
        final.parent.mkdir(parents=True, exist_ok=True)
        folder.replace(final)
        update_manifest(root, {NAME: {**now, "path": (final / RULES).relative_to(root).as_posix(),
                                      "sha256": _name(state), "updated": date.today().isoformat()}})
        remove_unused(root)
        return Update((NAME,), tuple(failures))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _name(state: str) -> str:
    """The folder of one set of lists: another for each change of them."""
    return hashlib.sha256(state.encode()).hexdigest()[:16]


def _take_ublock(now: dict[str, Any], root: Path, work: Path, cancel: threading.Event | None, opener: Opener,
                 convert: Convert) -> None:
    """uBlock Origin's scripts and, until the newest lists are here, the lists of its release."""
    release = resolve(_UBLOCK, opener)
    if release.sha256 == now["ublock"]:
        return
    archive = download(release.download_url, root / ".downloads" / release.asset, release.sha256, None, cancel, opener)
    unpacked = work / "ublock"
    safe_extract(archive, unpacked)
    package = next((folder for folder in unpacked.iterdir() if (folder / "js").is_dir()), None)
    if package is None or not all((package / released).is_file() for _name_, _place, released in FILTER_LISTS):
        raise ToolVerifyError("the package lacks its lists")
    (work / "new" / SCRIPTS).write_text(convert(package), encoding="utf-8")
    for name, _place, released in FILTER_LISTS:
        if name not in now["sums"]:
            shutil.copyfile(package / released, work / "new" / _LISTS / name)
    now["ublock"], now["version"] = release.sha256, release.tag
    archive.unlink(missing_ok=True)


def _take_newest(now: dict[str, Any], lists: Path, cancel: threading.Event | None, opener: Opener) -> None:
    """The lists that changed since the last look: they change many times a day."""
    commit = str(_json(_BRANCH, opener).get("commit", {}).get("sha", ""))
    if not _SHA1.fullmatch(commit):
        raise ToolVerifyError("GitHub didn't name them")
    tree = {str(item.get("path")): str(item.get("sha")) for item in _json(_TREE % commit, opener).get("tree", [])}
    for name, place, _released in FILTER_LISTS:
        if cancel is not None and cancel.is_set():
            raise ToolInstallCancelled("Download cancelled")
        wanted = tree.get(place, "")
        if not _SHA1.fullmatch(wanted):
            raise ToolVerifyError(f"{place} isn't among the lists")
        if now["sums"].get(name) != wanted:
            content = _read(_FILE % (commit, place), opener)
            if git_checksum(content) != wanted:
                raise ToolVerifyError(f"{name} doesn't match its checksum")
            (lists / name).write_bytes(content)
            now["sums"][name] = wanted


def _take_trackers(now: dict[str, Any], root: Path, lists: Path, cancel: threading.Event | None, opener: Opener) -> None:
    release = resolve(_TRACKERS, opener)
    if release.sha256 == now["trackers"]:
        return
    file = download(release.download_url, root / ".downloads" / release.asset, release.sha256, None, cancel, opener)
    rules = tracker_rules(file.read_text(encoding="utf-8", errors="replace"))
    if not rules:
        raise ToolVerifyError("the list has no rules")
    (lists / _TRACKER_LIST).write_text(rules, encoding="utf-8")
    now["trackers"] = release.sha256
    file.unlink(missing_ok=True)


def git_checksum(content: bytes) -> str:
    """A file's checksum as Git and GitHub count it."""
    return hashlib.sha1(b"blob %d\0" % len(content) + content, usedforsecurity=False).hexdigest()


def _json(url: str, opener: Opener) -> dict[str, Any]:
    told = json.loads(read_text(url, opener, MAX_RELEASE_BYTES)[0])
    if not isinstance(told, dict):
        raise ToolVerifyError(f"{urlsplit(url).hostname} gave an unexpected answer")
    return told


def _read(url: str, opener: Opener) -> bytes:
    """One list, byte for byte: its checksum counts every one."""
    try:
        with opener(url, None) as response:
            content = response.read(_MAX_LIST_BYTES + 1)
    except OSError as error:  # urllib's errors are this too
        raise ToolInstallError(f"couldn't be downloaded: {getattr(error, 'reason', error)}") from error
    if len(content) > _MAX_LIST_BYTES:
        raise ToolVerifyError("a list is unexpectedly large")
    return content
