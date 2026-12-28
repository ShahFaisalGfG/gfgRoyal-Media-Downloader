"""The library database: the download queue, finished files, subscriptions, and sign-in records.

SQLite in WAL mode survives crashes and power cuts without a damaged file; every write is a short
transaction. One connection is shared behind a lock, which keeps the thread rules simple: the
queue's workers, the UI, and the subscription checker all go through these methods. Secrets never
enter this database; sign-in cookies live in encrypted files (see secrets.py).
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from gfgmd.core.speed_dial import START_PAGES

# The layout number older versions check: one that sees a higher number refuses the library. Raise it
# only for a change an older version would misread; columns it doesn't know it ignores, so those are
# added without raising it (see _add_columns) and 1.0.0 still opens a library a newer version used.
SCHEMA_VERSION = 2

# Playback positions kept (the newest ones).
MAX_POSITIONS = 2000
_PLAYBACK = """
CREATE TABLE IF NOT EXISTS playback (
    filepath TEXT PRIMARY KEY,
    position REAL NOT NULL,
    duration REAL NOT NULL DEFAULT 0,
    updated REAL NOT NULL
);
"""

# Pages kept for the Browser page's address suggestions (the newest ones); Incognito adds none.
MAX_VISITS = 2000
_VISITS = """
CREATE TABLE IF NOT EXISTS web_visits (
    address TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    visits INTEGER NOT NULL DEFAULT 1,
    updated REAL NOT NULL
);
"""

# The Browser page's Normal tabs, to open again after a restart, and its speed dial. Like the history, tables
# of their own.
_TABS = """
CREATE TABLE IF NOT EXISTS web_tabs (
    position INTEGER PRIMARY KEY,
    address TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    front INTEGER NOT NULL DEFAULT 0,
    set_key INTEGER NOT NULL DEFAULT 0,
    set_name TEXT NOT NULL DEFAULT '',
    set_color INTEGER NOT NULL DEFAULT 0,
    set_folded INTEGER NOT NULL DEFAULT 0
);
"""
_DIALS = """
CREATE TABLE speed_dial (
    id INTEGER PRIMARY KEY,
    address TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    position INTEGER NOT NULL
);
"""

# A job's origin: a video found on the Browser page, and one found there in Incognito, whose row names
# neither the video nor the page.
PAGE_ORIGIN, PRIVATE_ORIGIN = "page", "private"
# The kind that asks the Library for its Trash: the files that are gone, of every kind.
TRASH = "trash"

ACTIVE_STATES = ("queued", "scheduled", "waiting_live", "running", "paused", "retry_wait", "needs_auth")
FINISHED_STATES = ("failed", "done", "cancelled")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    source_id TEXT NOT NULL,
    site TEXT NOT NULL,
    tab TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    thumbnail TEXT NOT NULL DEFAULT '',
    options_json TEXT NOT NULL,
    output_root TEXT NOT NULL,
    input_path TEXT NOT NULL DEFAULT '',
    folder TEXT NOT NULL DEFAULT '',
    batch INTEGER NOT NULL DEFAULT 0,
    origin TEXT NOT NULL DEFAULT '',
    account_id INTEGER,
    subscription_id INTEGER,
    state TEXT NOT NULL,
    position REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    not_before REAL NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    error_key TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL DEFAULT '',
    files_done INTEGER NOT NULL DEFAULT 0,
    items_total INTEGER NOT NULL DEFAULT 0,
    skip_ids_json TEXT NOT NULL DEFAULT '[]',
    created REAL NOT NULL,
    updated REAL NOT NULL,
    finished REAL
);
CREATE INDEX IF NOT EXISTS jobs_by_state ON jobs (state, position);
CREATE TABLE IF NOT EXISTS job_items (
    job_id INTEGER NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
    item_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    duration REAL NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'pending',
    message TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    thumbnail TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (job_id, item_id)
);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY,
    job_id INTEGER,
    video_id TEXT NOT NULL DEFAULT '',
    site TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'video',
    title TEXT NOT NULL DEFAULT '',
    uploader TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    filepath TEXT NOT NULL UNIQUE,
    height INTEGER NOT NULL DEFAULT 0,
    duration REAL NOT NULL DEFAULT 0,
    size INTEGER NOT NULL DEFAULT 0,
    thumbnail TEXT NOT NULL DEFAULT '',
    finished REAL NOT NULL,
    group_key TEXT,
    group_title TEXT,
    position INTEGER NOT NULL DEFAULT 0,
    output_root TEXT NOT NULL DEFAULT '',
    subtitles INTEGER NOT NULL DEFAULT 0,
    lyrics INTEGER NOT NULL DEFAULT 0,
    missing INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS history_by_time ON history (finished DESC);
CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL DEFAULT '',
    site TEXT NOT NULL DEFAULT '',
    options_json TEXT NOT NULL,
    output_root TEXT NOT NULL,
    interval_hours INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    auto_download INTEGER NOT NULL DEFAULT 1,
    account_id INTEGER,
    last_check REAL NOT NULL DEFAULT 0,
    next_check REAL NOT NULL DEFAULT 0,
    last_result TEXT NOT NULL DEFAULT '',
    new_count INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS subscription_seen (
    sub_id INTEGER NOT NULL REFERENCES subscriptions (id) ON DELETE CASCADE,
    video_id TEXT NOT NULL,
    status TEXT NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (sub_id, video_id)
);
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    site TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL,
    method TEXT NOT NULL,
    browser TEXT NOT NULL DEFAULT '',
    domains_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'ok',
    created REAL NOT NULL,
    refreshed REAL NOT NULL,
    expires REAL NOT NULL DEFAULT 0
);
"""

_JOB_FIELDS = {"title", "thumbnail", "options_json", "output_root", "account_id", "state", "position", "attempts",
               "not_before", "message", "error_key", "action", "files_done", "items_total", "skip_ids_json",
               "finished", "url", "folder"}
_SUB_FIELDS = {"title", "site", "options_json", "output_root", "interval_hours", "enabled", "auto_download",
               "account_id", "last_check", "next_check", "last_result", "new_count"}
_ACCOUNT_FIELDS = {"label", "method", "browser", "domains_json", "status", "refreshed", "expires"}


