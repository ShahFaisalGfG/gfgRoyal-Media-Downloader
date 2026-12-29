"""The Browser's ad and tracker blockers on Windows: uBlock Origin Lite and Ghostery (Linux: core/filter_lists.py).

Both are browser extensions from their makers' finished releases on GitHub, checked against the SHA-256
GitHub records for each file. uBlock blocks ads and trackers; Ghostery blocks trackers and answers cookie
pop-ups, with its own ad blocking off, because two full ad blockers get in each other's way. A new version is
unpacked beside the old one, which stays for the case that the browser refuses the new one.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from gfgmd.core.tool_install import (Opener, Package, ToolInstallCancelled, ToolInstallError, ToolVerifyError, download,
                                     open_url, remove_unused, resolve, rollback, safe_extract, update_manifest,
                                     version_folder, write_manifest)
from gfgmd.core.tools import read_manifest

_ENTRY = "manifest.json"


def _latest(repository: str) -> str:
    """GitHub's word on a project's newest finished release; it never names a test version."""
    return f"https://api.github.com/repos/{repository}/releases/latest"


BLOCKERS = (
    Package("ublock", "uBlock Origin Lite", "", "", (r"uBOLite_[0-9.]+\.edge\.zip", r"uBOLite_[0-9.]+\.chromium\.zip"),
            {"ublock": _ENTRY}, 10, release_api=_latest("uBlockOrigin/uBOL-home")),
    Package("ghostery", "Ghostery", "", "", (r"ghostery-chromium-[0-9.]+\.zip",),
            {"ghostery": _ENTRY}, 9, release_api=_latest("ghostery/ghostery-extension")),
)


@dataclass(frozen=True)
class Blocker:
    """An installed blocker."""

    name: str
    label: str
    folder: Path
    version: str
    updated: str  # the day it was installed, as YYYY-MM-DD


def installed(root: Path) -> list[Blocker]:
    """The blockers on this PC."""
    manifest = read_manifest(root)
    found = []
    for package in BLOCKERS:
        entry = manifest.get(package.tool)
        path = entry.get("path") if isinstance(entry, dict) else None
        if isinstance(entry, dict) and isinstance(path, str) and (root / path).is_file():
            found.append(Blocker(package.tool, package.label, (root / path).parent, str(entry.get("version", "")),
                                 str(entry.get("updated", ""))))
    return found


@dataclass(frozen=True)
class Update:
    """What an update did: the blockers that changed, why others couldn't be updated, in words for the log, and
    whether it `waits` for one of the app's tools, which isn't installed yet."""

    changed: tuple[str, ...] = ()
    failures: tuple[str, ...] = ()
    waits: bool = False


@dataclass(frozen=True)
class BlockerSource:
    """Where a system's blockers come from: how many it needs, what is on this PC, and their updates."""

    count: int
    installed: Callable[[Path], list[Blocker]]
    update: Callable[[Path, threading.Event], Update]


def covers(allowed: str, site: str) -> bool:
    """Whether a site is an allowed one, or a part of it."""
    return site == allowed or site.endswith(f".{allowed}")


def update(root: Path, cancel: threading.Event | None = None, opener: Opener = open_url) -> Update:
    """Install each blocker that is missing or has a newer release. One that fails doesn't stop the other."""
    changed: list[str] = []
    failures: list[str] = []
    for package in BLOCKERS:
        try:
            if _update(package, root, cancel, opener):
                changed.append(package.tool)
        except ToolInstallCancelled:
            break
        except (ToolInstallError, OSError) as error:
            failures.append(f"{package.label}: {error}")
    if changed:
        remove_unused(root)
    return Update(tuple(changed), tuple(failures))


def _update(package: Package, root: Path, cancel: threading.Event | None, opener: Opener) -> bool:
    """Install a blocker's newest release unless it is here, or the browser refused it before."""
    resolved = resolve(package, opener)
    entry = read_manifest(root).get(package.tool)
    if isinstance(entry, dict):
        here = isinstance(entry.get("path"), str) and (root / entry["path"]).is_file()
        if here and resolved.sha256 in (entry.get("sha256"), entry.get("refused")):
            return False
    archive = download(resolved.download_url, root / ".downloads" / resolved.asset, resolved.sha256, None, cancel, opener)
    folder = version_folder(resolved)
    staging = root / ".staging" / f"{package.tool}-{folder}"
    shutil.rmtree(staging, ignore_errors=True)
    safe_extract(archive, staging)
    try:
        version = _read_version(staging / _ENTRY, package.label)
    except ToolVerifyError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    final = root / package.tool / folder
    shutil.rmtree(final, ignore_errors=True)
    final.parent.mkdir(parents=True, exist_ok=True)
    os.replace(staging, final)
    update_manifest(root, {package.tool: {
        "path": (final / _ENTRY).relative_to(root).as_posix(), "version": version, "sha256": resolved.sha256,
        "asset": resolved.asset, "tag": resolved.tag, "updated": date.today().isoformat()}})
    archive.unlink(missing_ok=True)
    return True


def _read_version(path: Path, label: str) -> str:
    """An unpacked extension's version; raises ToolVerifyError when it isn't one a browser can load."""
    try:
        manifest: Any = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ToolVerifyError(f"{label}'s package isn't an extension") from error
    version = manifest.get("version") if isinstance(manifest, dict) else None
    if not isinstance(version, str) or manifest.get("manifest_version") != 3:
        raise ToolVerifyError(f"{label}'s package isn't an extension this app can use")
    return version


def refuse(root: Path, name: str) -> bool:
    """The browser didn't take a blocker's version: go back to the one before, and don't fetch it again.
    False when there is none to go back to."""
    refused = read_manifest(root).get(name)
    if not isinstance(refused, dict) or not rollback(root, (name,)):
        return False
    manifest = read_manifest(root)
    manifest[name] = {**manifest[name], "refused": refused.get("sha256", "")}
    write_manifest(root, manifest)
    return True
