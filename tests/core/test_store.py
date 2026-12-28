"""The library database: queue order, recovery, history search, subscriptions, and sign-in records."""

import sqlite3
from pathlib import Path

import pytest

from gfgmd.core.speed_dial import START_PAGES
from gfgmd.core.store import SCHEMA_VERSION, LibraryError, Store, trouble_text


@pytest.fixture
def store(tmp_path: Path) -> Store:
    db = Store(tmp_path / "library.db")
    yield db
    db.close()


def add(store: Store, title: str, **kwargs) -> int:
    return store.add_job(f"https://youtu.be/{title}", "video", title, "youtube", {"kind": "video"}, "C:/D",
                         title=title, **kwargs)


def test_queue_order_and_moves(store: Store) -> None:
    a, b, c = add(store, "a"), add(store, "b"), add(store, "c")
    assert [job["id"] for job in store.jobs()] == [a, b, c]
    store.place_job(c, a)
    assert [job["id"] for job in store.jobs()] == [c, a, b]
    store.place_job(c, b, after=True)
    assert [job["id"] for job in store.jobs()] == [a, b, c]
    store.place_job(a, a)
    store.place_job(a, 999)
    assert [job["id"] for job in store.jobs()] == [a, b, c]


def test_items_and_states(store: Store) -> None:
    job = add(store, "p", items=[{"id": "x", "title": "X"}, {"id": "y", "title": "Y", "index": 5}])
    assert [item["item_id"] for item in store.job_items(job)] == ["x", "y"]
    assert store.job(job)["items_total"] == 2
    store.set_item_state(job, "y", "skipped", "Private video")
    assert store.job_items(job)[1]["state"] == "skipped"
    store.delete_jobs([job])
    assert store.job_items(job) == []


def test_recover_requeues_running_jobs(store: Store) -> None:
    a, b = add(store, "a"), add(store, "b")
    store.update_job(a, state="running")
    store.update_job(b, state="paused")
    assert store.recover() == [a]
    assert [job["state"] for job in store.jobs()] == ["queued", "paused"]


def test_update_rejects_unknown_columns(store: Store) -> None:
    with pytest.raises(ValueError):
        store.update_job(add(store, "a"), id=5)


def test_history_search_and_paging(store: Store) -> None:
    for i in range(30):
        store.add_history(f"C:/D/clip_{i}%.mp4", title=f"Clip {i}", site="youtube" if i % 2 else "vimeo",
                          kind="audio" if i % 3 == 0 else "video", finished=1000 + i)
    assert store.history_count() == 30
    assert [row["title"] for row in store.history(limit=2)] == ["Clip 29", "Clip 28"]
    assert store.history_count(query="Clip 1") == 11  # 1, 10-19
    assert store.history_count(query="%") == 30  # a literal percent sign, not a wildcard
    assert store.history_count(query="_") == 30
    assert store.history_count(site="vimeo", kind="audio") == 5
    assert store.history_sites() == ["vimeo", "youtube"]
    first = store.history(limit=1)[0]
    store.delete_history([first["id"]])
    assert store.history_count() == 29


def test_subscriptions_and_seen(store: Store) -> None:
    sub = store.add_subscription("https://www.youtube.com/@x/videos", "X", "youtube", {}, "C:/D", 6, True, None, 50)
    assert store.add_subscription("https://www.youtube.com/@x/videos", "X", "youtube", {}, "C:/D", 6, True, None,
                                  50) == sub
    assert [row["id"] for row in store.due_subscriptions(100)] == [sub]
    store.update_subscription(sub, next_check=200)
    assert store.due_subscriptions(100) == []
    store.mark_seen(sub, ["a", "b"], "queued")
    store.mark_seen(sub, ["b"], "skipped")
    assert store.seen(sub) == {"a": "queued", "b": "skipped"}


def test_accounts_replace_and_delete(store: Store) -> None:
    first = store.save_account("youtube", "YouTube", "browser", [".youtube.com"])
    assert store.save_account("youtube", "YouTube", "file", [".youtube.com"]) == first
    assert store.account(first)["method"] == "file"
    job = add(store, "a", account_id=first)
    store.delete_account(first)
    assert store.account(first) is None and store.job(job)["account_id"] is None


def test_reopen_keeps_data(tmp_path: Path) -> None:
    db = Store(tmp_path / "library.db")
    add(db, "a")
    db.close()
    again = Store(tmp_path / "library.db")
    assert len(again.jobs()) == 1
    again.close()