# Lookups the Library and the queue make often: a download's files, a playlist's files in order, and a
# video's earlier files. 1.0.0 ignores them, so they need no new schema version.
_INDEXES = (
    ("history", "history_by_job", ("job_id",)),
    ("history", "history_by_group", ("group_key", "position")),
    ("history", "history_by_video", ("site", "video_id")),
)


# How many video IDs one lookup names (SQLite allows 32,766 values in a query).
_IDS_PER_QUERY = 500



def _like(words: str) -> str:
    """Words as a LIKE pattern that finds them anywhere (with ESCAPE '\\')."""
    escaped = words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _matching(words: str) -> tuple[str, list[str]]:
    """The condition, with its marks, for pages whose address or title holds every one of these words."""
    parts = words.split() or [""]
    where = " AND ".join("(address LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\')" for _part in parts)
    return where, [mark for part in parts for mark in [_like(part)] * 2]


class LibraryError(RuntimeError):
    """The library can't be opened; the message suits the user."""


def _is_damaged(error: sqlite3.Error) -> bool:
    return (getattr(error, "sqlite_errorcode", 0) or 0) & 0xFF in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def trouble_text(error: sqlite3.Error) -> str:
    """Why the library can't be read or written, for the user."""
    code = (getattr(error, "sqlite_errorcode", 0) or 0) & 0xFF
    if code == sqlite3.SQLITE_FULL:
        return "The drive with the app's data is full. Free up some space."
    if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        return "Another program is using the app's library. Close it, then try again."
    if _is_damaged(error):
        return "The app's library is damaged. Restart the app to repair it."
    return "The app's library can't be written. Check that its drive has space and isn't write-protected."


