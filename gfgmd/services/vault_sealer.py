# vault_sealer.py - moving finished downloads into a gfgLock vault
#
# A download whose options name a vault ("Use for downloads") is saved into a private staging folder
# under this app's local data (staging_root): not Videos or Music, which may be synced and searched,
# and marked so the system's search skips it. Its finished files, with the subtitles and lyrics
# beside them, are then handed to `gfglock vault add --move`, which seals them with the vault's public
# key, locked or not, and deletes them. The download stays out of the Library, and leaves the Downloads
# list once its files are in, so this app keeps no title, path, or thumbnail of it. Files already in the
# Library go the same way with "Move to vault". Batches go one at a time on a worker thread, in order; in
# each, the media go first, then the subtitles and lyrics of those that are in.

from __future__ import annotations

import glob
import queue
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gfgmd.services import gfglock
from gfgmd.system import skip_indexing
from gfgmd.utils import paths
from gfgmd.utils.logging import write_log

# Files a download leaves beside the media, which follow it into the vault.
_PARTIAL_SUFFIXES = (".part", ".ytdl", ".temp")


# Windows allows a command line of 32,767 characters; the rest is for the program, the vault, and the folder.
_PATHS_PER_COMMAND = 28_000


@dataclass
class SealBatch:
    """Files bound for one vault folder: one download's, or Library files with their records (Move to vault).

    `beside` has the subtitles and lyrics of each file, and `gone` the files that are in the vault and no longer here.
    """

    vault: str
    pin: str
    vault_name: str
    into: str
    files: list[Path] = field(default_factory=list)
    job_id: int = 0
    records: list[dict[str, Any]] = field(default_factory=list)
    beside: dict[Path, list[Path]] = field(default_factory=dict)
    gone: set[Path] = field(default_factory=set)

    def put(self, file: Path, beside: list[Path]) -> None:
        self.files.append(file)
        self.beside[file] = beside


