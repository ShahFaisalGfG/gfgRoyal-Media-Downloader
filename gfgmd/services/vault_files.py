# vault_files.py - an open vault's files as ordinary files: listing, adding, exporting, renaming, deleting
#
# gfgLock serves an open vault as a drive or in a folder that only this app may look into
# (services/gfglock.py), so its files are read and written like any others. gfgLock encrypts what is
# written there. An original goes to the Recycle Bin only once all of it is in the vault and it is still
# what was read. Nothing here names a vault's file in the log.

from __future__ import annotations

import os
import re
import shutil
import stat
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from gfgmd.core.captions import CAPTION_EXTENSIONS, sidecars
from gfgmd.core.naming import AUDIO_EXTENSIONS, IMAGE_EXTENSIONS, MEDIA_EXTENSIONS
from gfgmd.services.recycle import to_recycle_bin
from gfgmd.utils.logging import write_log

Step = Callable[[int, int], None]
Stop = Callable[[], bool]

SORTS = ("name", "date", "size")
# Kinds of files that people keep in a vault and the players show, beyond those the app saves itself.
_MORE_VIDEO = {"m4v", "avi", "3gp", "3gpp", "ts", "mpg", "mpeg", "flv", "wmv"}
_MORE_AUDIO = {"oga", "wma", "amr"}
_HIDDEN = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
_BLOCK = 1 << 20
_NOT_IN_NAMES = '<>:"/\\|?*'


class VaultFileError(RuntimeError):
    """Something that can't be done with a vault's file; the message suits the user."""


class Stopped(Exception):
    """The vault is about to lock."""


@dataclass(frozen=True)
class Item:
    """One file or folder of a vault."""

    path: str
    name: str
    is_dir: bool
    size: int
    modified: float
    within: str = ""  # the folder it is in, from the one listed

    @property
    def kind(self) -> str:
        return "folder" if self.is_dir else kind_of(self.name)


# ── Listing ───────────────────────────────────────────────────────────

def kind_of(name: str) -> str:
    """What a file is, as the Library names it: audio, photo, video, or file."""
    extension = Path(name).suffix.lower().lstrip(".")
    if extension in AUDIO_EXTENSIONS or extension in _MORE_AUDIO:
        return "audio"
    if extension in IMAGE_EXTENSIONS:
        return "photo"
    return "video" if extension in MEDIA_EXTENSIONS or extension in _MORE_VIDEO else "file"


def natural(name: str) -> list[tuple[int, int | str]]:
    """A sort key that puts "Part 2" before "Part 10"."""
    return [(0, int(part)) if part.isdecimal() else (1, part) for part in re.split(r"([0-9]+)", name.casefold()) if part]


def _beside_media(name: str, media: set[str]) -> bool:
    """True for a media file's captions or lyrics ("Talk.en.srt" beside "Talk.mp4"), which go with it."""
    path = Path(name)
    if path.suffix.lower() not in CAPTION_EXTENSIONS:
        return False
    stem = path.stem.casefold()
    return stem in media or stem.rpartition(".")[0] in media


def _read(folder: str, within: str, hidden: bool) -> list[Item]:
    """One folder's own items; captions beside their video or song stay out unless `hidden` ones show."""
    items: list[Item] = []
    try:
        entries = os.scandir(folder)
    except FileNotFoundError:
        # Windows says the same of an empty drive or vault as of a folder that isn't there.
        if os.path.isdir(folder):
            return items
        raise
    with entries:
        for entry in entries:
            try:
                info, is_dir = entry.stat(), entry.is_dir()
            except OSError:
                continue  # one file that can't be read, such as a broken link, doesn't hide the others
            if not hidden and (getattr(info, "st_file_attributes", 0) & _HIDDEN or entry.name.startswith(".")):
                continue
            items.append(Item(entry.path, entry.name, is_dir, 0 if is_dir else info.st_size, info.st_mtime, within))
    if hidden:
        return items
    media = {Path(item.name).stem.casefold() for item in items if item.kind in ("audio", "video")}
    return [item for item in items if item.is_dir or not _beside_media(item.name, media)]


def _walk(folder: str, hidden: bool) -> Iterator[Item]:
    """Everything under a folder; a folder that can't be read is left out."""
    waiting = [(folder, "")]
    while waiting:
        place, within = waiting.pop()
        try:
            items = _read(place, within, hidden)
        except OSError:
            if place == folder:
                raise
            continue
        yield from items
        waiting += [(item.path, os.path.join(within, item.name)) for item in items if item.is_dir]


