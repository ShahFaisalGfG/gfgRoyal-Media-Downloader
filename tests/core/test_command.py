"""The yt-dlp command lines: the original script's download rules plus the hardening and new options."""

import re
from pathlib import Path

import pytest

from gfgmd.core.command import (
    ONLY_VIDEO,
    SORT_PROFILES,
    SQUARE_COVER,
    Auth,
    RunPaths,
    analyze_command,
    check_command,
    download_command,
    escape_template,
    format_selector,
    list_command,
    print_arg,
    quick_read,
)
from gfgmd.core.options import DownloadOptions
from gfgmd.core.sources import source_from_url
from gfgmd.core.tools import ToolSet

TOOLS = ToolSet("yt-dlp.exe", r"C:\ff\bin\ffmpeg.exe", r"C:\ff\bin\ffprobe.exe", r"C:\deno\deno.exe")
URL = "https://www.youtube.com/playlist?list=PLtest123"
VIDEO_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
SHORT_URL = "https://www.youtube.com/shorts/jNQXAC9IVRw"


def paths(root: Path) -> RunPaths:
    return RunPaths(root, root / ".archives" / "key-1080p.txt", root / ".gfgmd" / "jobs" / "j", root / "cache")


def value(command: list[str], flag: str) -> str:
    return command[command.index(flag) + 1]


def values(command: list[str], flag: str) -> list[str]:
    return [command[i + 1] for i, arg in enumerate(command[:-1]) if arg == flag]


def test_download_is_resumable_mp4_like_version_1(tmp_path: Path) -> None:
    """Keep the original script's format rules, resume flags, archive, and folder names."""
    command = download_command(URL, source_from_url(URL), DownloadOptions(), TOOLS, paths(tmp_path))

    # The original rules, each trying full-range audio first: YouTube's later "-drc" copies squeeze it.
    full = "ba[format_id!*=drc]"
    assert value(command, "--format") == (
        f"bv*[width<=1080][aspect_ratio<1]+{full}/bv*[width<=1080][aspect_ratio<1]+ba/b[width<=1080][aspect_ratio<1]/"
        f"bv*[height<=1080]+{full}/bv*[height<=1080]+ba/b[height<=1080]/"
        f"bv*[height<=?1080]+{full}/bv*[height<=?1080]+ba/b[height<=?1080]"
    )
    assert value(command, "--format-sort") == "res,+hasaud,lang,proto:https,vcodec:h264,acodec:aac"
    assert value(command, "--merge-output-format") == "mp4"
    assert value(command, "--remux-video") == "mp4"
    assert value(command, "--http-chunk-size") == "8M"
    assert value(command, "--concurrent-fragments") == "8"
    assert "--throttled-rate" not in command
    assert value(command, "--download-archive") == str(tmp_path / ".archives" / "key-1080p.txt")
    assert values(command, "--paths") == [str(tmp_path), f"temp:{tmp_path / '.incomplete'}"]
    assert value(command, "--output") == "%(playlist|.).100B/%(title).100B [%(id).64B] (requested-1080p).%(ext)s"
    for flag in ("--continue", "--part", "--no-overwrites", "--abort-on-unavailable-fragments",
                 "--no-abort-on-error", "--yes-playlist"):
        assert flag in command
    assert "--no-playlist" not in command
    assert command[-2:] == ["--", URL]


def test_every_command_is_hardened(tmp_path: Path) -> None:
    """Load no config, plugins, or remote code, name tools by path, and end options before links."""
    source = source_from_url(VIDEO_URL)
    commands = [
        download_command(VIDEO_URL, source, DownloadOptions(), TOOLS, paths(tmp_path)),
        analyze_command(VIDEO_URL, TOOLS, tmp_path),
        check_command([VIDEO_URL], TOOLS, tmp_path / "a.txt", tmp_path, tmp_path)[0],
    ]
    for command in commands:
        assert command[0] == "yt-dlp.exe"
        for flag in ("--ignore-config", "--no-plugin-dirs", "--no-remote-components", "--no-js-runtimes",
                     "--windows-filenames"):
            assert flag in command
        assert value(command, "--js-runtimes") == r"deno:C:\deno\deno.exe"
        # The folder ffmpeg is in, as this OS splits the path (the Windows-style test path has no "/").
        assert value(command, "--ffmpeg-location") == TOOLS.ffmpeg_dir
        assert "--no-config-locations" not in command
        assert "-U" not in command and "--update" not in command and "--exec" not in command
        assert command[command.index("--") + 1] == VIDEO_URL