def staging_root(kind: str = "") -> Path:
    """Where vault-bound downloads are saved until they are sealed (one folder per kind)."""
    root = paths.local_subdir("vault-staging")
    skip_indexing(str(root))
    folder = root / kind if kind else root
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def remove_empty_folders(root: Path) -> None:
    """Drop the staging folders sealing left empty (the deepest first); the root stays."""
    for folder in sorted((p for p in root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        try:
            folder.rmdir()
        except OSError:
            continue


def staged_beside(path: Path) -> list[Path]:
    """The subtitles, lyrics, and other files saved under a staged file's name; the staging folder has no others."""
    return [other for other in sorted(path.parent.glob(glob.escape(path.stem) + ".*"))
            if other != path and other.is_file() and not other.name.endswith(_PARTIAL_SUFFIXES)]


def _commands(files: list[Path]) -> Iterator[list[Path]]:
    """The files in portions that each fit on one command line."""
    portion: list[Path] = []
    room = _PATHS_PER_COMMAND
    for file in files:
        needed = len(str(file)) + 3  # its quotes and a space
        if portion and needed > room:
            yield portion
            portion, room = [], _PATHS_PER_COMMAND
        portion.append(file)
        room -= needed
    if portion:
        yield portion


class VaultSealer:
    """Seals batches into vaults in the background; `report` gets, for each, a message for the user, its
    batch, and whether every file went in."""

    def __init__(self, report: Callable[[str, SealBatch, bool], None]) -> None:
        self._report = report
        self._queue: queue.Queue[SealBatch] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._closing = threading.Event()

    def seal(self, batch: SealBatch) -> None:
        with self._lock:
            self._queue.put(batch)
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, name="vault-sealer", daemon=True)
                self._thread.start()

    def wait(self, timeout: float = 30.0) -> None:
        """Wait for the batches handed over so far (for tests)."""
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def close(self, timeout: float) -> None:
        """The app closes: hand gfgLock nothing more, and give what it is working on a moment to end."""
        self._closing.set()
        self.wait(timeout)

    def _work(self) -> None:
        """Seal batches until none are left; the next seal() starts a new worker."""
        lock: gfglock.GfgLock | None = None
        while True:
            with self._lock:
                try:
                    if self._closing.is_set():
                        raise queue.Empty
                    batch = self._queue.get_nowait()
                except queue.Empty:
                    self._thread = None
                    return
            try:
                if lock is None:
                    lock = gfglock.find()
                message, sealed = self._seal_one(lock, batch)
                self._report(message, batch, sealed)
                remove_empty_folders(staging_root())
            except Exception as error:  # noqa: BLE001 - the worker's boundary: report, keep the files
                write_log(f"Saving into vault {batch.vault_name} failed: {error}", "critical")
                self._report(f"Saving into the vault {batch.vault_name} failed; the files stay in their folder. "
                             "See the log.", batch, False)

    def _seal_one(self, lock: gfglock.GfgLock | None, batch: SealBatch) -> tuple[str, bool]:
        """Seal one batch: what to tell the user, and whether every file went in."""
        if lock is None or not lock.new_enough:
            return (f"Saving into the vault {batch.vault_name} needs gfgLock. Get it from the Vaults tab; "
                    "the files stay in their folder until then."), False
        media = [file for file in batch.files if file.is_file()]
        if not media:
            return f"Nothing went into the vault {batch.vault_name}: the files are gone.", False
        failed: list[dict[str, Any]] = []
        inside: set[Path] = set()
        try:
            self._hand_over(lock, batch, media, inside, failed)
            others = dict.fromkeys(other for file in media if file in inside for other in batch.beside.get(file, [])
                                   if other not in batch.files and other.is_file())
            self._hand_over(lock, batch, list(others), inside, failed)
        except gfglock.GfgLockError as error:
            write_log(f"Saving into vault {batch.vault_name} failed: {error}", "critical")
            went = sum(1 for file in media if file in inside)
            if went:
                return f"{error} {_count(went)} of {len(media)} went into {batch.vault_name}; the others stay in their folder.", False
            return f"{error} The files stay in their folder.", False
        return self._outcome(batch, media, inside, failed)

    def _hand_over(self, lock: gfglock.GfgLock, batch: SealBatch, files: list[Path], inside: set[Path],
                   failed: list[dict[str, Any]]) -> None:
        """Hand files to gfgLock, noting those that are `inside` the vault now, and those that `failed`."""
        for portion in _commands(files):
            if self._closing.is_set() or _key_changed(failed):
                return
            try:
                added, refused = gfglock.add(lock, batch.vault, portion, batch.into, batch.pin)
            except gfglock.GfgLockError:
                # Stopped halfway, gfgLock has deleted only what the vault has.
                gone = {file for file in portion if not file.exists()}
                inside |= gone
                batch.gone |= gone
                raise
            sealed = {Path(path) for path in added}
            inside |= sealed
            batch.gone |= {file for file in sealed if not file.exists()}
            failed += refused

    @staticmethod
    def _outcome(batch: SealBatch, media: list[Path], inside: set[Path], failed: list[dict[str, Any]]) -> tuple[str, bool]:
        name = batch.vault_name
        if _key_changed(failed):
            return (f"The vault {name}'s key changed since you chose it, so nothing was saved "
                    "into it. Choose it again in Preferences > Downloads after checking it in gfgLock."), False
        kept = sum(1 for file in failed if Path(str(file.get("path", ""))) in inside)
        outside = len(failed) - kept
        if failed:
            # Logs name the vault, never the files.
            write_log(f"Saving into vault {name}: {outside} files couldn't be added, {kept} couldn't be deleted: "
                      f"{str(failed[0].get('message', '')) if outside == len(failed) else 'open in another program'}", "critical")
        if outside:
            return f"{_count(outside)} couldn't go into {name} and stayed in their folder.", False
        if kept:
            return f"{_count(kept)} went into {name}, but stayed in their folder too: another program has them open.", False
        went = sum(1 for file in media if file in inside)
        if went < len(media):
            return f"{_count(went)} of {len(media)} went into {name}; the others stay in their folder.", False
        return f"Saved {_count(went)} into the vault {name}.", True


def _count(number: int) -> str:
    return f"{number} file{'s' if number != 1 else ''}"


def _key_changed(failed: list[dict[str, Any]]) -> bool:
    return any("key changed" in str(file.get("message", "")) for file in failed)
