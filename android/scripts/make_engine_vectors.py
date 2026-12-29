"""Write the test vectors the Android engine is checked against, from the desktop engine itself.

The Kotlin port of gfgmd/core (android/app/src/main/java/.../core) must build the same yt-dlp
commands, read yt-dlp's output the same way, and classify links and errors alike. This script runs
the desktop's Python code on the desktop tests' own fixtures (their parametrized links and messages,
and the output lines test_progress.py feeds) and writes the results to
android/app/src/test/resources/vectors/; the Kotlin unit tests replay them. Run it from the repository
root with the desktop's virtual environment whenever gfgmd/core changes:

    .venv\\Scripts\\python.exe android\\scripts\\make_engine_vectors.py
"""

from __future__ import annotations

import inspect
import json
import sys
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from types import ModuleType
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from gfgmd.core import (analyze, command, errors, naming, options, page_media, progress, sources,  # noqa: E402
                        speed_dial, stream_lists)
from gfgmd.core.tools import ToolSet  # noqa: E402

OUT = ROOT / "android" / "app" / "src" / "test" / "resources" / "vectors"
TOOLS = ToolSet("yt-dlp", "/tools/ffmpeg", "/tools/ffprobe", "/tools/deno")
# POSIX paths, as on the phone: RunPaths only joins and prints them, which PurePosixPath does alike.
PATHS = command.RunPaths(*(cast(Path, PurePosixPath(path)) for path in (
    "/data/root", "/data/root/.archives/key-1080p.txt", "/data/jobs/j", "/data/cache")))
MARKER = "@@gfgr-0123456789abcdef:"


def params(module, test_name: str) -> list:
    """The argument tuples of a desktop test's @pytest.mark.parametrize."""
    marks = [mark for mark in getattr(getattr(module, test_name), "pytestmark", []) if mark.name == "parametrize"]
    return list(marks[0].args[1]) if marks else []


def command_vectors() -> list[dict]:
    youtube_list = "https://www.youtube.com/playlist?list=PLtest123"
    video = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    cases = [
        ("default playlist", youtube_list, {}, {}),
        ("video", video, {}, {}),
        ("short", "https://www.youtube.com/shorts/jNQXAC9IVRw", {"max_height": 720, "fragments": 4}, {}),
        ("channel tab", "https://www.youtube.com/@Some/shorts", {"max_height": 720}, {}),
        ("channel", "https://www.youtube.com/@Some", {}, {}),
        ("profile", "https://www.tiktok.com/@someone", {}, {}),
        ("generic", "https://vimeo.com/1", {}, {}),
        ("ordinary page", "https://example.test/harbour", {}, {}),
        ("folder named outright", video, {"max_height": 720}, {"folder": "Mix: 100%/Videos"}),
        ("audio", video, {"kind": "audio", "embed_thumbnail": True, "embed_metadata": True}, {}),
        ("audio flac", youtube_list, {"kind": "audio", "audio_format": "flac", "embed_thumbnail": True, "cover": "original"}, {}),
        ("audio wav", youtube_list, {"kind": "audio", "audio_format": "wav", "embed_thumbnail": True}, {}),
        ("audio best", youtube_list, {"kind": "audio", "audio_format": "best", "auto_subtitles": True}, {}),
        ("audio lyrics off", video, {"kind": "audio", "lyrics": False}, {}),
        ("audio sponsor cut", video, {"kind": "audio", "sponsorblock": "remove"}, {}),
        ("dubbed", video, {"container": "mkv", "audio_tracks": "languages", "audio_langs": ["es", "pt-BR"]}, {}),
        ("subs sidecar", video, {"subtitles": "sidecar", "subtitle_format": "vtt"}, {}),
        ("subs embed", video, {"subtitles": "embed"}, {}),
        ("subs both", video, {"subtitles": "both", "auto_subtitles": True}, {}),
        ("every option", video, {
            "container": "mkv", "codec_profile": "best", "subtitles": "embed", "subtitle_langs": "en.*,ur",
            "auto_subtitles": True, "embed_thumbnail": True, "embed_metadata": True, "embed_chapters": True,
            "sponsorblock": "remove", "sponsorblock_categories": ["sponsor", "intro"], "filename_style": "index-title",
            "limit_rate": 500000, "proxy": "socks5://127.0.0.1:9050", "force_ipv4": True, "items": "1:5,8",
            "live_from_start": True, "wait_for_video": True}, {"cookies": "/data/cookies.txt", "skip": ["bbbbbbbbbbb", "bad id!"]}),
        ("webm vimeo", "https://vimeo.com/1", {"container": "webm", "embed_thumbnail": True, "sponsorblock": "mark",
                                               "subtitles": "sidecar"}, {}),
        ("best quality", video, {"max_height": 0, "codec_profile": "compatible"}, {}),
        ("facebook", "https://www.facebook.com/reel/1195289147628387", {}, {}),
        ("section", video, {"section_start": "1:23", "section_end": "4:05.5", "exact_cut": True}, {}),
        ("section to end", video, {"section_start": "90", "embed_chapters": True}, {}),
        ("chapters", video, {"split_chapters": True, "embed_chapters": True}, {}),
        ("date title", youtube_list, {"filename_style": "date-title", "ignore_archive": True}, {}),
        ("many links", "https://www.youtube.com/@c/videos", {}, {"urls": [f"https://www.youtube.com/watch?v=v{i:010d}" for i in range(60)]}),
        ("few links", "https://www.youtube.com/@c/videos", {}, {"urls": [f"https://www.youtube.com/watch?v=v{i:010d}" for i in range(3)]}),
        ("streams in pieces", video, {}, {"pieces": True}),
        ("streams in pieces, best codec", video, {"codec_profile": "best"}, {"pieces": True}),
    ]
    vectors = []
    for name, url, changes, extra in cases:
        chosen = options.DownloadOptions.from_dict(changes)
        auth = command.Auth(cookies_file=extra["cookies"]) if "cookies" in extra else None
        built = command.download_command(url, sources.source_from_url(url), chosen, TOOLS, PATHS, auth,
                                         skip_ids=extra.get("skip", ()), urls=extra.get("urls", ()),
                                         folder=extra.get("folder", ""), marker=MARKER, pieces=extra.get("pieces", False))
        vectors.append({"name": name, "url": url, "options": chosen.to_dict(), "cookies": extra.get("cookies", ""),
                        "skip": list(extra.get("skip", [])), "urls": list(extra.get("urls", [])),
                        "folder": extra.get("folder", ""), "pieces": extra.get("pieces", False),
                        "command": built[_base_size():]})
    return vectors


