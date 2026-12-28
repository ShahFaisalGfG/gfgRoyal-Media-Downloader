# Tests for noticing files that went from the disk, and that came back.

import shutil
import time

import sys

import pytest

from gfgmd.controllers.library_ctrl import LibraryController
from gfgmd.services.context import AppContext
from gfgmd.services.saved_files import SavedFiles, gone_from_disk


def wait_for(qapp, condition, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not condition():
        qapp.processEvents()
        time.sleep(0.005)
    return condition()


@pytest.fixture
def context(tmp_path):
    context = AppContext(tmp_path / "local")
    yield context
    context.close()


def test_files_are_looked_for_where_they_were_saved(tmp_path):
    (tmp_path / "List").mkdir()
    there = tmp_path / "List" / "Film.mp4"
    there.write_bytes(b"v")
    gone = [str(tmp_path / "List" / "Other.mp4"), str(tmp_path / "Away" / "Film.mp4")]
    assert gone_from_disk([str(there), *gone]) == set(gone)
    if sys.platform == "win32":
        assert gone_from_disk([str(there).swapcase()]) == set()  # names there are the same in any case


def test_the_library_leaves_out_a_file_until_it_is_back(qapp, context, tmp_path):
    folder = tmp_path / "Saved"
    folder.mkdir()
    for name, kind in (("film.mp4", "video"), ("song.mp3", "audio"), ("photo.jpg", "photo")):
        (folder / name).write_bytes(b"x")
        context.store.add_history(str(folder / name), title=name, kind=kind, site="vimeo", url=f"https://vimeo.com/{name}")
    library, files, turned = LibraryController(context), SavedFiles(context), []
    files.changed.connect(library.refresh)
    files.changed.connect(lambda: turned.append(True))

    def look():
        turned.clear()
        files.check()
        assert wait_for(qapp, lambda: not files._checking)

    look()
    assert library.total == 3 and not turned
    (folder / "song.mp3").rename(tmp_path / "song.mp3")
    look()
    assert library.total == 2 and turned and [tab["label"] for tab in library.categories][2] == "Audio 0"
    look()
    assert not turned  # nothing new
    away = shutil.move(str(folder), str(tmp_path / "Elsewhere"))
    look()
    assert library.total == 0 and library.siteOptions == [{"label": "All sites", "code": ""}]
    shutil.move(away, str(folder))
    (tmp_path / "song.mp3").rename(folder / "song.mp3")
    look()
    assert library.total == 3 and [row["title"] for row in library.model.rows()] == ["photo.jpg", "song.mp3", "film.mp4"]
    files.shutdown()


def test_a_file_recycled_here_leaves_its_record_only_with_a_link(context, tmp_path):
    ids = [context.store.add_history(str(tmp_path / f"{name}.mp4"), title=name, url=url)
           for name, url in (("shared", "https://vimeo.com/1"), ("private", ""))]
    context.store.drop_recycled([context.store.history_record(item) for item in ids])
    assert context.store.history_count() == 0
    assert [record["id"] for record in context.store.saved_files()] == ids[:1]