@pytest.mark.parametrize(("url", "folder", "playlist_flag"), [
    # One video or Short: straight into the download folder.
    (VIDEO_URL, ".", "--no-playlist"),
    (SHORT_URL, ".", "--no-playlist"),
    # Lists, channels, and profiles: a folder of their own.
    ("https://www.youtube.com/playlist?list=PLabcdefghijklmnop", "%(playlist|.).100B", "--yes-playlist"),
    ("https://www.youtube.com/@Some/shorts", "%(channel,uploader,playlist_uploader|Channel).100B/Shorts",
     "--yes-playlist"),
    ("https://www.tiktok.com/@someone", "%(uploader,channel,playlist_uploader,playlist_title|Profile).100B",
     "--yes-playlist"),
    # A post or another page: a folder when it holds several videos, else the download folder.
    ("https://vimeo.com/1", "%(playlist_title,playlist|.).100B", "--yes-playlist"),
])
def test_folders_by_link_type(url: str, folder: str, playlist_flag: str, tmp_path: Path) -> None:
    """Single downloads go into the download folder; anything holding several videos gets its own folder."""
    options = DownloadOptions(max_height=720, fragments=4)
    command = download_command(url, source_from_url(url), options, TOOLS, paths(tmp_path))
    assert value(command, "--output") == f"{folder}/%(title).100B [%(id).64B] (requested-720p).%(ext)s"
    assert value(command, "--concurrent-fragments") == "4"
    assert playlist_flag in command


def test_a_folder_named_outright_is_a_path_of_safe_names(tmp_path: Path) -> None:
    """A list's video downloaded by its own link keeps the list's folders; each part is a name Windows takes."""
    options = DownloadOptions(max_height=720)
    for folder, where in (("Fake Channel/Videos", "Fake Channel/Videos"), ("Mix: 100%", "Mix_ 100%%")):
        command = download_command(VIDEO_URL, source_from_url(VIDEO_URL), options, TOOLS, paths(tmp_path),
                                   folder=folder)
        assert value(command, "--output") == f"{where}/%(title).100B [%(id).64B] (requested-720p).%(ext)s"
    # Each video's item line says where it will be saved and its own link, before it downloads.
    item = next(arg for arg in command if ":item %(" in arg)
    assert "filename" in item and "webpage_url" in item


def test_bitrates_that_sound_with_one_channel_can_have(tmp_path: Path) -> None:
    """Opus and Vorbis encoders refuse 320 kbps for a mono video."""
    for audio_format, quality, asked in (("opus", 320, "256K"), ("opus", 160, "160K"), ("vorbis", 320, "1"), ("vorbis", 64, "10"),
                                         ("m4a", 320, "320K")):
        options = DownloadOptions(kind="audio", audio_format=audio_format, audio_quality=quality)
        command = download_command(VIDEO_URL, source_from_url(VIDEO_URL), options, TOOLS, paths(tmp_path))
        assert value(command, "--audio-quality") == asked