def _base_size() -> int:
    return len(command.base_args(TOOLS, PATHS.cache_dir))


def read_vectors() -> dict:
    url = "https://www.youtube.com/@Some/videos"
    return {
        "analyze": command.analyze_command(url, TOOLS, PATHS.cache_dir, command.Auth("/data/cookies.txt"),
                                           options.DownloadOptions(proxy="http://p:8080"), single=True)[_base_size():],
        "list": command.list_command(url, TOOLS, PATHS.cache_dir, None, options.DownloadOptions(force_ipv4=True),
                                     MARKER)[_base_size():],
        "url": url,
    }


def source_vectors() -> list[dict]:
    from tests.core import test_sources
    links = [case[0] for case in params(test_sources, "test_classifies_links")]
    links += params(test_sources, "test_rejects_unusable_links")
    links += [case[0] for case in params(test_sources, "test_rejections_say_what_to_do")]
    links += [case[0] for case in params(test_sources, "test_classifies_short_form_and_posts")]
    links += [case[0] for case in params(test_sources, "test_a_video_opened_in_a_playlist_names_both")]
    links += [
        "https://youtu.be/jNQXAC9IVRw?si=abc&t=5", "https://www.youtube.com/watch?v=jNQXAC9IVRw&list=&pp=x",
        "https://open.spotify.com/intl-de/track/4cOdK2wGLETKBW3PvgPWqT?si=x", "https://spotify.link/abc",
        "https://open.spotify.com/artist/4cOdK2wGLETKBW3PvgPWqT", "https://www.youtube.com/feed/playlists",
        "https://m.facebook.com/watch/?v=123&mibextid=x&utm_source=y", "https://vm.tiktok.com/ZMabc/",
        "https://example.com/a%20b?q=x y&z=%C3%A9&fbclid=1#frag", "HTTPS://WWW.YouTube.com/watch?v=jNQXAC9IVRw",
        "https://www.youtube.com/c/Name/streams", "https://www.youtube.com/user/Name/about",
        "https://www.dailymotion.com/video/x8abc", "https://sub.bandcamp.com/track/song",
    ]
    vectors = []
    for link in dict.fromkeys(links):
        try:
            source = sources.source_from_url(link)
        except ValueError as error:
            vectors.append({"url": link, "error": str(error)})
            continue
        vectors.append({"url": link, "kind": source.kind, "source_id": source.source_id, "site": source.site,
                        "tab": source.tab, "video_id": source.video_id, "archive_key": source.archive_key,
                        "is_collection": source.is_collection, "canonical": sources.canonical_url(source, link),
                        "likely_media": sources.likely_media(link)})
    return vectors


