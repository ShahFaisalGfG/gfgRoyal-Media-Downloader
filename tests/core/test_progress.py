"""Output parsing and the progress snapshot."""

import json
import time

import pytest

from gfgmd.core.progress import (PHASE_DOWNLOAD, PHASE_POST, PHASE_WAIT, ProgressTracker, listed_entries,
                                 parse_line, read_convert_progress, stage_of)


def dl(done: int, total: int, fmt: str, vcodec: str, acodec: str, status: str = "downloading") -> str:
    return "@@gfgr:dl " + json.dumps({
        "p": {"status": status, "downloaded_bytes": done, "total_bytes": total, "speed": 1024.0, "eta": 3,
              "fragment_index": 2, "fragment_count": 10},
        "i": {"id": "aaaaaaaaaaa", "format_id": fmt, "vcodec": vcodec, "acodec": acodec}})


def test_parse_kinds() -> None:
    """Recognize the app's lines, errors with their item, warnings, and plain log lines."""
    assert parse_line("out", '@@gfgr:item {"id":"x","title":"T"}').data == {"id": "x", "title": "T"}
    error = parse_line("err", "ERROR: [youtube] abcdefghijk: Private video")
    assert error.kind == "error" and error.data == {"extractor": "youtube", "id": "abcdefghijk"}
    assert parse_line("err", "WARNING: something").kind == "warning"
    assert parse_line("out", "[youtube] Extracting URL").kind == "log"


def test_only_the_runs_own_marker_counts() -> None:
    """A line that starts with another marker (a title posing as the app's line) is plain output."""
    line = '@@gfgr:file {"filepath":"//host/share/a.mp3"}'
    assert parse_line("out", line, "@@gfgr-0123456789abcdef:").kind == "log"
    assert parse_line("out", line.replace("@@gfgr:", "@@gfgr-0123456789abcdef:"), "@@gfgr-0123456789abcdef:").kind == "file"
    tracker = ProgressTracker(marker="@@gfgr-0123456789abcdef:")
    assert tracker.feed("out", line).kind == "log"


def test_an_error_naming_no_video_is_the_downloading_videos() -> None:
    """yt-dlp's "fragment not found" names no video; said mid-download, it is that video's."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"bbbbbbbbbbb","title":"Second"}')
    tracker.feed("out", dl(500, 1000, "137", "avc1", "none"))
    tracker.feed("err", "ERROR: fragment 30 not found, unable to continue")
    assert tracker.errors[-1].data["id"] == "bbbbbbbbbbb"
    idle = ProgressTracker()
    idle.feed("err", "ERROR: Unable to download API page")  # not while a video downloads: the list's
    assert not idle.errors[-1].data.get("id")


def test_parse_tolerates_na_and_bad_json() -> None:
    """Treat yt-dlp's NA as missing and keep going on a damaged line."""
    assert parse_line("out", "@@gfgr:parts NA").data == {"parts": []}
    assert parse_line("out", '@@gfgr:dl {"p":NA,"i":{"id":"x"}}').data == {"p": None, "i": {"id": "x"}}
    assert parse_line("out", "@@gfgr:file {broken").data == {}


