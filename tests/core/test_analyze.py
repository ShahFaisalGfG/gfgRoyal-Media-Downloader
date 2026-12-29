"""Reading a link's details: playlists, single videos, item selection, and failures."""

from pathlib import Path
from unittest.mock import patch

import pytest

from gfgmd.core import analyze as analyze_module
from gfgmd.core.analyze import AnalyzeError, analyze, analyze_list, audio_tracks, chosen_size, estimate_size, items_spec, parse_info
from gfgmd.core.options import DownloadOptions
from gfgmd.core.progress import listed_entries
from gfgmd.core.runner import run_to_completion
from gfgmd.core.tools import ToolSet

TOOLS = ToolSet("FAKE", "ffmpeg", "ffprobe", "deno")


def test_parse_playlist() -> None:
    info = {"_type": "playlist", "title": "List", "extractor_key": "YoutubeTab", "uploader": "Me",
            "entries": [{"id": "a", "title": "A", "duration": 60, "thumbnails": [{"url": "s", "width": 120},
                                                                                  {"url": "m", "width": 336}]},
                        {"id": "b", "title": "B", "playlist_index": 5, "availability": "private"},
                        {"title": "no id"}]}
    result = parse_info(info)
    assert (result.kind, result.title, result.uploader, result.selectable) == ("playlist", "List", "Me", True)
    assert [(e.id, e.index, e.thumbnail) for e in result.entries] == [("a", 1, "m"), ("b", 5, "")]
    assert result.entries[1].availability == "private"


def test_a_podcasts_episodes_are_listed_though_the_feed_names_no_ids() -> None:
    """yt-dlp leaves out their IDs; the one each file will get is in its link, or the link stands in for it."""
    first = "https://pod.example/1.mp3#__youtubedl_smuggle=%7B%22force_videoid%22%3A+%22ep-1%22%7D"
    info = {"_type": "playlist", "title": "A podcast", "extractor_key": "Generic", "entries": [
        {"_type": "url_transparent", "url": first, "title": "Pilot"},
        {"_type": "url_transparent", "url": "https://pod.example/2.mp3", "title": "Second"},
        {"_type": "url_transparent", "url": "https://pod.example/3.mp3#t=5&__youtubedl_smuggle=nonsense", "title": "Third"}]}
    ids = ["ep-1", "https://pod.example/2.mp3", "https://pod.example/3.mp3#t=5&__youtubedl_smuggle=nonsense"]
    result = parse_info(info)
    assert result.selectable and [(e.id, e.index, e.title) for e in result.entries] == [
        (ids[0], 1, "Pilot"), (ids[1], 2, "Second"), (ids[2], 3, "Third")]
    assert [(e["id"], e["index"]) for e in listed_entries(info)] == [(ids[0], 1), (ids[1], 2), (ids[2], 3)]


def test_channel_tabs_are_not_selectable() -> None:
    info = {"_type": "playlist", "title": "Ch", "entries": [{"_type": "url", "id": "UC1", "ie_key": "YoutubeTab"}]}
    assert parse_info(info).selectable is False


def test_parse_video_heights_subtitles_and_size() -> None:
    info = {"id": "v", "title": "V", "duration": 30, "live_status": "not_live",
            "formats": [{"format_id": "137", "vcodec": "avc1", "acodec": "none", "width": 1920, "height": 1080,
                         "filesize": 3000},
                        {"format_id": "136", "vcodec": "avc1", "acodec": "none", "width": 1280, "height": 720,
                         "filesize_approx": 2000},
                        {"format_id": "short", "vcodec": "vp9", "acodec": "none", "width": 1080, "height": 1920},
                        {"format_id": "140", "vcodec": "none", "acodec": "mp4a", "filesize": 500}],
            "subtitles": {"en": [], "live_chat": []}, "automatic_captions": {"ur": [], "de": []}}
    result = parse_info(info, DownloadOptions(max_height=720))
    assert result.kind == "video" and result.heights == [1080, 720]
    assert result.subtitle_langs == ["en"] and result.auto_subtitle_langs == ["de", "ur"]
    assert result.size_estimate == 2000 + 500
    assert estimate_size(info["formats"], DownloadOptions(kind="audio")) == 500


def test_a_pages_only_video_has_the_pages_title() -> None:
    video = {"id": "harbour-1", "title": "Harbour walk (1)", "formats": []}
    assert parse_info({**video, "extractor": "html5"}).title == "Harbour walk"
    assert parse_info({**video, "extractor": "generic"}).title == "Harbour walk (1)"


@pytest.mark.parametrize(("indices", "spec"), [([1, 2, 3, 5], "1:3,5"), ([7], "7"), ([], ""), ([3, 1, 2, 2, 9, 10], "1:3,9:10")])
def test_items_spec(indices: list[int], spec: str) -> None:
    assert items_spec(indices) == spec


def fake(prefix: list[str]):
    def run(command, on_line, stop=None, max_line_bytes=1024 * 1024):
        return run_to_completion(prefix + command[1:], on_line, stop, max_line_bytes=max_line_bytes)
    return run