def test_audio_download(tmp_path: Path) -> None:
    """MP3 at 320 kbps by default, with a square cover, the artist cleaned up, and lyrics as LRC."""
    options = DownloadOptions(kind="audio", embed_thumbnail=True, embed_metadata=True)
    command = download_command(VIDEO_URL, source_from_url(VIDEO_URL), options, TOOLS, paths(tmp_path))
    assert value(command, "--format") == "ba[acodec^=mp3]/ba[format_id!*=drc]/ba/b"
    assert value(command, "--format-sort") == "lang,abr,asr"
    assert value(command, "--audio-format") == "mp3"
    assert value(command, "--audio-quality") == "320K"
    assert "--extract-audio" in command and "--embed-thumbnail" in command and "--embed-metadata" in command
    # The square cover, then ffmpeg's progress file for the conversion (the app shows how far it got).
    progress = (tmp_path / ".gfgmd" / "jobs" / "j" / "convert.progress").as_posix()
    assert values(command, "--postprocessor-args") == [SQUARE_COVER, f'ExtractAudio+ffmpeg_o:-progress "{progress}"']
    assert values(command, "--replace-in-metadata") == ["title", "uploader"]  # the song title, then the artist
    assert value(command, "--convert-subs") == "lrc" and value(command, "--sub-langs") == "en.*"
    assert "--write-auto-subs" not in command
    assert "--merge-output-format" not in command
    assert "(requested-audio-mp3-320k)" in value(command, "--output")


@pytest.mark.parametrize("audio_format", ["flac", "wav", "best"])
def test_lossless_audio_has_no_bitrate(tmp_path: Path, audio_format: str) -> None:
    """FLAC, WAV, and the original stream ignore the bitrate; WAV gets its cover as a separate file,
    without the list's own cover beside its songs."""
    url = "https://www.youtube.com/playlist?list=PLabcdefghijklmnop"
    options = DownloadOptions(kind="audio", audio_format=audio_format, embed_thumbnail=True, cover="original")
    command = download_command(url, source_from_url(url), options, TOOLS, paths(tmp_path))
    assert "--audio-quality" not in command
    assert [arg.split(":")[0] for arg in values(command, "--postprocessor-args")] == ["ExtractAudio+ffmpeg_o"]
    assert ("--write-thumbnail" in command) == (audio_format == "wav")
    assert ("--embed-thumbnail" in command) == (audio_format != "wav")
    assert ("pl_thumbnail:" in values(command, "--output")) == (audio_format == "wav")
    assert f"(requested-audio-{audio_format})" in value(command, "--output")


def test_lyrics_off_and_cut_segments_skip_captions(tmp_path: Path) -> None:
    """No captions without lyrics, nor when SponsorBlock cuts parts out (their timings would drift)."""
    source = source_from_url(VIDEO_URL)
    off = download_command(VIDEO_URL, source, DownloadOptions(kind="audio", lyrics=False), TOOLS, paths(tmp_path))
    cut = download_command(VIDEO_URL, source, DownloadOptions(kind="audio", sponsorblock="remove"), TOOLS,
                           paths(tmp_path))
    assert "--write-subs" not in off and "--write-subs" not in cut
    assert "--sponsorblock-remove" in cut


def test_video_keeps_dubbed_audio_tracks(tmp_path: Path) -> None:
    """Chosen languages join the original track; a video without them falls back to the original."""
    options = DownloadOptions(container="mkv", audio_tracks="languages", audio_langs=("es", "pt-BR"))
    command = download_command(VIDEO_URL, source_from_url(VIDEO_URL), options, TOOLS, paths(tmp_path))
    selector = value(command, "--format")
    assert selector.startswith("bv*[width<=1080][aspect_ratio<1]+ba[format_id!*=drc]+ba[language^=es][format_id!*=drc]"
                               "+ba[language^=pt-BR][format_id!*=drc]/bv*[width<=1080][aspect_ratio<1]+ba[format_id!*=drc]/")
    assert "--audio-multistreams" in command
    assert "--embed-metadata" in command  # it labels each track with its language
    single = download_command(VIDEO_URL, source_from_url(VIDEO_URL), DownloadOptions(), TOOLS, paths(tmp_path))
    assert "--audio-multistreams" not in single and "language^=" not in value(single, "--format")


def test_multiple_audio_tracks_need_mp4_or_mkv() -> None:
    """WebM can't take several tracks here, and the extra languages must be real codes."""
    with pytest.raises(ValueError, match="MP4 or MKV"):
        DownloadOptions(container="webm", audio_tracks="all", audio_langs=("es",)).validate()
    with pytest.raises(ValueError, match="more audio language"):
        DownloadOptions(audio_tracks="languages").validate()
    with pytest.raises(ValueError, match="look like"):
        DownloadOptions(audio_tracks="languages", audio_langs=("es; rm",)).validate()
    assert DownloadOptions(kind="audio", audio_tracks="languages").validate().multi_audio is False


