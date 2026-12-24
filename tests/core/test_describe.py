"""Reading the details of videos a list names by link only: the command, the parallel runs, and
merging what they find into the list (core.describe), against the fake yt-dlp."""

import threading
from pathlib import Path

import pytest

from gfgmd.core import describe as describe_module
from gfgmd.core.analyze import Entry, entry_from
from gfgmd.core.command import Auth
from gfgmd.core.describe import (Details, describe, describe_command, details_from, shared_uploader, unnamed,
                                 with_details)
from gfgmd.core.options import DownloadOptions
from gfgmd.core.progress import pick_thumbnail, title_from_url
from gfgmd.core.runner import run_to_completion
from gfgmd.core.tools import ToolSet

TOOLS = ToolSet("FAKE-YT-DLP", "ffmpeg", "ffprobe", "deno")
LINKS = [(video_id, f"https://fake.test/clip/{video_id}") for video_id in ("x96zaza", "x96wx3i", "gone4", "alias7")]


def fake_runner(prefix: list[str], commands: list[list[str]] | None = None):
    def run(command, on_line, stop=None):
        if commands is not None:
            commands.append(command)
        return run_to_completion(prefix + command[1:], on_line, stop)
    return run


def read_all(prefix: list[str], videos, commands=None, **kwargs) -> dict[str, Details]:
    found: dict[str, Details] = {}
    lock = threading.Lock()

    def keep(details: Details) -> None:
        with lock:
            found[details.id] = details

    describe(videos, TOOLS, Path("cache"), keep, runner=fake_runner(prefix, commands), **kwargs)
    return found


def test_the_command_reads_details_without_downloading_past_videos_that_fail(tmp_path: Path) -> None:
    command = describe_command(["https://fake.test/clip/a", "https://fake.test/clip/b"], TOOLS, tmp_path,
                               Auth(cookies_file="cookies.txt"), DownloadOptions(proxy="socks5://127.0.0.1:9050"),
                               marker="@@gfgr-1:")
    for flag in ("--ignore-config", "--simulate", "--no-playlist", "--ignore-errors", "--ignore-no-formats-error"):
        assert flag in command
    assert "--download-archive" not in command and "--output" not in command
    assert command[command.index("--print") + 1].startswith("video:@@gfgr-1:entry %(.{id,title,duration,")
    assert command[command.index("--proxy") + 1] == "socks5://127.0.0.1:9050"
    assert command[command.index("--cookies") + 1] == "cookies.txt"
    assert command[command.index("--") + 1:] == ["https://fake.test/clip/a", "https://fake.test/clip/b"]


def test_each_video_is_read_once_in_parallel_runs_and_named_by_its_listed_id(fake_ytdlp, monkeypatch) -> None:
    """Runs of two videos each; one that can't be read is passed over, and one whose page names
    itself differently ("real7") is matched back by its link."""
    monkeypatch.setattr(describe_module, "BATCH", 2)
    commands: list[list[str]] = []
    found = read_all(fake_ytdlp, LINKS + [LINKS[0]], commands)
    assert sorted(found) == ["alias7", "x96wx3i", "x96zaza"]
    assert found["x96zaza"] == Details("x96zaza", "Episode x96zaza", 1801.0, "https://img.fake.test/x96zaza/x240",
                                       "Fake TV")
    assert found["alias7"].title == "Episode alias7"
    assert sorted(len(command[command.index("--") + 1:]) for command in commands) == [2, 2]  # the repeat read once


def test_only_the_first_videos_are_read_and_a_stop_ends_the_reading(fake_ytdlp, monkeypatch) -> None:
    monkeypatch.setattr(describe_module, "LIMIT", 1)
    assert list(read_all(fake_ytdlp, LINKS)) == ["x96zaza"]
    stop = threading.Event()
    stop.set()
    assert read_all(fake_ytdlp, LINKS, stop=stop) == {}


@pytest.mark.parametrize("data", [{"id": "x1", "title": ""}, {"id": "other", "title": "T"}, {"title": "T"}])
def test_a_video_without_a_title_or_a_match_is_left_out(data) -> None:
    assert details_from(data, {"x1"}, {"https://fake.test/clip/x1": "x1"}) is None


def test_a_list_named_by_link_only_gets_its_videos_titles() -> None:
    """IDs from the link aren't taken for titles; the entry shows its ID until its details arrive."""
    assert title_from_url("https://www.dailymotion.com/video/x96zaza") == ""
    assert title_from_url("https://soundcloud.com/band/world-on-fire-1") == "World on fire 1"
    listed = entry_from({"id": "x96zaza", "url": "https://www.dailymotion.com/video/x96zaza"}, 1)
    named = entry_from({"id": "aaaaaaaaaaa", "title": "First", "url": "https://fake.test/a"}, 2)
    assert listed is not None and named is not None
    assert (listed.title, listed.named, named.named) == ("x96zaza", False, True)
    assert unnamed([listed, named]) == [("x96zaza", "https://www.dailymotion.com/video/x96zaza")]
    filled = with_details(listed, Details("x96zaza", "Episode 97", 1906.0, "https://img/x240", "Aan TV"))
    assert (filled.title, filled.named, filled.duration, filled.thumbnail) == ("Episode 97", True, 1906.0,
                                                                                "https://img/x240")
    kept = with_details(Entry("b", "b", 1, duration=60.0, thumbnail="mine"), Details("b", "B", 99.0, "theirs"))
    assert (kept.duration, kept.thumbnail) == (60.0, "mine")


def test_a_row_gets_a_medium_thumbnail_whether_the_site_lists_widths_or_heights() -> None:
    by_width = {"thumbnails": [{"url": "small", "width": 120}, {"url": "medium", "width": 336}, {"url": "big", "width": 1280}]}
    by_height = {"thumbnails": [{"url": f"x{height}", "height": height} for height in (60, 180, 240, 1080)]}
    assert pick_thumbnail(by_width) == "medium" and pick_thumbnail(by_height) == "x180"
    assert pick_thumbnail({"thumbnails": [{"url": "a"}, {"url": "b"}]}) == "b"
    assert pick_thumbnail({"thumbnail": "only"}) == "only"


def test_a_list_takes_the_uploader_its_videos_share() -> None:
    def video(uploader: str) -> Details:
        return Details("id", "t", uploader=uploader)
    assert shared_uploader([video("Aan TV"), video(""), video("Aan TV")]) == "Aan TV"
    assert shared_uploader([video("Aan TV"), video("Other")]) == "" and shared_uploader([]) == ""
