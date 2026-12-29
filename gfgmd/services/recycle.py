# recycle.py - move files to the Recycle Bin or the trash (never a permanent delete)

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

from gfgmd.core.captions import companion_files
from gfgmd.core.naming import remove_empty_folders
from gfgmd.system import TRASH, to_trash
from gfgmd.utils.logging import write_log


def to_recycle_bin(paths: list[str]) -> bool:
    """Send existing files and folders to the system's bin in one operation; True when all of them went."""
    existing = [os.path.abspath(path) for path in paths if os.path.lexists(path)]
    if not existing:
        return False
    try:
        to_trash(existing)
    except OSError as error:
        write_log(f"{len(existing)} file(s) couldn't be moved to the {TRASH}, first {existing[0]}: {error.strerror}",
                  "critical")
        return False
    return True


def recycle_media(paths: list[str]) -> list[str]:
    """Send media files, with the captions, lyrics, and covers saved beside them, to the Recycle Bin.

    Returns the media files that couldn't be moved (open in another program, say); files no longer
    there count as moved. All go in one operation; when it stops partway, what is left goes one
    file at a time, which finds the ones it can't move.
    """
    groups = {path: [path, *(str(entry) for entry in companion_files(Path(path)))]
              for path in dict.fromkeys(paths) if os.path.isfile(path)}
    if not groups or to_recycle_bin([entry for group in groups.values() for entry in group]):
        return []
    return [path for path, group in groups.items()
            if os.path.isfile(path) and not to_recycle_bin([entry for entry in group if os.path.exists(entry)])]


def recycle_saved(files: Sequence[tuple[str, Path | None]]) -> list[str]:
    """Send downloaded files to the Recycle Bin (see recycle_media), then remove the playlist and
    channel folders they leave empty.

    Each file comes with the download folder it was saved under, which stays, as does every folder
    above it; a file without one (None) keeps its folder. Returns the files that couldn't be moved.
    """
    failed = recycle_media([path for path, _ in files])
    emptied: dict[Path, set[Path]] = {}
    for path, root in files:
        if root is not None and path not in failed:
            emptied.setdefault(root, set()).add(Path(path).parent)
    for root, folders in emptied.items():
        remove_empty_folders(folders, root)
    return failed


def failure_notice(failed: Sequence[str]) -> str:
    """What to tell the user about files that couldn't be moved to the bin."""
    if len(failed) == 1:
        return f'Couldn\'t move "{Path(failed[0]).name}" to the {TRASH}. Close it in other programs and try again.'
    names = ", ".join(Path(path).name for path in failed[:3]) + (", ..." if len(failed) > 3 else "")
    return f"Couldn't move {len(failed)} files to the {TRASH} ({names}). Close them in other programs and try again."