def list_items(folder: str, kind: str = "", query: str = "", sort: str = "name", hidden: bool = False) -> list[Item] | None:
    """A folder's own items, folders first, or everything under it for a `kind` or a `query`; None when it
    isn't there any more."""
    words = query.casefold().split()
    try:
        items = list(_walk(folder, hidden)) if kind or words else _read(folder, "", hidden)
    except OSError as error:
        write_log(f"Reading an open vault failed: {type(error).__name__} {getattr(error, 'winerror', None) or error.errno}", "critical")
        return None
    shown = [item for item in items if (not kind or item.kind == kind) and all(word in item.name.casefold() for word in words)]
    shown.sort(key=lambda item: natural(item.name))
    if sort == "date":
        shown.sort(key=lambda item: -item.modified)
    elif sort == "size":
        shown.sort(key=lambda item: -item.size)
    shown.sort(key=lambda item: not item.is_dir)
    return shown


def date_text(seconds: float) -> str:
    """When a file was changed; "" for a time Windows can't tell."""
    try:
        return datetime.fromtimestamp(seconds).strftime("%d %b %Y, %H:%M")
    except (OSError, OverflowError, ValueError):
        return ""


# ── Copying ───────────────────────────────────────────────────────────

def _free(path: Path) -> Path:
    """`path`, or "name (2).ext" and so on when something has that name."""
    free, number = path, 2
    while os.path.lexists(free):
        free, number = path.with_name(f"{path.stem} ({number}){path.suffix}"), number + 1
    return free


def _copy_file(source: Path, target: Path, stop: Stop) -> None:
    """Copy one file to a new name, whole or not at all."""
    try:
        # "x": a file that took the name meanwhile is never replaced.
        with open(source, "rb") as reading, open(target, "xb") as writing:
            size = 0
            while block := reading.read(_BLOCK):
                if stop():
                    raise Stopped
                size += writing.write(block)
            writing.flush()
            os.fsync(writing.fileno())
            if size != os.fstat(reading.fileno()).st_size:
                raise OSError("the file changed while it was copied")
    except FileExistsError:
        raise
    except BaseException:
        with suppress(OSError):
            target.unlink()
        raise
    with suppress(OSError):
        times = source.stat()
        os.utime(target, ns=(times.st_atime_ns, times.st_mtime_ns))


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _copy(source: Path, target: Path, stop: Stop) -> int:
    """Copy a file, or a folder with everything in it but links, to a new name; how many files that was."""
    if not source.is_dir():
        _copy_file(source, target, stop)
        return 1
    target.mkdir()
    count = 0
    for entry in sorted(source.iterdir()):
        if stop():
            raise Stopped
        if not _is_link(entry):
            count += _copy(entry, target / entry.name, stop)
    return count


# ── Adding ────────────────────────────────────────────────────────────

_Snapshot = dict[str, tuple[int, int]]
# In every vault's own folder: a folder with a vault in it is copied, and never removed.
_VAULT_HEADER = "vault.gfgv"


@dataclass
class Added:
    """What came of adding: files in the vault, what couldn't be added, and originals still in place."""

    files: int = 0
    failed: list[str] = field(default_factory=list)  # a sentence for each
    kept: int = 0
    stopped: bool = False


def _snapshot(source: Path) -> _Snapshot | None:
    """Each file's size and time, by its path inside `source`; None when `source` must not be removed."""
    if _is_link(source) or source.parent == source:
        return None
    if source.is_file():
        info = source.stat()
        return {"": (info.st_size, info.st_mtime_ns)}
    unreadable: list[OSError] = []
    files: _Snapshot = {}
    for root, folders, names in os.walk(source, onerror=unreadable.append):
        if _VAULT_HEADER in names or any(_is_link(Path(root, name)) for name in [*folders, *names]):
            return None
        for name in names:
            info = Path(root, name).stat()
            files[os.path.relpath(os.path.join(root, name), source)] = (info.st_size, info.st_mtime_ns)
    return None if unreadable else files


def _within(path: str, folder: str) -> bool:
    """Whether a path is a folder or in it, told by the names alone."""
    path, folder = (os.path.normcase(os.path.abspath(p)).rstrip("\\/") for p in (path, folder))
    return path == folder or path.startswith(folder + os.sep)


def _refusal(source: Path, root: str, own: str) -> str:
    """Why a file or folder can't be added at all, or ""."""
    if _within(str(source), root):
        return f"{source.name} is already in the vault."
    if _is_link(source):
        return f"{source.name} is a link. Add what it leads to."
    if not source.exists():
        return f"{source.name} isn't there any more."
    if own and (_within(str(source), own) or _within(own, str(source))):
        return f"{source.name} holds this vault's own encrypted files."
    return ""