def error_vectors() -> list[dict]:
    from tests.core import test_errors
    cases = [{"text": message, "signed_in": True, "single": False} for message, _ in params(test_errors, "test_classify")]
    cases += [{"text": message, "signed_in": signed_in, "single": single}
              for message, signed_in, single, _ in params(test_errors, "test_private_content_asks_for_a_sign_in_when_signed_out")]
    cases += [{"text": "ERROR: [TikTok] 1: Unable to download webpage: curl: (35) BoringSSL SSL_connect: Connection "
                       "closed abruptly; please report this issue", "signed_in": True, "single": False},
              {"text": "ERROR: [generic] feed: Error reading response: 67584 bytes read, 2 more expected; please report "
                       "this issue", "signed_in": True, "single": False},
              {"text": "ERROR: [youtube] x: n challenge solving failed", "signed_in": True, "single": False}]
    for case in cases:
        failure = errors.classify(case["text"], "id1", signed_in=case["signed_in"], single=case["single"])
        case.update(key=failure.category.key, policy=failure.category.policy.name, action=failure.category.action)
    return cases


def _snapshot(tracker: progress.ProgressTracker) -> dict:
    snap = tracker.snapshot().as_dict()
    for unstable in ("updated",):
        snap.pop(unstable)
    return snap


def progress_vectors() -> list[dict]:
    """The output lines test_progress.py feeds, and the snapshot after each one."""
    def dl(done, total, fmt, vcodec, acodec, status="downloading"):
        return "@@gfgr:dl " + json.dumps({
            "p": {"status": status, "downloaded_bytes": done, "total_bytes": total, "speed": 1024.0, "eta": 3,
                  "fragment_index": 2, "fragment_count": 10},
            "i": {"id": "aaaaaaaaaaa", "format_id": fmt, "vcodec": vcodec, "acodec": acodec}})

    def piece(megabytes, index, fmt, status="downloading"):
        done = int(megabytes * 1_000_000)
        size = {"total_bytes": done} if status == "finished" else {"total_bytes_estimate": done * 3}
        return "@@gfgr:dl " + json.dumps({"p": {"status": status, "downloaded_bytes": done, "fragment_index": index,
                                                "fragment_count": 100, **size}, "i": {"id": "v", "format_id": fmt}})

    scenarios = {
        "two parts": [
            ("out", '@@gfgr:item {"id":"aaaaaaaaaaa","title":"Clip","live_status":"not_live"}'),
            ("out", '@@gfgr:parts [{"format_id":"137","filesize":3000},{"format_id":"140","filesize":1000}]'),
            ("out", dl(1500, 3000, "137", "avc1", "none")),
            ("out", dl(3000, 3000, "137", "avc1", "none", "finished")),
            ("out", dl(500, 1000, "140", "none", "mp4a")),
            ("err", '@@gfgr:pp {"p":{"status":"started","postprocessor":"Merger"},"i":{"id":"x"}}'),
            ("out", '@@gfgr:file {"id":"aaaaaaaaaaa","filepath":"/data/root/x.mp4"}'),
        ],
        "estimate": [
            ("out", '@@gfgr:item {"id":"v","title":"Talk"}'),
            ("out", '@@gfgr:parts [{"format_id":"616","vcodec":"vp09","acodec":"none","filesize":null},'
                    '{"format_id":"140","vcodec":"none","acodec":"mp4a","filesize":1000}]'),
            *[("out", "@@gfgr:dl " + json.dumps({
                "p": {"status": "downloading", "downloaded_bytes": done, "total_bytes_estimate": 9000,
                      "fragment_index": index, "fragment_count": 9},
                "i": {"id": "v", "format_id": "616", "vcodec": "vp09", "acodec": "none"}}))
              for done, index in ((2000, 2), (4000, 4), (8000, 8))],
        ],
        "size from the bitrate": [
            ("out", '@@gfgr:item {"id":"v","title":"Film"}'),
            ("out", '@@gfgr:parts [{"format_id":"401","filesize_approx":1000000},{"format_id":"251","filesize":200000}]'),
            *[("out", "@@gfgr:dl " + json.dumps({
                "p": {"status": "downloading", "downloaded_bytes": done, "total_bytes_estimate": estimate,
                      "fragment_index": index, "fragment_count": 40},
                "i": {"id": "v", "format_id": "401"}}))
              for done, estimate, index in ((100000, 1050000, 2), (200000, 2900000, 3))],
            ("out", dl(500000, 1100000, "401", "avc1", "none")),
        ],
        "one stream, sized on the video": [
            ("out", '@@gfgr:item {"id":"v","title":"Film","duration":600,"format_id":"hls","tbr":2400}'),
            ("out", "@@gfgr:parts NA"),
            *[("out", piece(done, index, "hls")) for done, index in ((2, 0), (47, 25), (130, 72), (158, 87))],
            ("out", piece(179, 100, "hls", "finished")),
            ("out", '@@gfgr:file {"id":"v","filepath":"/data/root/x.mp4"}'),
        ],
        "highest bitrate": [
            ("out", '@@gfgr:item {"id":"v","title":"Film","duration":600,"format_id":"hls","tbr":4800}'),
            *[("out", piece((index + 4) * 1.8, index, "hls")) for index in (5, 15, 25, 40, 60, 90)],
        ],
        "two streams from their bitrates": [
            ("out", '@@gfgr:item {"id":"v","title":"Film","duration":600,"format_id":"v+a","tbr":2600}'),
            ("out", '@@gfgr:parts [{"format_id":"v","tbr":2400},{"format_id":"a","filesize_approx":0,"tbr":160}]'),
            ("out", piece(90, 46, "v")),
            ("out", piece(165, 100, "v", "finished")),
            ("out", piece(6, 50, "a")),
            ("out", piece(12.5, 100, "a", "finished")),
        ],
        "part of a video": [
            ("out", '@@gfgr:item {"id":"v","title":"Film","duration":60,"format_id":"18","filesize":900000000,"section_end":60}'),
            ("out", piece(5, 20, "18")),
        ],
        "fragments only": [
            ("out", '@@gfgr:dl {"p":{"status":"downloading","downloaded_bytes":10,"fragment_index":3,'
                    '"fragment_count":12},"i":{"id":"v","format_id":"hls"}}'),
        ],
        "playlist": [
            ("out", "[download] Downloading item 1 of 4"),
            ("out", "[download] First has already been recorded in the archive"),
            ("out", "[download] Downloading item 2 of 4"),
            ("out", '@@gfgr:item {"id":"b","title":"Second","playlist_title":"Mix","n_entries":4}'),
            ("out", dl(50, 100, "18", "avc1", "mp4a")),
            ("out", "[download] vsWerF0nuqM: has already been recorded in the archive"),
            ("out", "[youtube:tab] Downloading page 3"),
        ],
        "live and waiting": [
            ("out", "[wait] Remaining time until next attempt: 01:02:03"),
            ("out", '@@gfgr:item {"id":"l","title":"Live","live_status":"is_live"}'),
            ("out", '@@gfgr:dl {"p":{"status":"downloading","downloaded_bytes":4096,"speed":null},"i":{"id":"l","is_live":true}}'),
        ],
        "audio": [
            ("out", '@@gfgr:item {"id":"s","title":"Song","duration":200}'),
            ("out", dl(900, 1000, "251", "none", "opus")),
            ("out", dl(1000, 1000, "251", "none", "opus", "finished")),
            ("err", '@@gfgr:pp {"p":{"status":"started","postprocessor":"ExtractAudio"},"i":{"id":"s"}}'),
            ("out", '@@gfgr:file {"id":"s","filepath":"/data/root/s.mp3"}'),
        ],
        "errors": [
            ("out", '@@gfgr:item {"id":"bbbbbbbbbbb","title":"Second"}'),
            ("out", dl(500, 1000, "137", "avc1", "none")),
            ("out", "[download] Got error: <urlopen error timed out>. Retrying fragment 1 (2/10)..."),
            ("err", "ERROR: fragment 30 not found, unable to continue"),
            ("err", "ERROR: "),
            ("err", "[download] Got error: The read operation timed out. Giving up after 10 retries"),
            ("err", "WARNING: [youtube] abcdefghijk: some warning"),
            ("err", "ERROR: [youtube] abcdefghijk: Private video"),
        ],
        "cover before download": [
            ("out", '@@gfgr:item {"id":"aaaaaaaaaaa","title":"Song"}'),
            ("err", '@@gfgr:pp {"p":{"status":"started","postprocessor":"ThumbnailsConvertor"},"i":{"id":"a"}}'),
            ("out", dl(0, 1000, "137", "avc1", "none")),
        ],
        "na and damage": [
            ("out", "@@gfgr:parts NA"),
            ("out", '@@gfgr:dl {"p":NA,"i":{"id":"x"}}'),
            ("out", "@@gfgr:file {broken"),
            ("out", '@@gfgr:file {"filepath":"//host/share/a.mp3"}'),
        ],
        "list file": [
            ("out", "[info] Writing playlist metadata as JSON to: /data/jobs/j/lists/list.info.json"),
            ("err", "WARNING: a line on the other stream"),
            ("out", "[youtube:tab] Playlist Mix: Downloading 3 items of 3"),
        ],
        "titles": [
            ("out", '@@gfgr:item {"id":"75206121","title":"World On Fire"}'),
            ("out", "[download] Downloading item 2 of 3"),
            ("out", "[download] aaaaaaaaaaa: has already been recorded in the archive"),
            ("out", "[download] bbbbbbbbbbb: Mix: Best of has already been recorded in the archive"),
        ],
    }
    vectors = []
    for name, lines in scenarios.items():
        tracker = progress.ProgressTracker(convert_label="MP3" if name == "audio" else "")
        steps = []
        for stream, line in lines:
            event = tracker.feed(stream, line)
            steps.append({"stream": stream, "line": line, "kind": event.kind, "snapshot": _snapshot(tracker),
                          "list_file": tracker.pop_list_file()})
        vectors.append({"name": name, "steps": steps, "files": tracker.files,
                        "errors": [{"text": event.text, "id": event.data.get("id", "")} for event in tracker.errors],
                        "warnings": [event.text for event in tracker.warnings],
                        "archived_ids": tracker.archived_ids, "partials": sorted(tracker.partials),
                        "received": tracker.received,
                        "updates": [[kind, list(value)] for kind, value in tracker.take_updates()]})
    return vectors


