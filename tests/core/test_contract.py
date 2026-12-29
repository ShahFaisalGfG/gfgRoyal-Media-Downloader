"""Every command this app builds is accepted by the yt-dlp installed on this machine.

Each command runs without its link, so yt-dlp parses every option and then stops with "You must
provide at least one URL" before touching the network. Any other error means a flag or value this
yt-dlp doesn't accept. Skipped when the programs aren't installed (CI on a bare runner).
"""

import json
import subprocess
from pathlib import Path

import pytest

from gfgmd.core.command import Auth, RunPaths, analyze_command, check_command, download_command, list_command, media_args
from gfgmd.core.describe import describe_command
from gfgmd.core.options import DownloadOptions
from gfgmd.core.platform import hidden_window_flags
from gfgmd.core.sources import source_from_url
from gfgmd.core.tools import ToolsMissing, resolve_tools

try:
    TOOLS = resolve_tools("path")
except ToolsMissing:
    TOOLS = None

pytestmark = pytest.mark.skipif(TOOLS is None, reason="yt-dlp, ffmpeg, ffprobe, or deno is not installed")

VIDEO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
OPTION_SETS = {
    "default": DownloadOptions(),
    "audio": DownloadOptions(kind="audio", audio_format="mp3", embed_thumbnail=True, embed_metadata=True),
    "everything": DownloadOptions(
        container="mkv", codec_profile="best", subtitles="embed", auto_subtitles=True, embed_thumbnail=True,
        embed_metadata=True, embed_chapters=True, sponsorblock="remove", filename_style="date-title",
        limit_rate=500_000, proxy="socks5://127.0.0.1:9050", force_ipv4=True, items="1:5,8",
        live_from_start=True, wait_for_video=True),
    "webm": DownloadOptions(container="webm", subtitles="sidecar", filename_style="index-title", sponsorblock="mark"),
    "audio-lyrics": DownloadOptions(kind="audio", audio_format="opus", audio_quality=160, auto_subtitles=True,
                                    embed_thumbnail=True, embed_metadata=True, subtitle_langs="en.*,ur"),
    "audio-wav": DownloadOptions(kind="audio", audio_format="wav", embed_thumbnail=True, cover="original"),
    "audio-original": DownloadOptions(kind="audio", audio_format="best", lyrics=False),
    "multi-audio": DownloadOptions(container="mp4", audio_tracks="languages", audio_langs=("es", "pt-BR"),
                                   subtitles="both", subtitle_format="vtt", embed_thumbnail=True),
    "part": DownloadOptions(section_start="1:05", section_end="2:10.5", exact_cut=True, sponsorblock="remove",
                            embed_chapters=True),
    "part-to-end": DownloadOptions(kind="audio", section_start="30"),
    # A list with one video put first (see core.command.items_first).
    "first": DownloadOptions(items="4,1:5,8"),
    # One run of a list downloading several videos at once (core/lanes.py) takes every third video.
    "lane": DownloadOptions(items="2::3"),
    "lane-of-a-choice": DownloadOptions(items="1:10:3,15"),
    "chapters": DownloadOptions(kind="audio", split_chapters=True, embed_thumbnail=True, embed_metadata=True,
                                embed_chapters=True),
}


def assert_accepted(command: list[str]) -> None:
    argv = command[:command.index("--")] if "--" in command else command
    result = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                            creationflags=hidden_window_flags())
    errors = [line for line in result.stderr.splitlines() if line.startswith("ERROR:") or ": error: " in line]
    assert len(errors) == 1 and errors[0].endswith("error: You must provide at least one URL."), result.stderr


@pytest.mark.parametrize("encoder", ["h264_nvenc", "h264_amf", "h264_qsv"])
def test_an_exact_cut_on_the_graphics_card_parses(encoder: str, tmp_path: Path) -> None:
    paths = RunPaths(tmp_path, tmp_path / ".archives" / "a.txt", tmp_path / "job", tmp_path / "cache")
    assert_accepted(download_command(VIDEO, source_from_url(VIDEO), OPTION_SETS["part"].validate(), TOOLS, paths,
                                     video_encoder=encoder))