class Store:
    """Thread-safe access to library.db.

    A damaged library is repaired as it opens: what can still be read moves into a new one, and `repaired`
    says so. `on_trouble`, called on the thread that met it, hears why a later read or write failed.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.repaired = ""
        self.on_trouble: Callable[[sqlite3.Error], None] | None = None
        rescued = _beside(self.path, "rescued")
        if rescued.is_file() and not self.path.exists():
            _put_in_place(rescued, self.path)  # a repair that was cut off at its last step
        try:
            try:
                self._open()
            except sqlite3.DatabaseError as error:
                if not _is_damaged(error):
                    raise
                self._db.close()
                self.repaired = _repair(self.path, rescued)
                self._open()
        except sqlite3.Error as error:
            self._db.close()
            raise LibraryError(trouble_text(error)) from error

    def _open(self) -> None:
        self._db = sqlite3.connect(str(self.path), check_same_thread=False, timeout=10, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            found = self._db.execute("PRAGMA quick_check(1)").fetchone()[0]
            if found != "ok":
                damaged = sqlite3.DatabaseError(str(found))
                damaged.sqlite_errorcode = sqlite3.SQLITE_CORRUPT
                raise damaged
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=NORMAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.execute("PRAGMA busy_timeout=5000")
            # What is deleted is overwritten too: a private or vault download's name mustn't stay in the file.
            self._db.execute("PRAGMA secure_delete=ON")
            self._migrate()

    def close(self) -> None:
        """Close the database."""
        with self._lock:
            self._db.close()

    def _migrate(self) -> None:
        self._make_tables()
        self._db.execute(_VISITS)  # a table of its own, which earlier versions leave alone
        self._db.execute(_TABS)
        if self._db.execute("SELECT 1 FROM sqlite_master WHERE name = 'speed_dial'").fetchone() is None:
            with self._transaction() as db:
                db.execute(_DIALS)
                db.executemany("INSERT INTO speed_dial (title, address, position) VALUES (?, ?, ?)",
                               [(title, address, place) for place, (title, address) in enumerate(START_PAGES)])

    def _make_tables(self) -> None:
        version = int(self._db.execute("PRAGMA user_version").fetchone()[0])
        if version > SCHEMA_VERSION:
            self._db.close()
            raise LibraryError("Your downloads list was saved by a newer version of this app. Install the newest "
                               "version to open it.")
        if version < 1:
            self._db.executescript("BEGIN;" + _SCHEMA + _PLAYBACK + f"PRAGMA user_version = {SCHEMA_VERSION}; COMMIT;")
            self._add_indexes()
            return
        if version < 2:
            # Version 2 remembers where playback stopped in each file.
            self._db.executescript("BEGIN;" + _PLAYBACK + "PRAGMA user_version = 2; COMMIT;")
        self._add_columns()
        self._add_indexes()
        # 1.0.0 left records naming jobs it had removed; they belong to no job.
        self._db.execute("UPDATE history SET job_id = NULL WHERE job_id IS NOT NULL AND job_id NOT IN "
                         "(SELECT id FROM jobs)")

    def _add_indexes(self) -> None:
        """Create the lookup indexes (see _INDEXES) on the tables that have their columns."""
        for table, name, columns in _INDEXES:
            present = {str(row[1]) for row in self._db.execute(f"PRAGMA table_info({table})")}
            if set(columns) <= present:
                self._db.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({', '.join(columns)})")

    def _add_columns(self) -> None:
        """Add the columns made after 1.0.0, which 1.0.0 ignores (it reads rows by name).

        A new library gets them from _SCHEMA; keep the two in step.
        """
        added = {
            # The file a job works on (a video whose audio it extracts); a folder named outright; and
            # whether it downloads its items' own links (a subscription's new uploads). Where it came
            # from: PAGE_ORIGIN, PRIVATE_ORIGIN, or '' for a link.
            "jobs": ("input_path TEXT NOT NULL DEFAULT ''", "folder TEXT NOT NULL DEFAULT ''",
                     "batch INTEGER NOT NULL DEFAULT 0", "origin TEXT NOT NULL DEFAULT ''"),
            # Each listed video's link and thumbnail.
            "job_items": ("url TEXT NOT NULL DEFAULT ''", "thumbnail TEXT NOT NULL DEFAULT ''"),
            # The playlist or channel folder a file belongs to (NULL until worked out; '' for none), its
            # name, and the file's place in it; and the download folder it was saved under ('' when
            # saved before it was recorded), which deleting the file's playlist folder never removes.
            # Whether the file came with subtitles (beside or inside it) and a song with lyrics, and whether it
            # is gone from where it was saved (v1.0.1).
            "history": ("group_key TEXT", "group_title TEXT", "position INTEGER NOT NULL DEFAULT 0",
                        "output_root TEXT NOT NULL DEFAULT ''", "subtitles INTEGER NOT NULL DEFAULT 0",
                        "lyrics INTEGER NOT NULL DEFAULT 0", "missing INTEGER NOT NULL DEFAULT 0"),
            # An upload a subscription found and keeps for Download new: its own link and title.
            "subscription_seen": ("url TEXT NOT NULL DEFAULT ''", "title TEXT NOT NULL DEFAULT ''"),
            # The group a tab is in (0 for none), with the group's name, color, and whether it is folded.
            "web_tabs": ("set_key INTEGER NOT NULL DEFAULT 0", "set_name TEXT NOT NULL DEFAULT ''",
                         "set_color INTEGER NOT NULL DEFAULT 0", "set_folded INTEGER NOT NULL DEFAULT 0"),
        }
        for table, columns in added.items():
            present = {str(row[1]) for row in self._db.execute(f"PRAGMA table_info({table})")}
            if not present:
                continue  # a table this library never had; nothing reads it
            for column in columns:
                if column.split()[0] not in present:
                    self._db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")

    def _transaction(self) -> _Transaction:
        return _Transaction(self._db, self._lock, self._report)

    def _report(self, error: BaseException | None) -> None:
        """Tell the app about trouble with the file itself, not about a value that didn't fit."""
        if self.on_trouble is not None and isinstance(error, sqlite3.DatabaseError) \
                and not isinstance(error, (sqlite3.IntegrityError, sqlite3.ProgrammingError)):
            self.on_trouble(error)

    def _rows(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        try:
            with self._lock:
                return [dict(row) for row in self._db.execute(sql, tuple(params)).fetchall()]
        except sqlite3.DatabaseError as error:
            self._report(error)
            raise

    def _one(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        rows = self._rows(sql, params)
        return rows[0] if rows else None

    # ── Jobs ──────────────────────────────────────────────────────────────

    def add_job(self, url: str, source_kind: str, source_id: str, site: str, options: dict[str, Any],
                output_root: str, tab: str = "", title: str = "", thumbnail: str = "",
                items: list[dict[str, Any]] | None = None, account_id: int | None = None,
                subscription_id: int | None = None, state: str = "queued", not_before: float = 0.0,
                input_path: str = "", folder: str = "", batch: bool = False, origin: str = "") -> int:
        """Add a job at the end of the queue; returns its id.

        `input_path` is set for a job that works on a file on disk instead of downloading: a video
        whose audio it extracts (`url` is then the video's page, for its link). `folder` names the
        download's folder outright; `batch` downloads the items' own links (a subscription's uploads);
        `origin` marks a video found on the Browser page.
        """
        now = time.time()
        with self._transaction() as db:
            top = db.execute("SELECT COALESCE(MAX(position), 0) FROM jobs").fetchone()[0]
            cursor = db.execute(
                "INSERT INTO jobs (url, source_kind, source_id, site, tab, title, thumbnail, options_json, output_root,"
                " input_path, folder, batch, origin, account_id, subscription_id, state, position, not_before,"
                " items_total, created, updated) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (url, source_kind, source_id, site, tab, title, thumbnail, json.dumps(options), output_root,
                 input_path, folder, int(batch), origin, account_id, subscription_id, state, top + 1, not_before,
                 len(items or []), now, now))
            job_id = int(cursor.lastrowid or 0)
            if items:
                self._insert_items(db, job_id, items)
        return job_id

    @staticmethod
    def _insert_items(db: sqlite3.Connection, job_id: int, items: list[dict[str, Any]]) -> None:
        """Add listed videos to a job (filling in what an earlier listing left blank) and recount them."""
        db.executemany(
            "INSERT INTO job_items (job_id, item_id, idx, title, duration, url, thumbnail) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (job_id, item_id) DO UPDATE SET"
            " title = CASE WHEN title = '' THEN excluded.title ELSE title END,"
            " duration = CASE WHEN duration = 0 THEN excluded.duration ELSE duration END,"
            " url = CASE WHEN url = '' THEN excluded.url ELSE url END,"
            " thumbnail = CASE WHEN thumbnail = '' THEN excluded.thumbnail ELSE thumbnail END",
            [(job_id, str(item["id"]), int(item.get("index") or i + 1), str(item.get("title") or ""),
              float(item.get("duration") or 0), str(item.get("url") or ""), str(item.get("thumbnail") or ""))
             for i, item in enumerate(items) if item.get("id")])
        db.execute("UPDATE jobs SET items_total = (SELECT COUNT(*) FROM job_items WHERE job_id = ?) WHERE id = ?",
                   (job_id, job_id))

    def job(self, job_id: int) -> dict[str, Any] | None:
        """One job."""
        return self._one("SELECT * FROM jobs WHERE id = ?", (job_id,))

    def jobs(self, states: Iterable[str] | None = None) -> list[dict[str, Any]]:
        """Jobs in queue order, optionally only in some states."""
        if states is None:
            return self._rows("SELECT * FROM jobs ORDER BY position")
        wanted = tuple(states)
        marks = ",".join("?" * len(wanted))
        return self._rows(f"SELECT * FROM jobs WHERE state IN ({marks}) ORDER BY position", wanted)

    def update_job(self, job_id: int, **fields: Any) -> None:
        """Change some of a job's columns."""
        unknown = set(fields) - _JOB_FIELDS
        if unknown:
            raise ValueError(f"Unknown job fields: {sorted(unknown)}")
        if not fields:
            return
        fields["updated"] = time.time()
        columns = ", ".join(f"{name} = ?" for name in fields)
        with self._transaction() as db:
            db.execute(f"UPDATE jobs SET {columns} WHERE id = ?", (*fields.values(), job_id))

    def place_job(self, job_id: int, anchor_id: int, after: bool = False) -> None:
        """Put a job just before (or `after`) another one in the queue's order."""
        with self._transaction() as db:
            order = [row[0] for row in db.execute("SELECT id FROM jobs ORDER BY position")]
            if job_id not in order or anchor_id not in order or job_id == anchor_id:
                return
            order.remove(job_id)
            order.insert(order.index(anchor_id) + (1 if after else 0), job_id)
            db.executemany("UPDATE jobs SET position = ? WHERE id = ?", [(i + 1, jid) for i, jid in enumerate(order)])

    def delete_jobs(self, job_ids: Iterable[int]) -> None:
        """Remove jobs (their items go with them); their files stay in the library under no job.

        SQLite gives a new job the next free number, which can be a removed job's, so a record still
        naming that job would pass for the new one's file (its Play button, Remove with its files).
        """
        ids = [(job_id,) for job_id in job_ids]
        with self._transaction() as db:
            db.executemany("UPDATE history SET job_id = NULL WHERE job_id = ?", ids)
            db.executemany("DELETE FROM jobs WHERE id = ?", ids)

    def recover(self) -> list[int]:
        """After a crash or restart, put jobs that were running back in the queue; returns their ids."""
        running = [row["id"] for row in self.jobs(("running", "retry_wait"))]
        with self._transaction() as db:
            db.execute("UPDATE jobs SET state = 'queued', updated = ? WHERE state IN ('running', 'retry_wait')",
                       (time.time(),))
        return running

    def job_items(self, job_id: int) -> list[dict[str, Any]]:
        """A job's selected playlist items in order."""
        return self._rows("SELECT * FROM job_items WHERE job_id = ? ORDER BY idx", (job_id,))

    def set_item_state(self, job_id: int, item_id: str, state: str, message: str = "") -> None:
        """Record one item's outcome."""
        self.set_item_states(job_id, [(item_id, state, message)])

    def add_items(self, job_id: int, items: list[dict[str, Any]]) -> None:
        """Add videos a playlist listed (id, title, index, duration, url, thumbnail) to a job."""
        if items:
            with self._transaction() as db:
                self._insert_items(db, job_id, items)

    def set_item_states(self, job_id: int, states: Iterable[tuple[str, str, str]]) -> None:
        """Record items' outcomes, (item id, state, message), adding an item the job hadn't listed.

        A video this run saved stays saved: a later attempt's archive check calls it "archived", and a
        state the download sent before its file arrived (a set-aside video "pending" again) can reach
        the store after it. Try again and Download again put saved videos back with reset_items.
        """
        rows = [(job_id, item_id, job_id, state, message) for item_id, state, message in states if item_id]
        if not rows:
            return
        with self._transaction() as db:
            db.executemany(
                "INSERT INTO job_items (job_id, item_id, idx, state, message) VALUES (?, ?,"
                " (SELECT COALESCE(MAX(idx), 0) + 1 FROM job_items WHERE job_id = ?), ?, ?)"
                " ON CONFLICT (job_id, item_id) DO UPDATE SET state = excluded.state, message = excluded.message"
                " WHERE job_items.state != 'done'", rows)
            db.execute("UPDATE jobs SET items_total = (SELECT COUNT(*) FROM job_items WHERE job_id = ?) WHERE id = ?",
                       (job_id, job_id))

    def reset_items(self, job_id: int, states: Iterable[str]) -> None:
        """Put items in these states back to waiting (Try again, Download again, Resume)."""
        wanted = tuple(states)
        if not wanted:
            return
        marks = ",".join("?" * len(wanted))
        with self._transaction() as db:
            db.execute(f"UPDATE job_items SET state = 'pending', message = '' WHERE job_id = ? AND state IN ({marks})",
                       (job_id, *wanted))

    def retitle_item(self, job_id: int, item_id: str, title: str) -> None:
        """Give a listed video its own title once known (a list may name none, or only a guess from its link)."""
        with self._transaction() as db:
            db.execute("UPDATE job_items SET title = ? WHERE job_id = ? AND item_id = ? AND title != ?",
                       (title, job_id, item_id, title))

    def describe_items(self, job_id: int, details: Iterable[tuple[str, str, float, str]]) -> None:
        """Fill in listed videos' titles, lengths, and thumbnails, (item id, title, duration, thumbnail),
        where their list left them blank; a video no longer listed is left out."""
        rows = [(title, duration, thumbnail, job_id, item_id) for item_id, title, duration, thumbnail in details]
        if not rows:
            return
        with self._transaction() as db:
            db.executemany(
                "UPDATE job_items SET title = CASE WHEN title = '' THEN ? ELSE title END,"
                " duration = CASE WHEN duration = 0 THEN ? ELSE duration END,"
                " thumbnail = CASE WHEN thumbnail = '' THEN ? ELSE thumbnail END"
                " WHERE job_id = ? AND item_id = ?", rows)

    def drop_item(self, job_id: int, item_id: str) -> None:
        """Remove a listed entry that turned out to be a list of its own (its videos are listed instead)."""
        with self._transaction() as db:
            db.execute("DELETE FROM job_items WHERE job_id = ? AND item_id = ? AND state = 'pending'", (job_id, item_id))
            db.execute("UPDATE jobs SET items_total = (SELECT COUNT(*) FROM job_items WHERE job_id = ?) WHERE id = ?",
                       (job_id, job_id))

    def forget_item(self, job_id: int, item_id: str) -> None:
        """Take a saved video out of its list's download, which keeps the others (it moved into a vault)."""
        with self._transaction() as db:
            db.execute("DELETE FROM job_items WHERE job_id = ? AND item_id = ?", (job_id, item_id))
            db.execute("UPDATE jobs SET items_total = (SELECT COUNT(*) FROM job_items WHERE job_id = ?),"
                       " files_done = MAX(files_done - 1, 0) WHERE id = ?", (job_id, job_id))

    def item_number(self, job_id: int, item_id: str) -> int:
        """Where a video is in its job's list, from 1 (0 when the list doesn't hold it)."""
        row = self._one("SELECT COUNT(*) AS n FROM job_items WHERE job_id = ? AND idx <= "
                        "(SELECT idx FROM job_items WHERE job_id = ? AND item_id = ?)", (job_id, job_id, item_id))
        return int(row["n"]) if row else 0

    def item_counts(self, job_id: int) -> dict[str, int]:
        """How many of a job's items are in each state."""
        return {str(row["state"]): int(row["n"]) for row in self._rows(
            "SELECT state, COUNT(*) AS n FROM job_items WHERE job_id = ? GROUP BY state", (job_id,))}

    # ── History ───────────────────────────────────────────────────────────

    def last_file(self, job_id: int) -> str:
        """The newest file a download saved ("" when it saved none)."""
        row = self._one("SELECT filepath FROM history WHERE job_id = ? ORDER BY finished DESC, id DESC LIMIT 1",
                        (job_id,))
        return str(row["filepath"]) if row else ""

    def history_record(self, history_id: int) -> dict[str, Any] | None:
        """One library record."""
        return self._one("SELECT * FROM history WHERE id = ?", (history_id,))

    def history_for_job(self, job_id: int) -> list[dict[str, Any]]:
        """The library records of the files a download saved, oldest first."""
        return self._rows("SELECT * FROM history WHERE job_id = ? ORDER BY finished, id", (job_id,))

    def history_of_video(self, site: str, video_ids: Iterable[str], url: str) -> list[dict[str, Any]]:
        """Library records of one video (by its ID on the site, or its link), newest first. A site may name a
        file's page differently from the link it was asked for by, so its download's link counts too.

        Many IDs (a channel's thousands) are asked in parts, under SQLite's limit on query values.
        """
        ids = [video_id for video_id in video_ids if video_id]
        rows: dict[int, dict[str, Any]] = {}
        for start in range(0, len(ids), _IDS_PER_QUERY):
            part = ids[start:start + _IDS_PER_QUERY]
            for row in self._rows(f"SELECT * FROM history WHERE site = ? AND video_id IN ({', '.join('?' * len(part))})",
                                  [site, *part]):
                rows[int(row["id"])] = row
        if url:
            for row in self._rows("SELECT * FROM history WHERE url = ? OR job_id IN "
                                  "(SELECT id FROM jobs WHERE url = ? AND items_total <= 1)", (url, url)):
                rows[int(row["id"])] = row
        return sorted(rows.values(), key=lambda row: (row["finished"], row["id"]), reverse=True)

    def history_for_path(self, filepath: str) -> dict[str, Any] | None:
        """The library record of a file, if it was downloaded here."""
        return self._one("SELECT * FROM history WHERE filepath = ?", (filepath,))

    # ── Playback ──────────────────────────────────────────────────────────

    def save_position(self, filepath: str, position: float, duration: float) -> None:
        """Remember where playback of a file stopped, in seconds."""
        with self._transaction() as db:
            db.execute("INSERT OR REPLACE INTO playback (filepath, position, duration, updated) VALUES (?, ?, ?, ?)",
                       (filepath, position, duration, time.time()))
            # Keep the newest MAX_POSITIONS; older ones are rarely resumed.
            db.execute("DELETE FROM playback WHERE filepath NOT IN "
                       "(SELECT filepath FROM playback ORDER BY updated DESC LIMIT ?)", (MAX_POSITIONS,))

    def position_for(self, filepath: str) -> float:
        """Where playback of a file stopped, in seconds (0 when it wasn't, or it finished)."""
        row = self._one("SELECT position FROM playback WHERE filepath = ?", (filepath,))
        return float(row["position"]) if row else 0.0

    def clear_position(self, filepath: str) -> None:
        """Forget a file's playback position (it played to the end)."""
        with self._transaction() as db:
            db.execute("DELETE FROM playback WHERE filepath = ?", (filepath,))

    # ── The Browser page's history ────────────────────────────────────────

    def note_visit(self, address: str, title: str) -> None:
        """Remember a page opened on the Browser page, or count another visit to it."""
        with self._transaction() as db:
            db.execute("INSERT INTO web_visits (address, title, updated) VALUES (?, ?, ?) ON CONFLICT (address) DO "
                       "UPDATE SET title = excluded.title, visits = visits + 1, updated = excluded.updated",
                       (address, title, time.time()))
            db.execute("DELETE FROM web_visits WHERE address NOT IN "
                       "(SELECT address FROM web_visits ORDER BY updated DESC, rowid DESC LIMIT ?)", (MAX_VISITS,))

    def name_visit(self, address: str, title: str) -> None:
        """Give a remembered page the title it has now; one that was cleared stays cleared."""
        with self._transaction() as db:
            db.execute("UPDATE web_visits SET title = ? WHERE address = ?", (title, address))

    def visits(self, words: str, limit: int) -> list[dict[str, Any]]:
        """Pages whose address or title holds every one of these words, the most visited first."""
        where, marks = _matching(words)
        return self._rows(f"SELECT address, title FROM web_visits WHERE {where} "
                          "ORDER BY visits DESC, updated DESC, rowid DESC LIMIT ?", [*marks, limit])

    def latest_visits(self, words: str, limit: int) -> list[dict[str, Any]]:
        """Pages that match these words, the last opened first, each with when that was (`updated`)."""
        where, marks = _matching(words)
        return self._rows(f"SELECT address, title, updated FROM web_visits WHERE {where} "
                          "ORDER BY updated DESC, rowid DESC LIMIT ?", [*marks, limit])

    def forget_visits(self, addresses: Iterable[str]) -> None:
        """Forget some of the pages opened on the Browser page."""
        with self._transaction() as db:
            db.executemany("DELETE FROM web_visits WHERE address = ?", [(address,) for address in addresses])

    def clear_visits(self) -> None:
        """Forget every page opened on the Browser page."""
        with self._transaction() as db:
            db.execute("DELETE FROM web_visits")

    # ── The Browser page's tabs and speed dial ────────────────────────────

    def open_tabs(self) -> list[dict[str, Any]]:
        """Normal's tabs as they were last saved, in their order."""
        return self._rows("SELECT address, title, front, set_key, set_name, set_color, set_folded"
                          " FROM web_tabs ORDER BY position")

    def save_tabs(self, tabs: Iterable[dict[str, Any]]) -> None:
        """Keep these tabs, as open_tabs() gives them, in place of the last ones."""
        with self._transaction() as db:
            db.execute("DELETE FROM web_tabs")
            db.executemany("INSERT INTO web_tabs (position, address, title, front, set_key, set_name, set_color, set_folded)"
                           " VALUES (:position, :address, :title, :front, :set_key, :set_name, :set_color, :set_folded)",
                           [{**tab, "position": place} for place, tab in enumerate(tabs)])

    def speed_dial(self) -> list[dict[str, Any]]:
        """The speed dial's tiles, in their order."""
        return self._rows("SELECT id, address, title FROM speed_dial ORDER BY position, id")

    def add_dial(self, address: str, title: str) -> bool:
        """Add a tile at the end; False when its address is there already."""
        with self._transaction() as db:
            added = db.execute("INSERT OR IGNORE INTO speed_dial (address, title, position) VALUES "
                               "(?, ?, (SELECT COALESCE(MAX(position), -1) + 1 FROM speed_dial))", (address, title))
            return added.rowcount > 0

    def change_dial(self, dial_id: int, address: str, title: str) -> bool:
        """Change a tile; False when another one has the address."""
        with self._transaction() as db:
            return db.execute("UPDATE OR IGNORE speed_dial SET address = ?, title = ? WHERE id = ?",
                              (address, title, dial_id)).rowcount > 0

    def remove_dial(self, dial_id: int) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM speed_dial WHERE id = ?", (dial_id,))

    def arrange_dials(self, dial_ids: Iterable[int]) -> None:
        """Keep the tiles in this order."""
        with self._transaction() as db:
            db.executemany("UPDATE speed_dial SET position = ? WHERE id = ?", list(enumerate(dial_ids)))

    def add_history(self, filepath: str, **fields: Any) -> int:
        """Record a finished file (replacing an older record of the same path)."""
        allowed = {"job_id", "video_id", "site", "kind", "title", "uploader", "url", "height", "duration", "size",
                   "thumbnail", "group_key", "group_title", "position", "output_root", "subtitles", "lyrics"}
        values = {key: value for key, value in fields.items() if key in allowed and value is not None}
        values["filepath"] = filepath
        values["finished"] = fields.get("finished") or time.time()
        columns = ", ".join(values)
        marks = ", ".join("?" * len(values))
        with self._transaction() as db:
            cursor = db.execute(f"INSERT OR REPLACE INTO history ({columns}) VALUES ({marks})", tuple(values.values()))
            return int(cursor.lastrowid or 0)

    def history(self, query: str = "", kind: str = "", site: str = "", offset: int = 0,
                limit: int = 100) -> list[dict[str, Any]]:
        """Finished files that are still there, newest first, filtered by text, type, and site."""
        where, params = self._history_filter(query, kind, site)
        return self._rows(f"SELECT * FROM history {where} ORDER BY finished DESC LIMIT ? OFFSET ?",
                          (*params, limit, offset))

    def history_ids(self, query: str = "", kind: str = "", site: str = "") -> list[int]:
        """The ids of every finished file the filters match, newest first (Select all)."""
        where, params = self._history_filter(query, kind, site)
        return [int(row["id"]) for row in self._rows(f"SELECT id FROM history {where} ORDER BY finished DESC", params)]

    def history_count(self, query: str = "", kind: str = "", site: str = "") -> int:
        """How many finished files match the filters."""
        where, params = self._history_filter(query, kind, site)
        row = self._one(f"SELECT COUNT(*) AS n FROM history {where}", params)
        return int(row["n"]) if row else 0

    # A Library row: a playlist or channel folder's files together, or one file of its own. Files not
    # yet given a group (NULL) stand alone until the Library works theirs out.
    _UNIT = "COALESCE(NULLIF(group_key, ''), 'f:' || id)"

    def history_units(self, query: str = "", kind: str = "", site: str = "", offset: int = 0,
                      limit: int = 100) -> list[dict[str, Any]]:
        """The Library's rows, newest first: {unit, group_key, newest, files} for each group or single file.

        `unit` is "f:<id>" for a file of its own, else its group's key; only files the filters match count.
        """
        where, params = self._history_filter(query, kind, site)
        return self._rows(f"SELECT {self._UNIT} AS unit, MAX(group_key) AS group_key, MAX(finished) AS newest,"
                          f" COUNT(*) AS files, MIN(id) AS first_id FROM history {where} GROUP BY unit"
                          f" ORDER BY newest DESC, first_id DESC LIMIT ? OFFSET ?", (*params, limit, offset))

    def history_unit_count(self, query: str = "", kind: str = "", site: str = "") -> int:
        """How many Library rows the filters give (groups count once)."""
        where, params = self._history_filter(query, kind, site)
        row = self._one(f"SELECT COUNT(DISTINCT {self._UNIT}) AS n FROM history {where}", params)
        return int(row["n"]) if row else 0

    def group_history(self, group_key: str, query: str = "", kind: str = "", site: str = "") -> list[dict[str, Any]]:
        """A group's files the filters match, in playlist order (then oldest first)."""
        where, params = self._history_filter(query, kind, site)
        return self._rows(f"SELECT * FROM history {where} AND group_key = ?"
                          " ORDER BY CASE WHEN position > 0 THEN 0 ELSE 1 END, position, finished, id",
                          (*params, group_key))

    def history_without_group(self) -> list[dict[str, Any]]:
        """Files whose playlist or channel folder hasn't been worked out (saved by 1.0.0 or before groups)."""
        return self._rows("SELECT * FROM history WHERE group_key IS NULL")

    def set_history_groups(self, groups: Iterable[tuple[int, str, str]]) -> None:
        """Record files' groups: (history id, group key or "", group title or "")."""
        with self._transaction() as db:
            db.executemany("UPDATE history SET group_key = ?, group_title = ? WHERE id = ?",
                           [(key, title, history_id) for history_id, key, title in groups])

    def history_sites(self) -> list[str]:
        """The sites in the library, for the filter."""
        return [row["site"] for row in self._rows("SELECT DISTINCT site FROM history WHERE site != '' AND missing = 0 ORDER BY site")]

    def saved_files(self) -> list[dict[str, Any]]:
        """Every record's id, file, and whether the file was last found missing."""
        return self._rows("SELECT id, filepath, missing FROM history")

    def set_missing(self, history_ids: Iterable[int], missing: bool) -> None:
        """Files went from where they were saved, which takes them out of the Library, or came back."""
        with self._transaction() as db:
            db.executemany("UPDATE history SET missing = ? WHERE id = ?", [(int(missing), item) for item in history_ids])

    def drop_recycled(self, records: Iterable[dict[str, Any]]) -> None:
        """Take files the app moved to the Recycle Bin out of the Library, where one restored shows again. One
        without a link (a private download's) leaves nothing behind."""
        records = list(records)
        self.set_missing([int(record["id"]) for record in records if record["url"]], True)
        self.delete_history(int(record["id"]) for record in records if not record["url"])

    def drop_replaced(self, filepath: str, url: str, kind: str) -> bool:
        """Take out of the Trash what the file just saved at `filepath` replaces; True when there was any."""
        with self._transaction() as db:
            return db.execute("DELETE FROM history WHERE missing = 1 AND (filepath = ? OR (url != '' AND url = ? AND kind = ?))",
                              (filepath, url, kind)).rowcount > 0

    def delete_history(self, history_ids: Iterable[int]) -> None:
        """Remove records (the files stay)."""
        with self._transaction() as db:
            db.executemany("DELETE FROM history WHERE id = ?", [(item,) for item in history_ids])

    @staticmethod
    def _history_filter(query: str, kind: str, site: str) -> tuple[str, list[Any]]:
        # Without a link (a private download) there is nothing to do with a file that is gone.
        clauses, params = ["missing = 1 AND url != ''" if kind == TRASH else "missing = 0"], []
        if query:
            clauses.append("(title LIKE ? ESCAPE '\\' OR uploader LIKE ? ESCAPE '\\' OR filepath LIKE ? ESCAPE '\\')")
            params += [_like(query)] * 3
        if kind and kind != TRASH:
            clauses.append("kind = ?")
            params.append(kind)
        if site:
            clauses.append("site = ?")
            params.append(site)
        return "WHERE " + " AND ".join(clauses), params

    # ── Subscriptions ─────────────────────────────────────────────────────

    def add_subscription(self, url: str, title: str, site: str, options: dict[str, Any], output_root: str,
                         interval_hours: int, auto_download: bool, account_id: int | None,
                         next_check: float) -> int:
        """Watch a channel or playlist; returns the id (an existing subscription keeps its id)."""
        with self._transaction() as db:
            db.execute(
                "INSERT OR IGNORE INTO subscriptions (url, title, site, options_json, output_root, interval_hours,"
                " auto_download, account_id, next_check, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (url, title, site, json.dumps(options), output_root, interval_hours, int(auto_download), account_id,
                 next_check, time.time()))
            return int(db.execute("SELECT id FROM subscriptions WHERE url = ?", (url,)).fetchone()[0])

    def subscriptions(self) -> list[dict[str, Any]]:
        """Every subscription, by title."""
        return self._rows("SELECT * FROM subscriptions ORDER BY title COLLATE NOCASE")

    def subscription(self, sub_id: int) -> dict[str, Any] | None:
        """One subscription."""
        return self._one("SELECT * FROM subscriptions WHERE id = ?", (sub_id,))

    def due_subscriptions(self, now: float) -> list[dict[str, Any]]:
        """Enabled subscriptions whose next check time has come, longest overdue first."""
        return self._rows("SELECT * FROM subscriptions WHERE enabled = 1 AND next_check <= ? ORDER BY next_check",
                          (now,))

    def update_subscription(self, sub_id: int, **fields: Any) -> None:
        """Change some of a subscription's columns."""
        unknown = set(fields) - _SUB_FIELDS
        if unknown:
            raise ValueError(f"Unknown subscription fields: {sorted(unknown)}")
        if fields:
            columns = ", ".join(f"{name} = ?" for name in fields)
            with self._transaction() as db:
                db.execute(f"UPDATE subscriptions SET {columns} WHERE id = ?", (*fields.values(), sub_id))

    def delete_subscription(self, sub_id: int) -> None:
        """Stop watching (downloaded files and the archive stay)."""
        with self._transaction() as db:
            db.execute("DELETE FROM subscriptions WHERE id = ?", (sub_id,))

    def mark_pending(self, sub_id: int, uploads: Iterable[dict[str, Any]]) -> None:
        """Keep uploads a check found for Download new, with their own links and titles."""
        with self._transaction() as db:
            db.executemany("INSERT OR REPLACE INTO subscription_seen (sub_id, video_id, status, url, title) "
                           "VALUES (?, ?, 'pending', ?, ?)",
                           [(sub_id, str(upload["id"]), str(upload.get("url") or ""), str(upload.get("title") or ""))
                            for upload in uploads if upload.get("id")])

    def pending_uploads(self, sub_id: int) -> list[dict[str, Any]]:
        """The uploads waiting for Download new: id, url, and title (url and title "" for ones kept by 1.0.0)."""
        return self._rows("SELECT video_id AS id, url, title FROM subscription_seen WHERE sub_id = ? AND "
                          "status = 'pending'", (sub_id,))

    def seen(self, sub_id: int) -> dict[str, str]:
        """Items a subscription already queued or skipped: {video id: status}."""
        return {row["video_id"]: row["status"]
                for row in self._rows("SELECT video_id, status FROM subscription_seen WHERE sub_id = ?", (sub_id,))}

    def mark_seen(self, sub_id: int, video_ids: Iterable[str], status: str) -> None:
        """Remember items so later checks don't queue them again."""
        with self._transaction() as db:
            db.executemany("INSERT OR REPLACE INTO subscription_seen (sub_id, video_id, status) VALUES (?, ?, ?)",
                           [(sub_id, video_id, status) for video_id in video_ids])

    # ── Sign-in records (no secrets) ──────────────────────────────────────

    def save_account(self, site: str, label: str, method: str, domains: list[str], browser: str = "",
                     expires: float = 0.0) -> int:
        """Create or replace the sign-in record for a site; returns its id."""
        now = time.time()
        with self._transaction() as db:
            existing = db.execute("SELECT id, created FROM accounts WHERE site = ?", (site,)).fetchone()
            if existing:
                db.execute("UPDATE accounts SET label = ?, method = ?, browser = ?, domains_json = ?, status = 'ok',"
                           " refreshed = ?, expires = ? WHERE id = ?",
                           (label, method, browser, json.dumps(domains), now, expires, existing[0]))
                return int(existing[0])
            cursor = db.execute(
                "INSERT INTO accounts (site, label, method, browser, domains_json, created, refreshed, expires)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (site, label, method, browser, json.dumps(domains), now, now, expires))
            return int(cursor.lastrowid or 0)

    def accounts(self) -> list[dict[str, Any]]:
        """Every sign-in record."""
        return self._rows("SELECT * FROM accounts ORDER BY label COLLATE NOCASE")

    def account(self, account_id: int) -> dict[str, Any] | None:
        """One sign-in record."""
        return self._one("SELECT * FROM accounts WHERE id = ?", (account_id,))

    def account_for_site(self, site: str) -> dict[str, Any] | None:
        """The sign-in record for a site key, if any."""
        return self._one("SELECT * FROM accounts WHERE site = ?", (site,))

    def update_account(self, account_id: int, **fields: Any) -> None:
        """Change some of a sign-in record's columns."""
        unknown = set(fields) - _ACCOUNT_FIELDS
        if unknown:
            raise ValueError(f"Unknown account fields: {sorted(unknown)}")
        if fields:
            columns = ", ".join(f"{name} = ?" for name in fields)
            with self._transaction() as db:
                db.execute(f"UPDATE accounts SET {columns} WHERE id = ?", (*fields.values(), account_id))

    def delete_account(self, account_id: int) -> None:
        """Forget a sign-in record; jobs that used it keep running without it."""
        with self._transaction() as db:
            db.execute("UPDATE jobs SET account_id = NULL WHERE account_id = ?", (account_id,))
            db.execute("UPDATE subscriptions SET account_id = NULL WHERE account_id = ?", (account_id,))
            db.execute("DELETE FROM accounts WHERE id = ?", (account_id,))


class _Transaction:
    """BEGIN IMMEDIATE ... COMMIT under the store's lock, rolled back on an exception."""

    def __init__(self, db: sqlite3.Connection, lock: threading.RLock,
                 report: Callable[[BaseException | None], None]) -> None:
        self._db = db
        self._lock = lock
        self._report = report

    def __enter__(self) -> sqlite3.Connection:
        self._lock.acquire()
        try:
            self._db.execute("BEGIN IMMEDIATE")
        except BaseException as error:
            self._lock.release()
            self._report(error)
            raise
        return self._db

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: Any) -> None:
        try:
            if kind is None:
                self._db.execute("COMMIT")
        except sqlite3.Error as failed:
            error = failed
            raise
        finally:
            # A full drive can end the transaction by itself, or leave a failed COMMIT's open.
            if self._db.in_transaction:
                self._db.execute("ROLLBACK")
            self._lock.release()
            self._report(error)