@pytest.mark.parametrize(("mode", "expected", "absent"), [
    ("sidecar", ["--convert-subs"], ["--embed-subs"]),
    ("embed", ["--embed-subs", "--compat-options"], ["--convert-subs"]),
    ("both", ["--embed-subs", "--convert-subs"], ["--compat-options"]),
])
def test_subtitle_modes(tmp_path: Path, mode: str, expected: list[str], absent: list[str]) -> None:
    """Separate files, embedded tracks, or both; separate files in the chosen format."""
    options = DownloadOptions(subtitles=mode, subtitle_format="vtt")
    command = download_command(VIDEO_URL, source_from_url(VIDEO_URL), options, TOOLS, paths(tmp_path))
    assert all(flag in command for flag in expected) and not any(flag in command for flag in absent)
    if "--convert-subs" in expected:
        assert value(command, "--convert-subs") == "vtt"


def test_every_option_reaches_yt_dlp(tmp_path: Path) -> None:
    """Pass subtitles, embeds, SponsorBlock, network, selection, live, and skip filters through."""
    options = DownloadOptions(
        container="mkv", codec_profile="best", subtitles="embed", subtitle_langs="en.*,ur", auto_subtitles=True,
        embed_thumbnail=True, embed_metadata=True, embed_chapters=True, sponsorblock="remove",
        sponsorblock_categories=("sponsor", "intro"), filename_style="index-title", limit_rate=500_000,
        proxy="socks5://127.0.0.1:9050", force_ipv4=True, items="1:5,8", live_from_start=True, wait_for_video=True,
    ).validate()
    command = download_command(VIDEO_URL, source_from_url(VIDEO_URL), options, TOOLS, paths(tmp_path),
                               Auth(cookies_file=r"C:\run\cookies.txt"), skip_ids=["bbbbbbbbbbb", "bad id!"])
    assert value(command, "--format-sort") == "res,+hasaud,lang,fps,hdr:12"
    assert value(command, "--merge-output-format") == "mkv"
    assert value(command, "--sub-langs") == "en.*,ur"
    assert "--write-subs" in command and "--write-auto-subs" in command and "--embed-subs" in command
    assert value(command, "--compat-options") == "no-keep-subs"
    assert value(command, "--sponsorblock-remove") == "sponsor,intro"
    assert value(command, "--limit-rate") == "500000"
    assert value(command, "--proxy") == "socks5://127.0.0.1:9050"
    assert "--force-ipv4" in command
    assert value(command, "--playlist-items") == "1:5,8"
    assert "--live-from-start" in command and value(command, "--wait-for-video") == "15-120"
    assert value(command, "--cookies") == r"C:\run\cookies.txt"
    assert value(command, "--match-filters") == "id!=bbbbbbbbbbb"
    assert value(command, "--output").startswith("%(channel") is False
    assert "%(playlist_index&{:03d} - |)s%(title)" in value(command, "--output")


def test_sponsorblock_only_for_youtube_and_webm_has_no_thumbnail(tmp_path: Path) -> None:
    """Skip SponsorBlock on other sites and thumbnail embedding where WebM can't hold one."""
    options = DownloadOptions(container="webm", embed_thumbnail=True, sponsorblock="mark", subtitles="sidecar")
    command = download_command("https://vimeo.com/1", source_from_url("https://vimeo.com/1"), options, TOOLS,
                               paths(tmp_path))
    assert "--sponsorblock-mark" not in command
    assert "--embed-thumbnail" not in command
    assert value(command, "--merge-output-format") == "webm/mkv"
    assert value(command, "--format-sort") == "res,+hasaud,lang,vcodec:vp9,acodec:opus"
    assert value(command, "--convert-subs") == "srt"