def add_sources(folder: str, sources: Sequence[Path], remove_originals: bool, root: str, own: str = "",
                step: Step = lambda _done, _total: None, stop: Stop = lambda: False) -> Added:
    """Copy files and folders into a folder of the vault served at `root` (its encrypted files are in
    `own`), then move the originals to the Recycle Bin if asked. Once `stop` says so (the vault is
    locking), the file being added and those after it stay as they are."""
    result = Added()
    finished: list[tuple[Path, _Snapshot]] = []
    for number, source in enumerate(sources):
        if stop():
            result.stopped = True
            break
        step(number, len(sources))
        target = Path(folder, source.name)
        try:
            problem = _refusal(source, root, own)
            if problem:
                result.failed.append(problem)
                continue
            before = _snapshot(source) if remove_originals else None
            target = _free(target)
            added = _copy(source, target, stop)
            result.files += added
            if remove_originals:
                if before is not None and len(before) == added and _snapshot(source) == before:
                    finished.append((source, before))
                else:
                    result.kept += 1
        except Stopped:
            result.stopped = True
            break
        except OSError as error:
            write_log(f"Adding to a vault failed: {type(error).__name__} {error.errno}", "critical")
            result.failed.append(f"{source.name} couldn't be added.")
    # One that changed while the others were added stays too.
    for source, before in finished:
        if not _is_still(source, before) or not to_recycle_bin([str(source)]):
            result.kept += 1
    return result


def _is_still(source: Path, before: _Snapshot) -> bool:
    try:
        return _snapshot(source) == before
    except OSError:
        return False


# ── Exporting, renaming, deleting ─────────────────────────────────────

def topmost(paths: Iterable[str]) -> list[str]:
    """The chosen paths without those inside a chosen folder, which go with it."""
    chosen = list(dict.fromkeys(paths))
    return [path for path in chosen if not any(other != path and _within(path, other) for other in chosen)]


def _with_companions(paths: Iterable[str]) -> list[Path]:
    """The chosen paths, and the captions and lyrics beside each video or song, which the list leaves out."""
    found: dict[Path, None] = {}
    for path in map(Path, topmost(paths)):
        found[path] = None
        if kind_of(path.name) in ("audio", "video") and path.is_file():
            found.update(dict.fromkeys(Path(entry) for entry in sidecars(path)))
    return list(found)


def export_items(paths: Sequence[str], folder: Path, step: Step = lambda _done, _total: None,
                 stop: Stop = lambda: False) -> tuple[int, int]:
    """Save decrypted copies of files and folders in `folder`, under new names where one is taken: how many
    files were saved, and how many items failed."""
    items = _with_companions(paths)
    saved = failed = 0
    for number, path in enumerate(items):
        if stop():
            return saved, failed + len(items) - number
        step(number, len(items))
        try:
            saved += _copy(path, _free(folder / path.name), stop)
        except (Stopped, OSError) as error:
            write_log(f"Exporting from a vault failed: {type(error).__name__}", "critical")
            failed += 1
    return saved, failed


def delete_items(paths: Sequence[str], step: Step = lambda _done, _total: None) -> int:
    """Delete files and folders from the vault for good; how many couldn't be."""
    items = _with_companions(paths)
    failed = 0
    for number, path in enumerate(items):
        step(number, len(items))
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
        except OSError as error:
            write_log(f"Deleting from a vault failed: {type(error).__name__} {error.errno}", "critical")
            failed += 1
    return failed


def _checked(name: str) -> str:
    """A name every system the vault opens on takes, or VaultFileError."""
    name = name.strip().rstrip(".")
    if not name:
        raise VaultFileError("Type a name.")
    if any(c in _NOT_IN_NAMES or ord(c) < 32 for c in name):
        raise VaultFileError(f"A name can't have any of {_NOT_IN_NAMES}")
    return name


def _same_item(one: Path, other: Path) -> bool:
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def rename(path: str, name: str) -> None:
    """Give a file or folder another name, and a video's or song's captions with it."""
    source = Path(path)
    target = source.with_name(_checked(name))
    if target.name == source.name:  # as text: Windows paths are equal in any letter case
        return
    # The same name in other letter cases is this very item, except where such names are two files (Linux).
    if os.path.lexists(target) and not _same_item(source, target):
        raise VaultFileError(f"{target.name} is already there.")
    beside = [entry for entry in _with_companions([path]) if entry != source]
    try:
        os.rename(source, target)
    except OSError as error:
        raise VaultFileError("It couldn't be renamed. Close it in other programs, then try again.") from error
    for entry in beside:
        other = entry.with_name(target.stem + entry.name[len(source.stem):])
        with suppress(OSError):
            if not os.path.lexists(other) or _same_item(entry, other):
                os.rename(entry, other)


def new_folder(folder: str, name: str) -> None:
    """Make a folder in a folder of the vault."""
    target = Path(folder, _checked(name))
    try:
        target.mkdir()
    except FileExistsError as error:
        raise VaultFileError(f"{target.name} is already there.") from error
    except OSError as error:
        raise VaultFileError("The folder couldn't be made.") from error