def test_analyze_reads_the_json_line(fake_ytdlp: list[str], tmp_path: Path) -> None:
    logs: list[str] = []
    with patch.object(analyze_module, "run_to_completion", fake(fake_ytdlp + ["--paths", str(tmp_path)])):
        result = analyze("https://fake.test/dump", TOOLS, tmp_path, on_line=logs.append)
    assert result.title == "Fake List" and [entry.id for entry in result.entries] == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert any("Downloading webpage" in line for line in logs)


def test_analyze_failure_is_classified(fake_ytdlp: list[str], tmp_path: Path) -> None:
    with patch.object(analyze_module, "run_to_completion", fake(fake_ytdlp + ["--paths", str(tmp_path)])):
        with pytest.raises(AnalyzeError) as error:
            analyze("https://fake.test/private", TOOLS, tmp_path)
    assert error.value.failure.category.key == "private"


def test_audio_tracks_list_dubs_with_the_original_first() -> None:
    """Audio-only formats with languages are the tracks; a combined format's language isn't one."""
    formats = [
        {"format_id": "18", "acodec": "mp4a", "vcodec": "avc1", "language": "en", "format_note": "360p"},
        {"format_id": "251-1", "acodec": "opus", "vcodec": "none", "language": "es", "format_note": "Spanish, medium"},
        {"format_id": "251-0", "acodec": "opus", "vcodec": "none", "language": "en-US",
         "format_note": "English (US) original (default), medium", "language_preference": 10},
        {"format_id": "140-1", "acodec": "mp4a", "vcodec": "none", "language": "es", "format_note": "Spanish, low"},
    ]
    tracks = audio_tracks(formats)
    assert [(t.code, t.label, t.original) for t in tracks] == [("en-US", "English (US)", True),
                                                             ("es", "Spanish", False)]
    assert audio_tracks(formats[:1]) == [] and audio_tracks(formats[2:3]) == []


def test_a_list_read_hands_over_each_video_as_it_arrives(fake_ytdlp: list[str], tmp_path: Path) -> None:
    arrived: list[str] = []
    with patch.object(analyze_module, "run_to_completion", fake(fake_ytdlp + ["--paths", str(tmp_path)])):
        result = analyze_list("https://www.youtube.com/playlist?list=PLfake", TOOLS, tmp_path,
                              on_entry=lambda data: arrived.append(data["id"]))
    assert arrived == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert (result.kind, result.title, result.uploader, result.selectable) == ("playlist", "Fake List", "Fake Channel", True)
    assert [(entry.id, entry.index, entry.duration) for entry in result.entries] == [("aaaaaaaaaaa", 1, 61.0),
                                                                                    ("bbbbbbbbbbb", 2, 62.0)]


def test_a_list_read_that_fails_is_classified(fake_ytdlp: list[str], tmp_path: Path) -> None:
    with patch.object(analyze_module, "run_to_completion", fake(fake_ytdlp + ["--paths", str(tmp_path)])):
        with pytest.raises(AnalyzeError) as error:
            analyze_list("https://fake.test/private", TOOLS, tmp_path)
    assert error.value.failure.category.key == "private"


def test_files_without_a_named_codec_are_offered_with_their_sizes() -> None:
    info = {"id": "a", "title": "A", "formats": [
        {"format_id": "480p", "height": 480, "ext": "mp4", "filesize": 90}, {"format_id": "1080p", "height": 1080, "ext": "mp4", "filesize": 270},
        {"format_id": "sb0", "height": 90, "vcodec": "none", "acodec": "none"}]}
    read = parse_info(info)
    assert read.heights == [1080, 480]
    assert [chosen_size(info["formats"], height) for height in read.heights] == [270, 90]


def test_the_size_beside_a_quality_is_the_one_downloaded() -> None:
    """Plain files come before pieces and the preferred codec before larger files, with the sound that
    goes with them; a file that holds both counts alone."""
    def video(height: int, codec: str, size: int, protocol: str = "https") -> dict:
        return {"vcodec": codec, "acodec": "none", "height": height, "width": height * 2, "filesize": size, "protocol": protocol}

    sound = [{"vcodec": "none", "acodec": "opus", "filesize": 900}, {"vcodec": "none", "acodec": "mp4a.40.2", "filesize": 500},
             {"format_id": "140-drc", "vcodec": "none", "acodec": "mp4a.40.2", "filesize": 800}]
    formats = [video(1080, "avc1.64", 9000, "m3u8_native"), video(1080, "avc1.64", 4000), video(1080, "vp9", 6000),
               video(1080, "av01.0", 3000), video(720, "vp9", 2000), *sound]
    assert chosen_size(formats, 1080) == 4500 and chosen_size(formats, 1080, "best") == 3500
    assert chosen_size(formats, 720) == 2500 and chosen_size(formats, 480) == 0
    both = [{"vcodec": "avc1", "acodec": "mp4a", "height": 720, "filesize": 7000}]
    assert chosen_size([*both, *sound], 720) == 7000 and chosen_size([{**both[0], "filesize": None}], 720) == 0
    assert chosen_size([*both, *sound, video(480, "avc1.64", 1000)], 720) == 7000
    assert chosen_size([video(720, "avc1.64", 3000)], 720) == 3000