def test_structured_output_and_journal(tmp_path: Path) -> None:
    """Ask for JSON progress, item, and file lines, and a journal yt-dlp writes itself."""
    weird = tmp_path / "100% done"
    run = RunPaths(weird, weird / "a.txt", weird / "job", weird / "cache")
    command = download_command(VIDEO_URL, source_from_url(VIDEO_URL), DownloadOptions(), TOOLS, run)
    templates = values(command, "--progress-template")
    assert templates[0].startswith("download:@@gfgr:dl {") and templates[1].startswith("postprocess:@@gfgr:pp {")
    prints = values(command, "--print")
    assert [p.split(":", 1)[0] for p in prints] == ["video", "video", "after_move"]
    index = command.index("--print-to-file")
    assert command[index + 2] == str(weird / "job" / "files.jsonl").replace("%", "%%")
    assert "--no-quiet" in command and "--progress" in command and "--no-simulate" in command


def test_print_rejects_unknown_stage() -> None:
    """Refuse a mistyped --print stage, which yt-dlp would print as text."""
    with pytest.raises(ValueError):
        print_arg("aftre_move", "%(id)s")


def test_best_quality_has_no_height_limit() -> None:
    """Take the best streams when the limit is 0."""
    assert format_selector(DownloadOptions(max_height=0)) == "bv*+ba[format_id!*=drc]/bv*+ba/b"


def test_subscription_check_and_batch_file(tmp_path: Path) -> None:
    """Stop at the first archived upload, and move long link lists into a batch file."""
    urls = [f"https://www.youtube.com/@c{i}/videos" for i in range(60)]
    command, batch = check_command(urls, TOOLS, tmp_path / "a.txt", tmp_path, tmp_path, newest=30)
    for flag in ("--flat-playlist", "--lazy-playlist", "--break-on-existing", "--break-per-input"):
        assert flag in command
    assert value(command, "--playlist-items") == "1:30"
    assert value(command, "--batch-file") == str(tmp_path / "urls.txt")
    assert "--" not in command
    assert batch.splitlines() == urls


def test_a_playlist_check_reads_the_whole_list(tmp_path: Path) -> None:
    """A playlist's new videos come last, so its check passes over downloaded ones instead of stopping."""
    command, _ = check_command(["https://www.youtube.com/playlist?list=PLx"], TOOLS, tmp_path / "a.txt", tmp_path,
                               tmp_path, newest=2000, whole=True)
    assert "--break-on-existing" not in command and "--break-per-input" not in command
    assert value(command, "--playlist-items") == "1:2000" and value(command, "--download-archive") == str(tmp_path / "a.txt")


def test_escape_template() -> None:
    """Double every percent sign in a literal."""
    assert escape_template("50% off") == "50%% off"


def test_facebook_titles_lose_their_counts(tmp_path: Path) -> None:
    """A reel's "9.9K views · 340 reactions | " prefix is dropped from its title (and file name)."""
    url = "https://www.facebook.com/reel/1195289147628387"
    command = download_command(url, source_from_url(url), DownloadOptions(), TOOLS, paths(tmp_path))
    index = command.index("--replace-in-metadata")
    pattern = command[index + 2]
    assert command[index + 1] == "title" and command[index + 3] == ""
    assert re.sub(pattern, "", "9.9K views · 340 reactions | Caption here") == "Caption here"
    assert re.sub(pattern, "", "1,204 plays | Clip") == "Clip"
    youtube = download_command(VIDEO_URL, source_from_url(VIDEO_URL), DownloadOptions(), TOOLS, paths(tmp_path))
    assert "--replace-in-metadata" not in youtube


def test_a_pages_only_video_keeps_the_pages_name(tmp_path: Path) -> None:
    """yt-dlp calls it "Harbour walk (1)"; the number stays for a page with several, and on the known sites."""
    url = "https://example.test/harbour"
    command = download_command(url, source_from_url(url), DownloadOptions(), TOOLS, paths(tmp_path))
    template, pattern = command[command.index("--parse-metadata") + 1].split(":", 1)
    assert template == "%(playlist_index|)s%(extractor|)s@@%(id)s@@%(title)s"
    assert re.search(pattern, "html5@@harbour-1@@Harbour walk (1)")["title"] == "Harbour walk"
    for text in ("1html5@@harbour-1@@Harbour walk (1)", "html5@@harbour-2@@Harbour walk (2)", "generic@@harbour-1@@Part (1)"):
        assert re.search(pattern, text) is None
    youtube = download_command(VIDEO_URL, source_from_url(VIDEO_URL), DownloadOptions(), TOOLS, paths(tmp_path))
    assert ONLY_VIDEO not in youtube