@pytest.mark.parametrize("name", sorted(OPTION_SETS))
def test_download_commands_parse(name: str, tmp_path: Path) -> None:
    assert TOOLS is not None
    paths = RunPaths(tmp_path, tmp_path / ".archives" / "a.txt", tmp_path / "job", tmp_path / "cache")
    command = download_command(VIDEO, source_from_url(VIDEO), OPTION_SETS[name].validate(), TOOLS, paths,
                               skip_ids=["aaaaaaaaaaa"])
    assert_accepted(command)


def test_facebook_command_parses(tmp_path: Path) -> None:
    assert TOOLS is not None
    url = "https://www.facebook.com/reel/1195289147628387"
    paths = RunPaths(tmp_path, tmp_path / ".archives" / "a.txt", tmp_path / "job", tmp_path / "cache")
    assert_accepted(download_command(url, source_from_url(url), DownloadOptions(kind="audio").validate(), TOOLS, paths))


def test_analyze_and_check_commands_parse(tmp_path: Path) -> None:
    assert TOOLS is not None
    assert_accepted(analyze_command(VIDEO, TOOLS, tmp_path, options=OPTION_SETS["everything"]))
    assert_accepted(list_command(VIDEO, TOOLS, tmp_path, options=OPTION_SETS["everything"]))
    command, _ = check_command([VIDEO], TOOLS, tmp_path / "a.txt", tmp_path, tmp_path)
    assert_accepted(command)
    assert_accepted(describe_command([VIDEO], TOOLS, tmp_path, Auth(cookies_file=str(tmp_path / "c.txt")),
                                     OPTION_SETS["everything"]))


def test_the_quicker_starts_parse(tmp_path: Path) -> None:
    assert TOOLS is not None
    paths = RunPaths(tmp_path, tmp_path / ".archives" / "a.txt", tmp_path / "job", tmp_path / "cache")
    source = source_from_url(VIDEO)
    assert_accepted(download_command(VIDEO, source, DownloadOptions(), TOOLS, paths, quick=True, pieces=True))
    command = download_command(VIDEO, source, DownloadOptions(), TOOLS, paths, details=True)
    empty = json.dumps({"id": "fixture", "title": "Fixture", "extractor": "generic", "extractor_key": "Generic", "formats": []})
    result = subprocess.run(command, input=empty, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                            creationflags=hidden_window_flags())
    assert ": error: " not in result.stderr and "No video formats" in result.stderr  # taken, then found empty


@pytest.mark.parametrize(("hd_audio", "audio_available", "separate_height", "expected"), [
    ("mp4a.40.2", True, 480, "hd"),
    ("mp4a.40.2", False, 480, "hd"),
    ("none", True, 480, "hd+audio"),
    ("none", False, 480, "sd"),
    ("mp4a.40.2", True, 1080, "separate-video+audio"),
])
def test_format_selection_across_combined_and_separate_streams(
    hd_audio: str, audio_available: bool, separate_height: int, expected: str,
) -> None:
    assert TOOLS is not None
    formats = [
        {"format_id": "sd", "width": 854, "height": 480, "acodec": "mp4a.40.2", "vcodec": "avc1.64001f"},
        {"format_id": "separate-video", "width": 854 if separate_height == 480 else 1920, "height": separate_height,
         "acodec": "none", "vcodec": "avc1.64001f"},
        {"format_id": "hd", "width": 1920, "height": 1080, "acodec": hd_audio, "vcodec": "avc1.640028",
         "protocol": "m3u8_native"},
        {"format_id": "above-cap", "width": 2560, "height": 1440, "acodec": "mp4a.40.2", "vcodec": "avc1.640032"},
    ]
    if audio_available:
        formats.append({"format_id": "audio", "acodec": "mp4a.40.2", "vcodec": "none"})
    for fmt in formats:
        fmt.update(ext="mp4", url=f"https://video.example/{fmt['format_id']}.mp4")
    info = json.dumps({"id": "fixture", "title": "Fixture", "formats": formats})
    args = media_args(source_from_url(VIDEO), DownloadOptions())
    result = subprocess.run(
        [TOOLS.ytdlp, "--ignore-config", "--no-plugin-dirs", "--simulate", "--load-info-json", "-",
         *args, "--print", "%(format_id)s"],
        input=info, capture_output=True, text=True, encoding="utf-8", timeout=120,
        creationflags=hidden_window_flags(),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == expected