# ── Repairing a damaged library ───────────────────────────────────────────────

def _beside(path: Path, what: str) -> Path:
    return path.with_name(f"{path.stem}.{what}{path.suffix}")


def _put_in_place(rescued: Path, path: Path) -> None:
    """Move the damaged library aside, with the changes waiting beside it, and the rescued one into its
    place. Cut off anywhere, the next start goes on from here (see Store)."""
    damaged = _beside(path, "damaged")
    if path.exists():
        os.replace(path, damaged)
    waiting = Path(f"{path}-wal")  # must not meet the new library, which SQLite would apply it to
    if waiting.exists():
        os.replace(waiting, f"{damaged}-wal")
    Path(f"{path}-shm").unlink(missing_ok=True)
    os.replace(rescued, path)


def _repair(path: Path, rescued: Path) -> str:
    """Copy what a damaged library still gives into a new one and put that in its place; returns what to
    tell the user. The damaged file stays beside it when some of it couldn't be read."""
    for leftover in (rescued, Path(f"{rescued}-wal"), Path(f"{rescued}-shm")):
        leftover.unlink(missing_ok=True)
    new = Store(rescued)
    old = sqlite3.connect(str(path), timeout=10, isolation_level=None)
    try:
        kept, whole = _copy_rows(old, new._db)
    finally:
        old.close()
        new.close()
    _put_in_place(rescued, path)
    if whole:
        for left in (_beside(path, "damaged"), Path(f"{_beside(path, 'damaged')}-wal")):
            left.unlink(missing_ok=True)
        return "The app's library was damaged and has been repaired."
    if kept:
        return "The app's library was damaged and has been repaired. Some entries may be missing; your files are safe."
    return "The app's library was damaged and couldn't be read, so it starts empty. Your files are safe."