@pytest.mark.parametrize(("title", "song"), [
    ("Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)", "Rick Astley - Never Gonna Give You Up"),
    ("Osman Al Safi - Tabalagh Bil Qaleel (Lyrics)", "Osman Al Safi - Tabalagh Bil Qaleel"),
    ("Song [Official Music Video] [HD]", "Song"), ("Track (Official Audio)", "Track"),
    ("Song (Lyric Video)", "Song"), ("Song (Remastered 2011)", "Song"),
    ("Song (Live)", "Song (Live)"), ("Song (Remix)", "Song (Remix)"), ("Audio Engineering 101", "Audio Engineering 101"),
])
def test_songs_leave_out_what_the_title_says_about_the_video(title: str, song: str) -> None:
    import re
    from gfgmd.core.command import MUSIC_TITLE_NOISE
    assert re.sub(MUSIC_TITLE_NOISE, "", title) == song
    command = download_command("https://youtu.be/x", source_from_url("https://youtu.be/dQw4w9WgXcQ"),
                               DownloadOptions(kind="audio"), TOOLS, RunPaths(Path("C:/D"), Path("C:/D/a.txt"),
                                                                              Path("C:/D/j"), Path("C:/D/c")))
    at = command.index("--extract-audio")
    assert command[at:at + 7][3:6] == ["--replace-in-metadata", "title", MUSIC_TITLE_NOISE]


def test_a_list_is_read_up_to_a_limit(tmp_path: Path) -> None:
    command = list_command(URL, TOOLS, tmp_path, limit=50)
    assert command[command.index("--playlist-items") + 1] == "1:50" and command[-2:] == ["--", URL]
    assert "--playlist-items" not in list_command(URL, TOOLS, tmp_path)


def test_a_known_links_details_take_the_links_place(tmp_path: Path) -> None:
    """yt-dlp reads the details from its input, and no link is given."""
    command = download_command(URL, source_from_url(URL), DownloadOptions(), TOOLS, paths(tmp_path), details=True)
    assert command[-2:] == ["--load-info-json", "-"] and "--" not in command and URL not in command


def test_streams_in_pieces_change_only_the_balanced_order(tmp_path: Path) -> None:
    """A try with streams in pieces keeps the other profiles' own order, and never shares partial files."""
    for profile, expected in (("balanced", "res,+hasaud,lang,proto:m3u8,vcodec:h264,acodec:aac"),
                              ("best", SORT_PROFILES["best"])):
        command = download_command(URL, source_from_url(URL), DownloadOptions(codec_profile=profile), TOOLS,
                                   paths(tmp_path), pieces=True)
        assert value(command, "--format-sort") == expected
        assert f"temp:{tmp_path / '.incomplete' / 'pieces'}" in values(command, "--paths")


@pytest.mark.parametrize(("url", "changes", "signed_in", "expected"), [
    ("https://youtu.be/aaaaaaaaaaa", {}, False, True),
    ("https://www.youtube.com/shorts/aaaaaaaaaaa", {}, False, True),
    ("https://youtu.be/aaaaaaaaaaa", {"kind": "audio", "max_height": 0}, False, True),
    ("https://youtu.be/aaaaaaaaaaa", {}, True, False),
    ("https://youtu.be/aaaaaaaaaaa", {"max_height": 0}, False, False),  # "Best" may be above what it offers
    ("https://youtu.be/aaaaaaaaaaa", {"audio_tracks": "languages", "audio_langs": ("es",)}, False, False),
    ("https://www.youtube.com/playlist?list=PL123", {}, False, False),
    ("https://vimeo.com/1", {}, False, False),
])
def test_the_quick_client_is_for_single_signed_out_videos(url: str, changes: dict, signed_in: bool, expected: bool) -> None:
    assert quick_read(source_from_url(url), DownloadOptions(**changes), signed_in) is expected