def test_a_1_0_0_library_gains_the_jobs_input_file_and_stays_readable(tmp_path: Path) -> None:
    """The new column is added in place, and the layout number 1.0.0 checks stays 2, so it still opens."""
    db = Store(tmp_path / "library.db")
    add(db, "a")
    db.close()
    raw = sqlite3.connect(tmp_path / "library.db")
    raw.execute("ALTER TABLE jobs DROP COLUMN input_path")  # as 1.0.0 left it
    raw.commit()
    raw.close()
    again = Store(tmp_path / "library.db")
    try:
        assert [job["input_path"] for job in again.jobs()] == [""]
        job = add(again, "b", input_path="C:/Videos/b.mp4")
        assert again.job(job)["input_path"] == "C:/Videos/b.mp4"
    finally:
        again.close()
    raw = sqlite3.connect(tmp_path / "library.db")
    assert raw.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 2
    # 1.0.0 inserts by column name; the new column fills in its default.
    raw.execute("INSERT INTO jobs (url, source_kind, source_id, site, options_json, output_root, state, position,"
                " created, updated) VALUES ('u', 'video', 'c', 'youtube', '{}', 'C:/D', 'queued', 9, 0, 0)")
    assert raw.execute("SELECT input_path FROM jobs WHERE source_id = 'c'").fetchone()[0] == ""
    raw.close()


def test_a_removed_jobs_files_stay_in_the_library_under_no_job(store: Store) -> None:
    """A new job may get a removed job's number; the old files must not pass for the new job's."""
    job = add(store, "a")
    store.add_history("C:/V/a.mp4", job_id=job, title="a")
    store.delete_jobs([job])
    assert store.history()[0]["job_id"] is None
    reused = add(store, "b")
    assert store.history_for_job(reused) == [] and store.last_file(reused) == ""


def test_tabs_and_the_speed_dial_are_kept(tmp_path: Path) -> None:
    db = Store(tmp_path / "library.db")
    first = db.speed_dial()
    assert [(row["title"], row["address"]) for row in first] == list(START_PAGES)
    assert db.add_dial("https://a.test/", "A") and not db.add_dial("https://a.test/", "Again")
    added = db.speed_dial()[-1]
    assert not db.change_dial(added["id"], START_PAGES[0][1], "Taken") and db.change_dial(added["id"], "https://b.test/", "B")
    db.arrange_dials([added["id"], *(row["id"] for row in first)])
    db.remove_dial(first[0]["id"])
    one, two = ({"address": f"https://a.test/{number}", "title": title, "front": front, "set_key": 3, "set_name": "Work",
                 "set_color": 2, "set_folded": 0} for number, title, front in ((1, "One", 0), (2, "Two", 1)))
    db.save_tabs([one, two])
    db.save_tabs([two])
    db.close()
    again = Store(tmp_path / "library.db")
    try:
        assert [row["title"] for row in again.speed_dial()] == ["B", *(title for title, _address in START_PAGES[1:])]
        assert again.open_tabs() == [two]
        for row in again.speed_dial():
            again.remove_dial(row["id"])
    finally:
        again.close()
    emptied = Store(tmp_path / "library.db")
    assert emptied.speed_dial() == []  # the first sites don't come back by themselves
    emptied.close()


def test_records_naming_jobs_removed_earlier_are_released_on_open(tmp_path: Path) -> None:
    db = Store(tmp_path / "library.db")
    db.add_history("C:/V/old.mp4", job_id=7, title="old")  # as 1.0.0 left them after Clear finished
    db.close()
    again = Store(tmp_path / "library.db")
    try:
        assert again.history()[0]["job_id"] is None
    finally:
        again.close()


def test_listed_videos_fill_in_and_keep_their_state(store: Store) -> None:
    """A playlist's list arrives on every attempt: new videos are added, known ones keep their state."""
    job = add(store, "p", items=[{"id": "x", "title": "X", "index": 1}])
    store.set_item_state(job, "x", "done")
    store.add_items(job, [{"id": "x", "title": "Renamed", "index": 1, "url": "https://youtu.be/x", "thumbnail": "t.jpg"},
                          {"id": "y", "title": "Y", "index": 2, "duration": 61}])
    items = store.job_items(job)
    assert [(i["item_id"], i["title"], i["state"], i["url"], i["thumbnail"]) for i in items] == [
        ("x", "X", "done", "https://youtu.be/x", "t.jpg"), ("y", "Y", "pending", "", "")]
    assert store.job(job)["items_total"] == 2