def naming_vectors() -> dict:
    stems = ["Talk [aaaaaaaaaaa] (requested-1080p)", "2024-01-02 - Song [x_y-z] (requested-audio-mp3)",
             "Clip (720p)", "001 - Episode [Urdu Dubbed] [bbbbbbbbbbb] (requested-best-mkv)", "Part (1m23s-end) [id1] (requested-720p-part)"]
    label_cases: list[tuple[str, dict[str, object] | None]] = [
        ("/Music/Song.mp3", None), ("", {"kind": "audio", "audio_format": "vorbis"}), ("", {"kind": "audio", "audio_format": "best"}),
        ("", {"kind": "video", "container": "mkv"}), ("/Videos/Talk (1080p).webm", {"kind": "video", "container": "mp4"})]
    labels = [{"path": path, "options": opts, "label": naming.format_label(path, opts)} for path, opts in label_cases]
    return {"clean_stem": {stem: naming.clean_stem(stem) for stem in stems}, "format_label": labels,
            "titles": {url: progress.title_from_url(url) for url in (
                "https://soundcloud.com/band/world-on-fire-1", "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://api.soundcloud.com/tracks/75206121", "", "https://example.com/caf%C3%A9-del-mar_2")},
            "times": {text: _time(text) for text in ("90", "1:30", "1:02:30", "1:30.5", "1:60", "x", "1:2:3:4", "")},
            "clock": {str(seconds): options.clock_label(seconds) for seconds in (45, 83, 3723, 0, 359999)}}