def _copy_rows(old: sqlite3.Connection, new: sqlite3.Connection) -> tuple[int, bool]:
    """Copy every row that can be read into the new library; (how many, whether nothing was unreadable)."""
    kept, whole = 0, True
    new.execute("PRAGMA foreign_keys=OFF")
    new.execute("BEGIN IMMEDIATE")
    tables = [str(row[0]) for row in new.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    for table in tables:
        wanted = [str(row[1]) for row in new.execute(f"PRAGMA table_info({table})")]
        try:
            present = {str(row[1]) for row in old.execute(f"PRAGMA table_info({table})")}
        except sqlite3.DatabaseError:
            whole = False
            continue
        columns = [column for column in wanted if column in present]
        if not columns:
            continue
        rows, complete = _readable_rows(old, table, columns)
        whole &= complete
        if table == "speed_dial" and rows:
            new.execute("DELETE FROM speed_dial")  # the start pages a new library begins with
        names, marks = ", ".join(columns), ", ".join("?" * len(columns))
        for row in rows:
            try:
                kept += new.execute(f"INSERT OR IGNORE INTO {table} ({names}) VALUES ({marks})", row).rowcount
            except sqlite3.DatabaseError as error:
                if not isinstance(error, (sqlite3.IntegrityError, sqlite3.ProgrammingError)):
                    raise  # the new library itself can't be written
                whole = False
    new.execute("DELETE FROM job_items WHERE job_id NOT IN (SELECT id FROM jobs)")
    new.execute("DELETE FROM subscription_seen WHERE sub_id NOT IN (SELECT id FROM subscriptions)")
    new.execute("COMMIT")
    return kept, whole


def _readable_rows(old: sqlite3.Connection, table: str, columns: list[str]) -> tuple[list[tuple[Any, ...]], bool]:
    """A table's rows up to the first damaged place, and those from its end back to the last one."""
    rows: dict[int, tuple[Any, ...]] = {}
    for order in ("ASC", "DESC"):
        try:
            for rowid, *values in old.execute(f"SELECT rowid, {', '.join(columns)} FROM {table} NOT INDEXED "
                                              f"ORDER BY rowid {order}"):
                rows[rowid] = tuple(values)
            return [rows[rowid] for rowid in sorted(rows)], True
        except (sqlite3.DatabaseError, UnicodeDecodeError):
            continue
    return [rows[rowid] for rowid in sorted(rows)], False