def test_item_states_in_bulk(store: Store) -> None:
    job = add(store, "p", items=[{"id": "x", "title": "X"}, {"id": "y", "title": "Y"}])
    store.set_item_state(job, "x", "done")
    # A later attempt's archive check names a video this run saved; it stays saved.
    store.set_item_states(job, [("x", "archived", ""), ("y", "deferred", "No answer"), ("z", "done", "")])
    assert {i["item_id"]: i["state"] for i in store.job_items(job)} == {"x": "done", "y": "deferred", "z": "done"}
    # So does one whose earlier "waiting again" reaches the store after its file did.
    store.set_item_states(job, [("z", "pending", ""), ("z", "failed", "Dropped")])
    assert {i["item_id"]: i["state"] for i in store.job_items(job)}["z"] == "done"
    assert store.job_items(job)[-1]["idx"] == 3 and store.job(job)["items_total"] == 3
    assert store.item_counts(job) == {"done": 2, "deferred": 1}
    store.reset_items(job, ("deferred", "failed"))
    assert store.item_counts(job) == {"done": 2, "pending": 1}
    store.drop_item(job, "y")
    assert [i["item_id"] for i in store.job_items(job)] == ["x", "z"] and store.job(job)["items_total"] == 2


def test_new_columns_reach_a_library_made_before_them(tmp_path: Path) -> None:
    """Folder, batch, song links, Library groups, and kept uploads are added in place, with their
    lookup indexes, without a new layout number."""
    db = Store(tmp_path / "library.db")
    add(db, "a")
    db.add_history("C:/D/a.mp4", title="a")
    db.close()
    raw = sqlite3.connect(tmp_path / "library.db")
    for index in ("history_by_job", "history_by_group", "history_by_video"):
        raw.execute(f"DROP INDEX {index}")
    for table, column in (("jobs", "folder"), ("jobs", "batch"), ("job_items", "url"), ("job_items", "thumbnail"),
                          ("history", "group_key"), ("history", "group_title"), ("history", "position"),
                          ("history", "output_root"), ("history", "subtitles"), ("history", "lyrics"),
                          ("subscription_seen", "url"), ("subscription_seen", "title")):
        raw.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    raw.commit()
    raw.close()
    again = Store(tmp_path / "library.db")
    try:
        record = again.history()[0]
        assert record["group_key"] is None and record["position"] == 0  # to be worked out by the Library
        assert record["output_root"] == ""  # not known for a file saved before it was recorded
        assert (record["subtitles"], record["lyrics"]) == (0, 0)  # unknown for a file saved before v1.0.1
        again.add_history("C:/D/List/b.mp4", title="b", output_root="C:/D", subtitles=1, lyrics=0)
        added = again.history_for_path("C:/D/List/b.mp4")
        assert (added["output_root"], added["subtitles"]) == ("C:/D", 1)
        job = add(again, "b", folder="Mix", batch=True, items=[{"id": "q", "url": "https://youtu.be/q"}])
        assert (again.job(job)["folder"], again.job(job)["batch"]) == ("Mix", 1)
        assert again.job_items(job)[0]["url"] == "https://youtu.be/q"
        indexes = {row["name"] for row in again._rows("SELECT name FROM sqlite_master WHERE type = 'index'")}
        assert {"history_by_job", "history_by_group", "history_by_video"} <= indexes
    finally:
        again.close()


def test_uploads_kept_for_download_new_keep_their_links(tmp_path: Path) -> None:
    """Pending uploads hold their own link and title; marking them queued leaves the pending list."""
    db = Store(tmp_path / "library.db")
    try:
        sub = db.add_subscription("https://soundcloud.com/artist", "Artist", "soundcloud", {}, "C:/D", 6, False, None, 0.0)
        db.mark_pending(sub, [{"id": "123", "url": "https://soundcloud.com/artist/song", "title": "Song"}])
        assert db.pending_uploads(sub) == [{"id": "123", "url": "https://soundcloud.com/artist/song", "title": "Song"}]
        db.mark_seen(sub, ["123"], "queued")
        assert db.pending_uploads(sub) == [] and db.seen(sub) == {"123": "queued"}
    finally:
        db.close()


def test_many_video_ids_are_looked_up_in_parts(tmp_path: Path) -> None:
    """A channel's thousands of IDs stay under SQLite's limit on query values."""
    db = Store(tmp_path / "library.db")
    try:
        db.add_history("C:/D/a.mp4", title="a", video_id="v1199", site="youtube")
        ids = [f"v{number}" for number in range(40000)]
        assert [row["video_id"] for row in db.history_of_video("youtube", ids, "")] == ["v1199"]
    finally:
        db.close()


