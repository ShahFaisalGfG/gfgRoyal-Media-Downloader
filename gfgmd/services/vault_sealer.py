# vault_sealer.py - moving finished downloads into a gfgLock vault
#
# A download whose options name a vault ("Use for downloads") is saved into a private staging folder
# under this app's local data (staging_root): not Videos or Music, which OneDrive may sync and Windows
# Search indexes, and marked so Search skips it. Its finished files, with the subtitles and lyrics
# beside them, are then handed to `gfglock vault add --move`, which seals them with the vault's public
# key, locked or not, and deletes them. The download stays out of the Library, and leaves the Downloads
# list once its files are in, so this app keeps no title, path, or thumbnail of it. Batches go one at a
# time on a worker thread, in the order the downloads finished.

from __future__ import annotations

import ctypes
import glob
import queue
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from gfgmd.services import gfglock
from gfgmd.utils import paths
from gfgmd.utils.logging import write_log

# Files a download leaves beside the media, which follow it into the vault.
_PARTIAL_SUFFIXES = (".part", ".ytdl", ".temp")


@dataclass
class SealBatch:
    """Files of one download bound for one vault folder."""

    vault: str
    pin: str
    vault_name: str
    into: str
    files: list[Path] = field(default_factory=list)
    job_id: int = 0


_FILE_ATTRIBUTE_NOT_CONTENT_INDEXED = 0x2000


def staging_root(kind: str = "") -> Path:
    """Where vault-bound downloads are saved until they are sealed (one folder per kind)."""
    root = paths.local_subdir("vault-staging")
    if sys.platform == "win32":
        attributes = ctypes.windll.kernel32.GetFileAttributesW(str(root))
        if attributes not in (-1, 0xFFFFFFFF) and not attributes & _FILE_ATTRIBUTE_NOT_CONTENT_INDEXED:
            ctypes.windll.kernel32.SetFileAttributesW(str(root), attributes | _FILE_ATTRIBUTE_NOT_CONTENT_INDEXED)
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


def with_sidecars(path: Path) -> list[Path]:
    """The file and the subtitles, lyrics, and other files saved beside it under its name."""
    found = [path]
    for other in sorted(path.parent.glob(glob.escape(path.stem) + ".*")):
        if other != path and other.is_file() and not other.name.endswith(_PARTIAL_SUFFIXES):
            found.append(other)
    return found


class VaultSealer:
    """Seals batches into vaults in the background; `report` gets, for each, a message for the user, its
    download, and whether every file went in."""

    def __init__(self, report: Callable[[str, int, bool], None]) -> None:
        self._report = report
        self._queue: queue.Queue[SealBatch] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def seal(self, batch: SealBatch) -> None:
        with self._lock:
            self._queue.put(batch)
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, name="vault-sealer", daemon=True)
                self._thread.start()

    def wait(self, timeout: float = 30.0) -> None:
        """Wait for the batches handed over so far (tests, and closing the app)."""
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _work(self) -> None:
        """Seal batches until none are left; the next seal() starts a new worker."""
        lock: gfglock.GfgLock | None = None
        while True:
            with self._lock:
                try:
                    batch = self._queue.get_nowait()
                except queue.Empty:
                    self._thread = None
                    return
            try:
                if lock is None:
                    lock = gfglock.find()
                message, sealed = self._seal_one(lock, batch)
                self._report(message, batch.job_id, sealed)
                remove_empty_folders(staging_root())
            except Exception as error:  # noqa: BLE001 - the worker's boundary: report, keep the files
                write_log(f"Saving into vault {batch.vault_name} failed: {error}", "critical")
                self._report(f"Saving into the vault {batch.vault_name} failed; the files stay in their folder. "
                             "See the log.", batch.job_id, False)

    @staticmethod
    def _seal_one(lock: gfglock.GfgLock | None, batch: SealBatch) -> tuple[str, bool]:
        """Seal one batch: what to tell the user, and whether every file went in."""
        if lock is None or not lock.new_enough:
            return (f"Saving into the vault {batch.vault_name} needs gfgLock. Get it from the Vault tab; "
                    "the files stay in their folder until then."), False
        try:
            added, failed = gfglock.add(lock, batch.vault, [f for f in batch.files if f.exists()], batch.into, batch.pin)
        except gfglock.GfgLockError as error:
            write_log(f"Saving into vault {batch.vault_name} failed: {error}", "critical")
            return f"{error} The files stay in their folder.", False
        if failed:
            # Logs name the vault, never the files.
            write_log(f"Saving into vault {batch.vault_name}: {len(failed)} files couldn't be added: "
                      f"{failed[0].get('message', '')}", "critical")
            if any("key changed" in str(f.get("message", "")) for f in failed):
                return (f"The vault {batch.vault_name}'s key changed since you chose it, so nothing was saved "
                        "into it. Choose it again in Preferences > Downloads after checking it in gfgLock."), False
            return f"{len(failed)} file{'s' if len(failed) != 1 else ''} couldn't go into {batch.vault_name} and stayed in their folder.", False
        media = sum(1 for path in added if not path.lower().endswith((".srt", ".vtt", ".lrc", ".ass")))
        return f"Saved {media or len(added)} file{'s' if (media or len(added)) != 1 else ''} into the vault {batch.vault_name}.", True