def test_two_part_download_weights_by_size() -> None:
    """Weight video and audio parts by their sizes and name the current stage."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"aaaaaaaaaaa","title":"Clip","live_status":"not_live"}')
    tracker.feed("out", '@@gfgr:parts [{"format_id":"137","filesize":3000},{"format_id":"140","filesize":1000}]')
    tracker.feed("out", dl(1500, 3000, "137", "avc1", "none"))
    snap = tracker.snapshot()
    assert snap.stage == "Downloading"
    assert snap.downloaded == 1500 and snap.total == 4000
    assert snap.fragment == "2/10" and snap.speed == 1024.0 and snap.eta == 3
    tracker.feed("out", dl(3000, 3000, "137", "avc1", "none", "finished"))
    tracker.feed("out", dl(500, 1000, "140", "none", "mp4a"))
    snap = tracker.snapshot()
    assert snap.stage == "Downloading"
    assert snap.downloaded == 3500 and abs(snap.item_fraction - 0.875) < 1e-9
    tracker.feed("err", '@@gfgr:pp {"p":{"status":"started","postprocessor":"Merger"},"i":{"id":"x"}}')
    assert tracker.snapshot().stage == "Putting the video together"
    tracker.feed("out", '@@gfgr:file {"id":"aaaaaaaaaaa","filepath":"C:/x.mp4"}')
    assert tracker.snapshot().overall == 1.0
    assert tracker.files == [{"id": "aaaaaaaaaaa", "filepath": "C:/x.mp4"}]


def test_a_stream_without_a_listed_size_shows_no_total() -> None:
    """yt-dlp's estimate for a stream in pieces changes with each piece, so no total shows; the pieces in
    move the bar, over both streams of the video."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"v","title":"Talk"}')
    tracker.feed("out", '@@gfgr:parts [{"format_id":"616","vcodec":"vp09","acodec":"none","filesize":null},'
                        '{"format_id":"140","vcodec":"none","acodec":"mp4a","filesize":1000}]')
    fractions = []
    for done, estimate, index in ((2000, 9000, 2), (4000, 9000, 4), (8000, 9000, 8)):
        tracker.feed("out", "@@gfgr:dl " + json.dumps({
            "p": {"status": "downloading", "downloaded_bytes": done, "total_bytes_estimate": estimate,
                  "fragment_index": index, "fragment_count": 9},
            "i": {"id": "v", "format_id": "616", "vcodec": "vp09", "acodec": "none"}}))
        snap = tracker.snapshot()
        assert (snap.total, snap.downloaded) == (0, done)
        fractions.append(round(snap.item_fraction, 3))
    assert fractions == [0.111, 0.222, 0.444]
    # Without any size, the fragments done show the progress.
    bare = ProgressTracker()
    bare.feed("out", '@@gfgr:dl {"p":{"status":"downloading","downloaded_bytes":10,"fragment_index":3,'
                     '"fragment_count":12},"i":{"id":"v","format_id":"hls"}}')
    assert bare.snapshot().item_fraction == 0.25


def test_the_total_shown_beside_the_quality_holds_through_the_download() -> None:
    """A size the list worked out from the bitrate stays the total (marked approximate) whatever yt-dlp
    estimates as pieces arrive; only the server's exact size replaces it."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"aaaaaaaaaaa","title":"Film"}')
    tracker.feed("out", '@@gfgr:parts [{"format_id":"401","filesize_approx":1000000},{"format_id":"251","filesize":200000}]')

    def piece(done: int, estimate: int) -> int:
        tracker.feed("out", "@@gfgr:dl " + json.dumps({
            "p": {"status": "downloading", "downloaded_bytes": done, "total_bytes_estimate": estimate,
                  "fragment_index": 3, "fragment_count": 40},
            "i": {"format_id": "401"}}))
        return tracker.snapshot().total

    assert [piece(done, estimate) for done, estimate in ((100000, 1050000), (200000, 2900000), (300000, 400000))] \
        == [1200000] * 3
    assert tracker.snapshot().size_approx and round(tracker.snapshot().item_fraction, 4) == 0.25  # as the row says: 0.3 of 1.2 MB
    tracker.feed("out", '@@gfgr:dl {"p":{"status":"downloading","downloaded_bytes":500000,"total_bytes":1100000},'
                        '"i":{"format_id":"401"}}')
    snap = tracker.snapshot()
    assert snap.total == 1300000 and not snap.size_approx  # an exact size replaces any guess
    assert piece(600000, 2000000) == 1300000  # and no estimate replaces it


def stream(done: int, index: int, count: int, fmt: str = "hls-1080p", status: str = "downloading") -> str:
    """A progress line for a stream that comes in pieces; once finished, yt-dlp says its size on disk."""
    sizes = {"total_bytes": done} if status == "finished" else {"total_bytes_estimate": done * 3}
    return "@@gfgr:dl " + json.dumps({"p": {"status": status, "downloaded_bytes": done, "fragment_index": index,
                                            "fragment_count": count, **sizes}, "i": {"format_id": fmt}})


def shown(tracker: ProgressTracker, line: str) -> tuple[int, int, bool]:
    """Feed a line, and what the row then shows: the bytes in, the total, and whether it is an estimate."""
    tracker.feed("out", line)
    snap = tracker.snapshot()
    return snap.downloaded, snap.total, snap.size_approx


@pytest.mark.parametrize("sizes", ['"filesize_approx":180000000,"tbr":9999', '"filesize":null,"filesize_approx":null,"tbr":2400'])
def test_a_combined_streams_size_is_on_the_video_itself(sizes: str) -> None:
    """yt-dlp lists no parts for a stream with picture and sound in one ("parts NA"): its size, or the bitrate
    and length it is worked out from, comes with the video. It holds until the file's own size is known."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"v","title":"Film","duration":600,"format_id":"hls-1080p",%s}' % sizes)
    tracker.feed("out", "@@gfgr:parts NA")
    totals = [shown(tracker, stream(done * 1_000_000, index, 100)) for done, index in ((2, 0), (47, 25), (130, 72), (158, 87))]
    assert totals == [(done * 1_000_000, 180_000_000, True) for done in (2, 47, 130, 158)]
    assert shown(tracker, stream(179_500_000, 100, 100, status="finished")) == (179_500_000, 179_500_000, False)
    tracker.feed("out", '@@gfgr:file {"id":"v","filepath":"C:/x.mp4"}')
    assert tracker.snapshot().stage == "Saved" and tracker.snapshot().overall == 1.0