def _time(text: str):
    try:
        return options.parse_time(text)
    except ValueError as error:
        return str(error)


def analyze_vectors() -> list[dict]:
    from tests.core import test_analyze
    infos = [
        ({"_type": "playlist", "title": "List", "extractor_key": "YoutubeTab", "uploader": "Me",
          "entries": [{"id": "a", "title": "A", "duration": 60, "thumbnails": [{"url": "s", "width": 120},
                                                                               {"url": "m", "width": 336}]},
                      {"id": "b", "title": "B", "playlist_index": 5, "availability": "private"},
                      {"title": "no id"}, {"id": "c", "url": "https://soundcloud.com/band/world-on-fire-1"}]}, {}),
        ({"id": "harbour-1", "title": "Harbour walk (1)", "extractor": "html5", "formats": []}, {}),
        ({"_type": "playlist", "title": "Ch", "entries": [{"_type": "url", "id": "UC1", "ie_key": "YoutubeTab"}]}, {}),
        ({"_type": "playlist", "title": "A podcast", "extractor_key": "Generic", "entries": [
            {"_type": "url_transparent", "title": "Pilot",
             "url": "https://pod.example/1.mp3#__youtubedl_smuggle=%7B%22force_videoid%22%3A+%22ep-1%22%7D"},
            {"_type": "url_transparent", "title": "Second", "url": "https://pod.example/2.mp3"}]}, {}),
        ({"id": "v", "title": "V", "duration": 30, "live_status": "not_live", "uploader": "U", "artist": "A",
          "formats": [{"format_id": "137", "vcodec": "avc1", "acodec": "none", "width": 1920, "height": 1080, "filesize": 3000},
                      {"format_id": "136", "vcodec": "avc1", "acodec": "none", "width": 1280, "height": 720, "filesize_approx": 2000},
                      {"format_id": "short", "vcodec": "vp9", "acodec": "none", "width": 1080, "height": 1920},
                      {"format_id": "140", "vcodec": "none", "acodec": "mp4a", "filesize": 500}],
          "subtitles": {"en": [], "live_chat": []}, "automatic_captions": {"ur": [], "de": []},
          "chapters": [{"title": "Intro", "start_time": 0, "end_time": 10}, {"title": "", "start_time": 10, "end_time": 20}],
          "thumbnails": [{"url": "t1", "height": 90}, {"url": "t2", "height": 180}]}, {"max_height": 720}),
        ({"id": "d", "title": "Dubbed", "formats": [
            {"format_id": "18", "acodec": "mp4a", "vcodec": "avc1", "language": "en", "format_note": "360p"},
            {"format_id": "251-1", "acodec": "opus", "vcodec": "none", "language": "es", "format_note": "Spanish, medium"},
            {"format_id": "251-0", "acodec": "opus", "vcodec": "none", "language": "en",
             "format_note": "English original (default), medium", "language_preference": 10}]}, {"kind": "audio"}),
        ({"id": "c", "title": "Codecs", "formats": [
            {"format_id": "270", "vcodec": "avc1", "acodec": "none", "height": 1080, "protocol": "m3u8_native", "filesize_approx": 9000},
            {"format_id": "137", "vcodec": "avc1", "acodec": "none", "height": 1080, "protocol": "https", "filesize": 4000},
            {"format_id": "399", "vcodec": "av01", "acodec": "none", "height": 1080, "protocol": "https", "filesize": 3000},
            {"format_id": "140-drc", "vcodec": "none", "acodec": "mp4a", "protocol": "https", "filesize": 800},
            {"format_id": "140", "vcodec": "none", "acodec": "mp4a", "protocol": "https", "filesize": 500}]},
         {"codec_profile": "best"}),
        ({"id": "mixed", "title": "Mixed formats", "formats": [
            {"format_id": "hd", "width": 1920, "height": 1080, "vcodec": "avc1", "acodec": "mp4a",
             "protocol": "m3u8_native", "filesize_approx": 7000},
            {"format_id": "sd-video", "width": 854, "height": 480, "vcodec": "avc1", "acodec": "none",
             "protocol": "https", "filesize": 1000},
            {"format_id": "audio", "vcodec": "none", "acodec": "mp4a", "protocol": "https", "filesize": 500}]}, {}),
    ]
    vectors = []
    for info, changes in infos:
        result = analyze.parse_info(info, options.DownloadOptions.from_dict(changes))
        data = {key: value for key, value in result.__dict__.items()}
        data["entries"] = [entry.__dict__ for entry in result.entries]
        data["chapters"] = [chapter.__dict__ for chapter in result.chapters]
        data["audio_tracks"] = [track.__dict__ for track in result.audio_tracks]
        vectors.append({"info": info, "options": changes, "result": data})
    specs = [{"indices": list(indices), "spec": spec} for indices, spec in params(test_analyze, "test_items_spec")]
    return [{"parse": vectors, "items_spec": specs}]