def test_a_videos_place_in_its_list(tmp_path: Path) -> None:
    db = Store(tmp_path / "library.db")
    try:
        job = add(db, "a", items=[{"id": "x"}, {"id": "y"}, {"id": "z"}])
        assert [db.item_number(job, item) for item in ("x", "z", "missing")] == [1, 3, 0]
    finally:
        db.close()


def test_pages_opened_in_the_browser_are_found_by_their_words(tmp_path: Path) -> None:
    db = Store(tmp_path / "library.db")
    try:
        db.note_visit("https://a.test/harbour", "Harbour at dawn")
        db.note_visit("https://b.test/100%", "Percent")
        for _again in range(2):
            db.note_visit("https://a.test/city", "City at dawn")
        assert [row["title"] for row in db.visits("dawn", 9)] == ["City at dawn", "Harbour at dawn"]  # most visited first
        assert [row["title"] for row in db.visits("dawn a.test/har", 9)] == ["Harbour at dawn"]
        assert [row["title"] for row in db.visits("%", 9)] == ["Percent"]
        assert len(db.visits("", 2)) == 2
        db.name_visit("https://a.test/harbour", "Harbour at noon")
        assert db.visits("noon", 9) == [{"address": "https://a.test/harbour", "title": "Harbour at noon"}]
        db.clear_visits()
        db.name_visit("https://a.test/harbour", "Harbour at dawn")  # a cleared page stays cleared
        assert db.visits("", 9) == []
    finally:
        db.close()


def test_only_the_newest_pages_are_remembered(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("gfgmd.core.store.MAX_VISITS", 3)
    db = Store(tmp_path / "library.db")
    try:
        for number in range(5):
            db.note_visit(f"https://a.test/{number}", str(number))
        assert {row["title"] for row in db.visits("", 9)} == {"2", "3", "4"}
    finally:
        db.close()


# ── Trouble with the file ─────────────────────────────────────────────

def filled(path: Path, count: int = 3000) -> None:
    db = Store(path)
    job = add(db, "job", items=[{"id": f"v{n}", "title": f"Video {n}"} for n in range(50)])
    with db._transaction() as raw:
        raw.executemany("INSERT INTO history (job_id, title, filepath, finished) VALUES (?, ?, ?, ?)",
                        [(job, f"Title {n}", f"C:/Videos/{n}.mp4", n) for n in range(count)])
    db.close()


def test_a_damaged_library_keeps_what_can_be_read(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    filled(path)
    raw = bytearray(path.read_bytes())
    middle = len(raw) // 2 // 4096 * 4096
    raw[middle:middle + 8192] = b"\xff" * 8192
    path.write_bytes(raw)
    db = Store(path)
    assert "repaired" in db.repaired
    assert db.history_count() > 2000 and [job["title"] for job in db.jobs()] == ["job"]
    add(db, "after")
    db.close()
    again = Store(path)
    assert again.repaired == "" and len(again.jobs()) == 2
    again.close()


def test_a_library_that_is_no_database_starts_empty_and_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    path.write_bytes(b"\0" * 20000)
    db = Store(path)
    assert "starts empty" in db.repaired and db.jobs() == [] and len(db.speed_dial()) == len(START_PAGES)
    db.close()
    assert (tmp_path / "library.damaged.db").read_bytes() == b"\0" * 20000


def test_a_repair_cut_off_at_its_last_step_is_finished(tmp_path: Path) -> None:
    filled(tmp_path / "library.rescued.db", 5)
    (tmp_path / "library.db-wal").write_bytes(b"changes of the damaged library")
    db = Store(tmp_path / "library.db")
    assert db.history_count() == 5 and not (tmp_path / "library.rescued.db").exists()
    db.close()


def test_a_newer_library_is_refused_and_not_touched(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    filled(path, 5)
    raw = sqlite3.connect(path)
    raw.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    raw.close()
    with pytest.raises(LibraryError, match="newer version"):
        Store(path)
    assert not (tmp_path / "library.damaged.db").exists()


def test_a_full_drive_is_told_and_writing_goes_on_once_there_is_room(store: Store) -> None:
    heard: list[str] = []
    store.on_trouble = lambda error: heard.append(trouble_text(error))
    job = add(store, "a")
    pages = store._db.execute("PRAGMA page_count").fetchone()[0]
    store._db.execute(f"PRAGMA max_page_count = {pages}")  # SQLite then answers as for a full drive
    with pytest.raises(sqlite3.OperationalError):
        store.update_job(job, message="x" * 100_000)
    assert heard and "full" in heard[0]
    store._db.execute("PRAGMA max_page_count = 1000000")
    store.update_job(job, message="x" * 100_000)
    assert len(store.job(job)["message"]) == 100_000