def test_a_highest_bitrate_is_corrected_once_the_pieces_show_it() -> None:
    """A list that gives only a stream's highest bitrate makes the size far too large; the pieces tell."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"v","title":"Film","duration":600,"format_id":"hls-1080p","tbr":4800}')
    totals = [shown(tracker, stream(int((index + 4) * 1_800_000), index, 100))[1] for index in (5, 15, 25, 40, 60, 90)]
    assert totals == [360_000_000] * 2 + [180_000_000] * 4


def test_a_total_a_little_off_moves_once_and_not_back() -> None:
    """A real 908 second video in 227 pieces: its list's average bitrate makes 174 MB, and the file has 188."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"v","title":"Film","duration":908,"format_id":"hls-1080p","tbr":1535.005}')
    totals = [shown(tracker, stream(int((index + 4) / 227 * 188_000_000), index, 227))[1] for index in range(0, 220)]
    assert totals[0] == totals[150] == 174_223_067
    assert len(set(totals)) == 2 and abs(totals[-1] - 188_000_000) < 1_000_000


def test_the_share_done_goes_with_the_sizes_and_never_back() -> None:
    """Large pieces arrive side by side: few are finished while most bytes are in."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"v","title":"Film","duration":100,"format_id":"hls-1080p","tbr":800}')
    shares = []
    for downloaded, index in ((8_000_000, 1), (9_900_000, 5), (10_100_000, 5), (12_000_000, 6)):
        tracker.feed("out", stream(downloaded, index, 8))
        shares.append(tracker.snapshot().item_fraction)
    assert shares[0] == 0.8 and shares == sorted(shares) and shares[-1] <= 0.999


def test_separate_streams_count_a_finished_one_as_it_is() -> None:
    """The picture's estimate gives way to its size on disk, and the bar doesn't go back for it."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"v","title":"Film","duration":600,"format_id":"dash-v+dash-a","tbr":2600}')
    tracker.feed("out", '@@gfgr:parts [{"format_id":"dash-v","tbr":2400},{"format_id":"dash-a","tbr":160}]')
    assert shown(tracker, stream(90_000_000, 46, 100, "dash-v")) == (90_000_000, 192_000_000, True)
    tracker.feed("out", stream(160_000_000, 97, 100, "dash-v"))
    before = tracker.snapshot().item_fraction
    assert shown(tracker, stream(165_000_000, 100, 100, "dash-v", "finished")) == (165_000_000, 177_000_000, True)
    assert before <= tracker.snapshot().item_fraction < 1
    assert shown(tracker, stream(12_500_000, 100, 100, "dash-a", "finished")) == (177_500_000, 177_500_000, False)


def test_a_part_of_a_video_never_shows_the_whole_ones_size() -> None:
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"v","title":"Film","duration":60,"format_id":"18","filesize":900000000,'
                        '"section_start":30,"section_end":90}')
    assert shown(tracker, stream(5_000_000, 2, 10, "18")) == (5_000_000, 0, True)


def test_an_exact_listed_size_holds_against_estimates() -> None:
    """A part the format list gives an exact size for keeps it, whatever yt-dlp estimates."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"v","title":"Clip"}')
    tracker.feed("out", '@@gfgr:parts [{"format_id":"18","filesize":500000}]')
    tracker.feed("out", '@@gfgr:dl {"p":{"status":"downloading","downloaded_bytes":1000,"total_bytes_estimate":900000},'
                        '"i":{"format_id":"18"}}')
    snap = tracker.snapshot()
    assert snap.total == 500000 and not snap.size_approx


def test_playlist_position_and_archive_skips() -> None:
    """Count items from yt-dlp's position lines, including ones the archive skips."""
    tracker = ProgressTracker()
    tracker.feed("out", "[download] Downloading item 1 of 4")
    tracker.feed("out", "[download] First has already been recorded in the archive")
    tracker.feed("out", "[download] Downloading item 2 of 4")
    tracker.feed("out", '@@gfgr:item {"id":"b","title":"Second"}')
    tracker.feed("out", dl(50, 100, "18", "avc1", "mp4a"))
    snap = tracker.snapshot()
    assert (snap.item_index, snap.item_count, snap.items_done, snap.archived) == (2, 4, 1, 1)
    assert abs(snap.overall - (1 + 0.5) / 4) < 1e-9
    assert tracker.archived_ids == []  # skipped by title: no ID to report
    tracker.feed("out", "[download] vsWerF0nuqM: has already been recorded in the archive")
    assert tracker.archived_ids == ["vsWerF0nuqM"] and tracker.snapshot().archived == 2