def recorded(module: ModuleType, name: str) -> list[tuple[tuple[Any, ...], dict[str, Any], Any]]:
    """Every call of `name` that a desktop test module's tests without fixtures make: its arguments and result."""
    calls: list[tuple[tuple[Any, ...], dict[str, Any], Any]] = []
    run: Callable[..., Any] = getattr(module, name)

    def noted(*args: Any, **named: Any) -> Any:
        result = run(*args, **named)
        calls.append((args, named, result))
        return result

    setattr(module, name, noted)
    try:
        for test in [value for key, value in vars(module).items() if key.startswith("test_")]:
            if not inspect.signature(test).parameters:
                test()
    finally:
        setattr(module, name, run)
    return calls


def stream_vectors() -> dict:
    from tests.core import test_page_media, test_public_pages
    dash = [{"text": args[0], "address": args[1], "seconds": stream_lists.mpd_seconds(args[0]), "formats": formats}
            for args, _named, formats in recorded(test_public_pages, "mpd_formats")]
    hls = [{"text": args[0], "address": args[1], "seconds": args[2], "unsized": named.get("unsized", False), "formats": formats}
           for args, named, formats in recorded(test_public_pages, "hls_formats")]
    joins = [(address, link) for address in ("https://a.test/x/list.mpd?t=1", "http://a.test", "https://a.test/x/y/")
             for link in ("", "v.mp4", "../v.mp4", "/v//w.mp4", "?t=2", "//b.test/v", "http://c.test/v", "./a/./b/..", "../../../up", "data:x")]
    protected = [{"key": key, "locked": locked} for key, locked in params(test_page_media, "test_a_plain_key_is_no_copy_protection")]
    return {"dash": dash, "hls": hls, "protected": protected,
            "joins": [{"address": address, "link": link, "url": stream_lists.urljoin(address, link)} for address, link in joins]}


def page_vectors() -> dict:
    from tests.core import test_page_media, test_sources, test_speed_dial
    kinds = [{"address": address, "type": kind, "kind": found[0], "extension": found[1]}
             for address, kind, found in params(test_page_media, "test_lists_and_files_are_told_from_pieces_and_pages")]
    pages = []
    for (page, requests, fetch), _named, found in recorded(test_page_media, "read_page"):
        videos = [{"info": video.info, "kind": video.kind, "duration": video.duration, "height": video.height,
                   "size": video.size, "playing": video.playing, "address": video.address, "parts": sorted(video.parts)}
                  for video in found.videos]
        for video in videos if page.private else ():
            video["info"] = {**video["info"], "id": ""}  # made up anew each time
        pages.append({
            "page": {**page.__dict__, "players": [player.__dict__ for player in page.players],
                     "cookies": [cookie.__dict__ for cookie in page.cookies]},
            "requests": [request.__dict__ for request in requests], "texts": fetch.texts, "sizes": fetch.sizes,
            "videos": videos, "protected": found.protected,
            "clear": found.videos.index(found.clear) if found.clear is not None else -1})
    typed = [{"typed": text, "address": address} for text, address in params(test_sources, "test_what_the_address_bar_opens")]
    return {"kinds": kinds, "pages": pages, "typed": typed,
            "startPages": [list(page) for page in speed_dial.START_PAGES],
            "icons": [{"html": html, "page": page, "links": links}
                      for html, page, links in params(test_speed_dial, "test_a_sites_icons_come_best_first")]}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "commands.json": {"base_size": _base_size(), "paths": {"root": str(PATHS.root), "archive": str(PATHS.archive),
                                                               "job_dir": str(PATHS.job_dir), "cache_dir": str(PATHS.cache_dir)},
                          "marker": MARKER, "downloads": command_vectors(), "reads": read_vectors()},
        "sources.json": source_vectors(),
        "errors.json": error_vectors(),
        "progress.json": progress_vectors(),
        "naming.json": naming_vectors(),
        "analyze.json": analyze_vectors()[0],
        "streams.json": stream_vectors(),
        "pages.json": page_vectors(),
    }
    for name, data in files.items():
        # LF line endings on every system, as the repository keeps them.
        (OUT / name).write_bytes((json.dumps(data, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
        print(f"wrote {OUT / name}")


if __name__ == "__main__":
    main()