def test_live_and_waiting() -> None:
    """Show recording for live streams and the wait before a scheduled one."""
    tracker = ProgressTracker()
    tracker.feed("out", "[wait] Remaining time until next attempt: 01:02:03")
    assert tracker.snapshot().stage == "Waiting for the stream to start"
    assert tracker.snapshot().wait_seconds == 3723
    tracker.feed("out", '@@gfgr:item {"id":"l","title":"Live","live_status":"is_live"}')
    assert tracker.snapshot().stage == "Recording"


def test_audio_conversion_progress_comes_from_ffmpegs_file(tmp_path) -> None:
    """The conversion reports no progress through yt-dlp; ffmpeg's -progress file has it."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"s","title":"Song","duration":200}')
    tracker.feed("out", dl(900, 1000, "251", "none", "opus"))
    assert tracker.snapshot().speed > 0 and tracker.converting_since == 0
    tracker.feed("err", '@@gfgr:pp {"p":{"status":"started","postprocessor":"ExtractAudio"},"i":{"id":"s"}}')
    snap = tracker.snapshot()
    assert snap.stage == "Converting the sound" and snap.duration == 200 and (snap.speed, snap.eta) == (0.0, -1)
    assert tracker.converting_since > 0
    progress = tmp_path / "convert.progress"
    assert read_convert_progress(progress, tracker.converting_since) is None  # not started yet
    progress.write_text("out_time_us=20000000\nspeed=8.0x\nprogress=continue\n"
                        "out_time_us=50000000\nspeed=10.0x\nprogress=continue\n", encoding="utf-8")
    assert read_convert_progress(progress, tracker.converting_since) == (50.0, 10.0)
    # The previous song's file, older than this conversion, isn't read as this one's.
    assert read_convert_progress(progress, tracker.converting_since + 60) is None
    tracker.feed("out", '@@gfgr:file {"id":"s","filepath":"C:/s.mp3"}')
    assert tracker.converting_since == 0


# ── Steps in plain words, playlist files, and stalls ──

def test_steps_are_named_with_or_without_the_ffmpeg_prefix() -> None:
    assert stage_of("ThumbnailsConvertor") == stage_of("FFmpegThumbnailsConvertor") == "Preparing the cover"
    assert stage_of("Merger") == "Putting the video together"
    assert stage_of("FixupM3u8") == stage_of("MoveFilesAfterDownload") == "Finishing up"
    assert stage_of("ExtractAudio", "MP3") == "Converting to MP3" and stage_of("FFmpegExtractAudio") == "Converting the sound"


def test_playlist_files_list_videos_but_not_tabs() -> None:
    info = {"id": "UCx", "entries": [
        {"_type": "url", "ie_key": "YoutubeTab", "id": "UCx", "url": "https://www.youtube.com/@x/videos"},
        {"_type": "url", "ie_key": "Youtube", "id": "aaaaaaaaaaa", "title": "One", "duration": 61,
         "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa",
         "thumbnails": [{"url": "https://i.ytimg.com/small.jpg", "width": 120},
                        {"url": "https://i.ytimg.com/medium.jpg", "width": 336}]},
        {"title": "No ID"},
    ]}
    listed = listed_entries(info, offset=10)
    assert listed == [{"id": "aaaaaaaaaaa", "title": "One", "index": 12, "duration": 61.0,
                       "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa", "thumbnail": "https://i.ytimg.com/medium.jpg"}]
    chosen = {"entries": [{"id": "b", "title": "B"}, {"id": "d", "title": "D"}], "requested_entries": [2, 4]}
    assert [(entry["id"], entry["index"]) for entry in listed_entries(chosen)] == [("b", 2), ("d", 4)]


def test_the_playlist_file_is_handed_over_once_written(tmp_path) -> None:
    tracker = ProgressTracker()
    tracker.feed("out", f"[info] Writing playlist metadata as JSON to: {tmp_path / 'list.info.json'}")
    tracker.feed("err", "WARNING: a line on the other stream")
    assert tracker.pop_list_file() == ""  # yt-dlp may not have written it yet
    tracker.feed("out", "[youtube:tab] Playlist Mix: Downloading 3 items of 3")
    assert tracker.pop_list_file() == str(tmp_path / "list.info.json") and tracker.pop_list_file() == ""


def test_a_download_that_stops_moving_is_stalled() -> None:
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"aaaaaaaaaaa","title":"Song"}')
    tracker.feed("err", '@@gfgr:pp {"p":{"status":"started","postprocessor":"ThumbnailsConvertor"},"i":{"id":"a"}}')
    snap = tracker.snapshot()
    assert snap.stage == "Preparing the cover" and snap.phase == PHASE_DOWNLOAD  # before the download: still downloading
    tracker.feed("out", dl(0, 1000, "137", "avc1", "none"))
    time.sleep(0.3)
    tracker.feed("out", dl(0, 1000, "137", "avc1", "none"))  # the same line again is no progress
    tracker.feed("out", "[download] Got error: <urlopen error timed out>. Retrying fragment 1 (2/10)...")
    assert tracker.snapshot().stage == "Connection trouble, trying again"
    assert tracker.stalled(0.2) == "aaaaaaaaaaa"
    tracker.feed("out", dl(500, 1000, "137", "avc1", "none"))
    assert tracker.stalled(0.2) == ""


def test_merging_ffmpeg_downloads_and_waits_never_stall() -> None:
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"aaaaaaaaaaa","title":"Clip"}')
    tracker.feed("out", dl(1000, 1000, "137", "avc1", "none", status="finished"))
    tracker.feed("err", '@@gfgr:pp {"p":{"status":"started","postprocessor":"Merger"},"i":{"id":"a"}}')
    time.sleep(0.3)
    assert tracker.snapshot().phase == PHASE_POST and tracker.stalled(0.2) == ""
    other = ProgressTracker()
    other.feed("out", '@@gfgr:item {"id":"bbbbbbbbbbb","title":"Stream"}')
    time.sleep(0.3)
    other.feed("err", "size=    2048kB time=00:01:05.00 bitrate= 258.1kbits/s speed=1.2x")
    assert other.stalled(0.2) == ""
    other.mark_stage("Trying again in 20 seconds", PHASE_WAIT)
    time.sleep(0.3)
    assert other.stalled(0.2) == "" and other.snapshot().total == 0


def test_an_error_split_by_a_carriage_return_keeps_its_text() -> None:
    tracker = ProgressTracker()
    tracker.feed("err", "ERROR: ")
    tracker.feed("err", "[download] Got error: The read operation timed out. Giving up after 10 retries")
    assert [event.text for event in tracker.errors] == [
        "[download] Got error: The read operation timed out. Giving up after 10 retries"]


def test_archive_skips_name_their_video() -> None:
    tracker = ProgressTracker()
    tracker.feed("out", "[download] Downloading item 2 of 3")
    tracker.feed("out", "[download] aaaaaaaaaaa: has already been recorded in the archive")
    tracker.feed("out", "[download] bbbbbbbbbbb: Mix: Best of has already been recorded in the archive")
    # One that names no ID (an older yt-dlp) is counted; the queue marks it once the list ends.
    tracker.feed("out", "[download] Some Song has already been recorded in the archive")
    assert tracker.take_updates() == [("state", ("aaaaaaaaaaa", "archived", "")),
                                      ("state", ("bbbbbbbbbbb", "archived", ""))]
    assert tracker.snapshot().archived == 3


def test_a_list_without_titles_gets_them_from_links_then_from_each_video() -> None:
    from gfgmd.core.progress import title_from_url
    assert title_from_url("https://soundcloud.com/band/world-on-fire-1") == "World on fire 1"
    assert title_from_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == ""
    assert title_from_url("https://api.soundcloud.com/tracks/75206121") == "" and title_from_url("") == ""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"75206121","title":"World On Fire"}')
    assert ("titled", ("75206121", "World On Fire")) in tracker.take_updates()


def test_only_new_bytes_count_as_received() -> None:
    """A resumed stream that never moves received nothing, whatever its partial file holds."""
    tracker = ProgressTracker()
    tracker.feed("out", '@@gfgr:item {"id":"v","title":"Clip"}')
    line = '@@gfgr:dl {"p":{"status":"downloading","downloaded_bytes":%d,"total_bytes":9000},"i":{"format_id":"137"}}'
    tracker.feed("out", line % 5000)
    tracker.feed("out", line % 5000)
    assert not tracker.received
    tracker.feed("out", line % 5001)
    assert tracker.received
