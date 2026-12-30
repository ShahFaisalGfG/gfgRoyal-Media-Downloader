"""gfgmd: download videos, playlists, channels, and live streams from the command line.

Exit status: 0 when every available item was saved (items that can never download, such as private
videos, are listed but don't fail the run unless --strict), 1 when failures remain after
--max-attempts, 2 when the link, the tools, or the folders can't be used, 130 when stopped with
Ctrl+C. Stopping keeps partial files, and the same command resumes later.

With --json, stdout carries one JSON object per line for scripts and AI agents (start, item, progress,
file, skipped, error, warning, retry, and a closing done with the exit status); `gfgmd tools` installs
the download tools, and `gfgmd skill` the skill that teaches coding agents to use gfgmd.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Sequence

from gfgmd.config.defaults import AppInfo, DownloadDefaults, FormatDefaults
from gfgmd.core import web
from gfgmd.core import tool_install
from gfgmd.core.analyze import AnalyzeError
from gfgmd.core.archive import archive_path
from gfgmd.core.command import Auth, RunPaths
from gfgmd.core.errors import CATEGORIES, Category, Failure, classify
from gfgmd.core.gallery import (GalleryExecutor, GallerySpec, has_photos_pass, merge_results, photos_only,
                                pictures_follow)
from gfgmd.core.jobs import JobExecutor, JobResult, JobSpec
from gfgmd.core.lanes import LanesExecutor
from gfgmd.core.lyrics import fetch_json
from gfgmd.core.naming import normalize_downloads
from gfgmd.core.options import DownloadOptions, check_proxy, parse_time
from gfgmd.core.platform import set_responsive
from gfgmd.core.progress import Event, Snapshot
from gfgmd.core.public_pages import WebPages, read_public
from gfgmd.core.search import FIRST_RESULTS, MORE_RESULTS, SearchResult, clean_query
from gfgmd.core.search import search as run_search
from gfgmd.core.spotify import SpotifyExecutor
from gfgmd.core.sources import Source, as_link, canonical_url, single_video, source_from_url, video_link
from gfgmd.core.tools import (EXTRA_TOOLS, TOOL_NAMES, ToolSet, ToolsMissing, find_tools, managed_tools, read_manifest,
                              resolve_tools, tool_version)
from gfgmd.system import restore_environment
from gfgmd.utils import agent_skills
from gfgmd.utils.format import (format_bytes, format_duration, format_received, format_time_left, format_views, format_wait,
                                media_noun)
from gfgmd.utils.paths import cache_dir, default_audio_root, default_download_root, default_photo_root, tools_dir

EXIT_OK, EXIT_FAILED, EXIT_INVALID, EXIT_STOPPED = 0, 1, 2, 130
_RATE = re.compile(r"^(\d+(?:\.\d+)?)([KMG]?)(?:i?B)?(?:/s)?$", re.IGNORECASE)
_TOOL_START_S = 60  # a program unpacked by its first start can take this long on a slow PC
_PROGRESS_EVERY = 2.0
_EXAMPLES = r"""examples:
  gfgmd "https://youtu.be/VIDEO_ID"
  gfgmd "https://youtu.be/VIDEO_ID" -r 720 --output-dir "D:\Videos"
  gfgmd "https://www.youtube.com/playlist?list=PLAYLIST_ID" --audio --items 1:5
  gfgmd "https://www.tiktok.com/@user/video/VIDEO_ID" --json
  gfgmd "https://www.instagram.com/p/POST_ID/"   its videos and pictures
  gfgmd "https://imgur.com/a/ALBUM_ID"            a picture site's album

search (YouTube, or YouTube Music's songs with --music):
  gfgmd search "lofi beats" --limit 5

download tools (yt-dlp, FFmpeg, Deno, gallery-dl, spotDL):
  gfgmd tools                   list them with their versions
  gfgmd tools install           get the missing ones, 250 to 350 MB in all
  gfgmd tools update            get newer versions

agent skill (teaches AI coding agents to use gfgmd):
  gfgmd skill install           into ~/.agents/skills and ~/.claude/skills
  gfgmd skill install --agent cursor
  gfgmd skill show              print it, for agents that can't load skills
"""
_TOOLS_MISSING = "The download tools aren't installed. Run gfgmd tools install, or open the app once, to get them."
_TOOLS_BROKEN = "The download tools are missing or didn't start. Run gfgmd tools install, or open the app once."
_SIGN_IN = "Use --cookies or --cookies-from-browser to sign in."
_ELSEWHERE = "Use --output-dir to save somewhere else."
# The command line's way out where the app's message points at a control of its window (Sign in,
# Choose folder, Update tools, waiting for a stream).
_CLI_HINTS = {
    "auth_required": _SIGN_IN, "cookies_stale": _SIGN_IN, "private_signin": _SIGN_IN,
    "disk_full": _ELSEWHERE, "access_denied": _ELSEWHERE, "folder_missing": _ELSEWHERE,
    "upcoming": "Add --wait-for-video to wait for it.",
    "extractor_broken": "Run gfgmd tools update to get the newest download tools.",
    "gallery_missing": "Run gfgmd tools install to get it.",
}


def _with_hint(category: Category, text: str) -> str:
    """The message with the command line's option for it added."""
    hint = _CLI_HINTS.get(category.key, "")
    return f"{text} {hint}" if hint else text


def positive_int(value: str) -> int:
    """Parse a positive integer for a command line option."""
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number, 1 or more") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("must be a whole number, 1 or more")
    return number


def nonnegative_int(value: str) -> int:
    """Parse a nonnegative integer for a command line option."""
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number, 0 or more") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be a whole number, 0 or more")
    return number


def videos_at_once(value: str) -> int:
    """Parse how many of a list's videos download side by side."""
    range_error = f"must be a whole number from 1 to {DownloadDefaults.MAX_VIDEOS_AT_ONCE}"
    try:
        count = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(range_error) from exc
    if not 1 <= count <= DownloadDefaults.MAX_VIDEOS_AT_ONCE:
        raise argparse.ArgumentTypeError(range_error)
    return count


def fragment_count(value: str) -> int:
    """Parse how many parts of a video download at once."""
    range_error = f"must be a whole number from 1 to {DownloadDefaults.MAX_FRAGMENTS}"
    try:
        count = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(range_error) from exc
    if not 1 <= count <= DownloadDefaults.MAX_FRAGMENTS:
        raise argparse.ArgumentTypeError(range_error)
    return count


def rate_limit(value: str) -> int:
    """Parse a speed such as 500K, 2M, or 1.5MiB/s into bytes per second (binary units)."""
    match = _RATE.fullmatch(value.strip())
    if match is None:
        raise argparse.ArgumentTypeError("must be a speed such as 500K or 2M")
    number, unit = float(match.group(1)), match.group(2).upper()
    scaled = int(number * {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3}[unit])
    if scaled < 1:
        raise argparse.ArgumentTypeError("the speed must be above zero")
    return scaled


def section_range(value: str) -> tuple[str, str]:
    """Parse a part of a video, START-END, as times such as 1:30-4:05; either end may be left out
    ("2:00-" runs to the end, "-1:00" starts at the beginning)."""
    start, dash, end = value.strip().partition("-")
    if not dash or not (start.strip() or end.strip()):
        raise argparse.ArgumentTypeError("must be a part such as 1:30-4:05, or 2:00- to the end")
    try:
        for time in (start, end):
            if time.strip():
                parse_time(time)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    return start.strip(), end.strip()


def proxy_url(value: str) -> str:
    """Parse a proxy URL."""
    try:
        return check_proxy(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    """The command-line options (the original script's options keep their names and defaults)."""
    parser = argparse.ArgumentParser(prog=AppInfo.CLI_NAME, description=AppInfo.APP_DESCRIPTION, epilog=_EXAMPLES,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"{AppInfo.CLI_NAME} {AppInfo.APP_VERSION}")
    parser.add_argument("url", help="link to a video, Short, playlist, channel, or a page on another site")
    parser.add_argument("-r", "--resolution", type=nonnegative_int, default=1080, metavar="HEIGHT",
                        help="highest resolution on the shorter side, 0 for the best (default: 1080)")
    parser.add_argument("--output-dir", type=Path, default=None,
                        help=f"folder to save into (default: Videos\\{DownloadDefaults.FOLDER_NAME}, "
                             f"Music\\{DownloadDefaults.FOLDER_NAME} with --audio, or "
                             f"Pictures\\{DownloadDefaults.FOLDER_NAME} for pictures)")
    parser.add_argument("--max-attempts", type=nonnegative_int, default=0, metavar="N",
                        help="how many times to try; 0 keeps trying until it works or you press Ctrl+C (default: 0)")
    parser.add_argument("--retry-delay", type=positive_int, default=DownloadDefaults.RETRY_DELAY, metavar="SECONDS",
                        help="first wait between attempts; doubles up to five minutes (default: 10)")
    parser.add_argument("-c", "--concurrent-fragments", type=fragment_count, default=DownloadDefaults.AUTO_FRAGMENTS,
                        metavar="N", help="how many parts of a video download at once, 1-16 (default: 8)")
    parser.add_argument("--full-speed", action="store_true",
                        help="use every processor thread, and let videos downloading side by side join and "
                             "convert their files at the same time (by default one thread stays free for "
                             "Windows, and the files are finished one at a time, to keep the PC responsive)")
    parser.add_argument("--cookies", type=Path,
                        help="a cookies.txt sign-in file exported from your browser, for links that need sign-in")
    parser.add_argument("--cookies-from-browser", metavar="BROWSER[:PROFILE]",
                        help="use your sign-in from a browser, such as firefox")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="also show the download tools' warnings and their own error text")
    parser.add_argument("--json", action="store_true",
                        help="print one JSON object per line on stdout, for scripts and AI agents; the last is "
                             "a done event with ok and exit_code")
    media = parser.add_argument_group("format")
    media.add_argument("--audio", choices=FormatDefaults.AUDIO_FORMATS, nargs="?", const="mp3",
                       help="save audio only, as MP3 unless a format is named (best keeps the site's own audio)")
    media.add_argument("--audio-quality", type=int, choices=FormatDefaults.AUDIO_QUALITIES,
                       default=FormatDefaults.DEFAULT_AUDIO_QUALITY, metavar="KBPS",
                       help="audio quality in kbps for MP3, M4A, Opus, and OGG (default: 320)")
    media.add_argument("--cover", choices=FormatDefaults.COVER_SHAPES, default="square",
                       help="shape of the cover put in audio files (default: square)")
    media.add_argument("--no-cover", action="store_true",
                       help="don't put the thumbnail in audio files as their cover")
    media.add_argument("--no-lyrics", action="store_true",
                       help="don't save lyrics that follow along with the song")
    media.add_argument("--no-online-lyrics", action="store_true",
                       help="use only the site's captions for lyrics, never an online lyrics lookup")
    media.add_argument("--audio-langs", metavar="LANGS",
                       help="keep these dubbed languages next to the original, such as es,pt-BR (MP4 or MKV)")
    media.add_argument("--container", choices=FormatDefaults.CONTAINERS, default="mp4",
                       help="video file type (default: mp4)")
    media.add_argument("--codec", choices=FormatDefaults.CODEC_PROFILES, default="balanced",
                       help="compatible plays everywhere, best allows newer formats that older devices may not "
                            "play (default: balanced, highest resolution first)")
    media.add_argument("--subs", metavar="LANGS", help="download subtitles in these languages, such as en.*,ur")
    media.add_argument("--auto-subs", action="store_true", help="include automatic captions")
    media.add_argument("--embed-subs", action="store_true",
                       help="put subtitles inside the video instead of separate files")
    media.add_argument("--keep-subs", action="store_true",
                       help="put subtitles inside the video and keep the separate files too")
    media.add_argument("--sub-format", choices=FormatDefaults.SUBTITLE_FORMATS, default="srt",
                       help="file type of separate subtitle files (default: srt)")
    media.add_argument("--embed", action="store_true",
                       help="put the thumbnail, title and details, and chapters inside the file")
    media.add_argument("--sponsorblock", choices=("mark", "remove"),
                       help="mark or cut the sponsor parts SponsorBlock lists (YouTube)")
    media.add_argument("--split-chapters", action="store_true",
                       help="save one file per chapter of a video that has them, in a folder named after the video")
    media.add_argument("--no-photos", action="store_true",
                       help="save only the videos of a post (Instagram, X, Reddit, ...), not its pictures too")
    media.add_argument("--filename-style", choices=DownloadDefaults.FILENAME_STYLES, default="title-quality",
                       help="file name style (default: title-quality)")
    network = parser.add_argument_group("network")
    network.add_argument("--limit-rate", type=rate_limit, metavar="RATE", help="speed limit, such as 2M")
    network.add_argument("--proxy", type=proxy_url, metavar="URL", help="proxy address, such as http://proxy:8080")
    network.add_argument("--force-ipv4", action="store_true", help="connect over IPv4 only")
    selection = parser.add_argument_group("selection")
    selection.add_argument("--whole-playlist", action="store_true",
                           help="for a link to a video inside a playlist (watch?v=...&list=...), download "
                                "every video of the playlist instead of that video alone")
    selection.add_argument("--items", metavar="SPEC",
                           help="which playlist videos to download, by number, such as 1:5,8 (a link to a "
                                "video inside a playlist then means the playlist)")
    selection.add_argument("--videos-at-once", type=videos_at_once, default=1, metavar="N",
                           help=f"for a playlist or channel, how many of its videos download side by side, "
                                f"1-{DownloadDefaults.MAX_VIDEOS_AT_ONCE} (default: 1, one after another)")
    selection.add_argument("--section", type=section_range, metavar="START-END",
                           help="download only this part of the video, such as 1:30-4:05 (2:00- runs to the end)")
    selection.add_argument("--exact-cut", action="store_true",
                           help="cut --section at the exact times (converts the part again, slower; on the "
                                "graphics card when the PC has one that can)")
    selection.add_argument("--live-from-start", action="store_true", help="record live streams from the start")
    selection.add_argument("--wait-for-video", action="store_true", help="wait for scheduled streams to begin")
    selection.add_argument("--strict", action="store_true",
                           help="report a failure (exit status 1) when any video couldn't be downloaded "
                                "(private, removed, ...)")
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the link, format, output, and retry settings."""
    return build_parser().parse_args(argv)


def options_from_args(args: argparse.Namespace) -> DownloadOptions:
    """The download options the command line asked for."""
    audio = bool(args.audio)
    langs = tuple(code.strip() for code in (args.audio_langs or "").split(",") if code.strip())
    if args.keep_subs:
        subtitles = "both"
    elif args.subs:
        subtitles = "embed" if args.embed_subs else "sidecar"
    else:
        subtitles = "none"
    return DownloadOptions(
        kind="audio" if audio else "video",
        max_height=args.resolution,
        container=args.container,
        codec_profile=args.codec,
        audio_tracks="languages" if langs else "original",
        audio_langs=langs,
        audio_format=args.audio or "mp3",
        audio_quality=args.audio_quality,
        cover=args.cover,
        subtitles=subtitles,
        subtitle_format=args.sub_format,
        subtitle_langs=args.subs or "en.*",
        auto_subtitles=args.auto_subs,
        lyrics=not args.no_lyrics,
        lyrics_online=not args.no_online_lyrics,
        # Audio files get their cover and tags unless asked not to; video embeds them with --embed.
        embed_thumbnail=(not args.no_cover) if audio else args.embed,
        embed_metadata=audio or args.embed,
        embed_chapters=args.embed,
        sponsorblock=args.sponsorblock or "off",
        filename_style=args.filename_style,
        fragments=args.concurrent_fragments,
        limit_rate=args.limit_rate or 0,
        proxy=args.proxy or "",
        force_ipv4=args.force_ipv4,
        items=args.items or "",
        live_from_start=args.live_from_start,
        wait_for_video=args.wait_for_video,
        section_start=args.section[0] if args.section else "",
        section_end=args.section[1] if args.section else "",
        exact_cut=args.exact_cut,
        split_chapters=args.split_chapters,
        save_photos=not args.no_photos,
        videos_at_once=args.videos_at_once,
    ).validate()


def job_folder(output_root: Path, source: Source, profile: str) -> Path:
    """The command-line run's scratch folder: one per link and profile, so a rerun resumes it."""
    key = hashlib.sha256(f"{source.kind}:{source.source_id}:{profile}".encode("utf-8")).hexdigest()[:16]
    return output_root / ".gfgmd" / "jobs" / key


def find_dependencies() -> ToolSet:
    """The app's managed tools, or the programs on PATH."""
    return resolve_tools("managed", tools_dir())


class _Console:
    """Where the command line's words go: plain lines for people (progress on stdout, problems on
    stderr), or with --json one JSON object per line on stdout, for scripts and AI agents.

    JSON escapes everything outside ASCII, so titles and paths arrive exact whatever the console's
    code page; each line is written whole, as two threads report (yt-dlp's reader and the finisher).
    """

    def __init__(self, json_lines: bool = False) -> None:
        self.json = json_lines
        self._lock = threading.Lock()

    def emit(self, event: str, **fields: Any) -> None:
        """One JSON event line."""
        line = json.dumps({"event": event, **fields}) + "\n"
        with self._lock:
            sys.stdout.write(line)
            sys.stdout.flush()

    @staticmethod
    def _to_stderr(message: str, detail: str) -> None:
        print(message, file=sys.stderr, flush=True)
        if detail:
            print(f"  Details: {detail}", file=sys.stderr, flush=True)

    def started(self, url: str, kind: str, output_root: Path) -> None:
        if self.json:
            self.emit("start", url=url, kind=kind, output_dir=str(output_root))
        else:
            print(f"Downloading {url}", flush=True)

    def item(self, item_id: str, title: str, kind: str) -> None:
        if self.json:
            self.emit("item", id=item_id, title=title)
        else:
            print(f"Downloading: {title or 'Untitled ' + media_noun(kind)}", flush=True)

    def progress(self, snap: Snapshot, kind: str) -> None:
        if not self.json:
            print(_progress_line(snap, kind), flush=True)
            return
        self.emit("progress", id=snap.item_id, title=snap.title, index=snap.item_index, count=snap.item_count,
                  stage=snap.stage, fraction=round(snap.item_fraction, 4), overall=round(snap.overall, 4),
                  downloaded=snap.downloaded, total=0 if snap.size_guessed else snap.total,
                  approximate=snap.size_approx, speed=int(snap.speed), eta=snap.eta)

    def problem(self, message: str, item_id: str = "", title: str = "", category: str = "",
                detail: str = "") -> None:
        """A video that couldn't be downloaded, or a step that failed (detail only with --verbose)."""
        if self.json:
            self.emit("error", id=item_id, title=title, category=category, message=message,
                      **({"detail": detail} if detail else {}))
        else:
            self._to_stderr(message, detail)

    def notice(self, message: str, detail: str = "") -> None:
        """Something people should know that doesn't stop the download."""
        if self.json:
            self.emit("warning", message=message, **({"detail": detail} if detail else {}))
        else:
            self._to_stderr(message, detail)

    def saved(self, info: dict[str, Any], path: Path) -> None:
        if self.json:
            self.emit("file", path=str(path), id=str(info.get("id") or ""), title=str(info.get("title") or ""))
        else:
            print(f"Saved: {path}", flush=True)

    def retrying(self, attempt: int, seconds: float) -> None:
        if self.json:
            self.emit("retry", attempt=attempt, wait_seconds=round(seconds))
        else:
            print(f"Attempt {attempt} didn't finish. Trying again {format_wait(seconds)}.", flush=True)

    def skipped(self, item_id: str, title: str, reason: str, kind: str) -> None:
        if self.json:
            self.emit("skipped", id=item_id, title=title, reason=reason)
        else:
            name = f'"{title}"' if title else f"a {media_noun(kind)}"
            print(f"Skipped {name}: {reason}", file=sys.stderr)

    def done(self, code: int, message: str, error: bool = False, **fields: Any) -> int:
        """The run's last word: the closing line for people, or the done event; returns `code`."""
        if self.json:
            self.emit("done", ok=code == EXIT_OK, exit_code=code, message=message.strip(), **fields)
        else:
            print(message, file=sys.stderr if error else sys.stdout, flush=True)
        return code


class _Reporter:
    """Reports each video as it starts, progress at most every two seconds, and problems in plain words.

    The download tools' own error text and their warnings come only with --verbose.
    """

    def __init__(self, executor_ref: list[JobExecutor | LanesExecutor | SpotifyExecutor], spec: JobSpec, verbose: bool,
                 console: _Console | None = None) -> None:
        self._console = console or _Console()
        self._executor_ref = executor_ref
        self._kind = spec.options.kind
        self._url = spec.url
        self._signed_in = spec.auth is not None
        self._single = not spec.source.is_collection
        self._verbose = verbose
        self._last = 0.0
        # Titles by video ID, so a problem with a video names it; and the problems said so far, which
        # the closing line doesn't repeat.
        self.titles: dict[str, str] = {}
        self.said: set[str] = set()
        # Several runs report at once with --videos-at-once: one line at a time.
        self._lock = threading.Lock()

    def in_turn(self, report: Callable[..., None]) -> Callable[..., None]:
        """`report` called one at a time with this reporter's own lines."""
        def call(*args: Any) -> None:
            with self._lock:
                report(*args)
        return call

    def __call__(self, event: Event) -> None:
        with self._lock:
            self._report(event)

    def _report(self, event: Event) -> None:
        if event.kind == "item":
            item_id, title = str(event.data.get("id") or ""), str(event.data.get("title") or "")
            if item_id and title:
                self.titles[item_id] = title
            self._console.item(item_id, title, self._kind)
        elif event.kind == "dl" and self._executor_ref:
            now = time.monotonic()
            if now - self._last >= _PROGRESS_EVERY:
                self._last = now
                self._console.progress(self._executor_ref[0].snapshot(), self._kind)
        elif event.kind == "error":
            item_id = str(event.data.get("id") or "")
            failure = classify(event.text, item_id, self._signed_in, self._single)
            self.said.add(failure.category.message)
            self._console.problem(self.describe(item_id, _with_hint(failure.category, failure.category.message)),
                                  item_id, self.titles.get(item_id, ""), failure.category.key,
                                  event.text if self._verbose else "")
        elif event.kind == "warning" and self._verbose and "Falling back on generic" not in event.text:
            self._console.notice(event.text if self._console.json else f"Warning: {event.text}")

    def describe(self, item_id: str, message: str) -> str:
        """A problem with the download, naming the video when its title is known."""
        title = self.titles.get(item_id, "")
        if not item_id and self._executor_ref:
            title = self._executor_ref[0].snapshot().title  # a step on the video in progress, such as converting
        if title:
            return f'Couldn\'t download "{title}": {message}'
        if self._single:
            return f"Couldn't download the {media_noun(self._kind)}: {message}"
        if item_id and item_id not in self._url:
            return f"Couldn't download one of the {media_noun(self._kind, 2)}: {message}"
        return f"Couldn't download from this link: {message}"


def _progress_line(snap: Snapshot, kind: str) -> str:
    """One progress line: "Video 2 of 8  Downloading  45% of 40.0 MB  2.1 MB/s  about 1 minute left", or
    with --videos-at-once "3 videos at once  Downloading ..." (the leading video's size, every one's speed)."""
    parts = []
    if len(snap.lanes) > 1:
        parts.append(f"{len(snap.lanes)} {media_noun(kind, len(snap.lanes))} at once")
    elif snap.item_count > 1 and snap.item_index > 0:
        parts.append(f"{media_noun(kind).capitalize()} {snap.item_index} of {snap.item_count}")
    parts.append(snap.stage)
    if snap.total and not snap.size_guessed:
        parts.append(f"{snap.item_fraction * 100:.0f}% of {'~' if snap.size_approx else ''}{format_bytes(snap.total)}")
    elif snap.downloaded:
        parts.append(format_received(snap.downloaded, 0))
    if snap.speed:
        parts.append(f"{format_bytes(int(snap.speed))}/s")
    if snap.eta >= 0:
        parts.append(format_time_left(snap.eta))
    return "  ".join(parts)


def _invalid(message: str, detail: str = "", console: _Console | None = None) -> int:
    """Say why the download can't start or go on (with the details under it, for --verbose)."""
    console = console or _Console()
    if console.json:
        return console.done(EXIT_INVALID, message, detail=detail) if detail else console.done(EXIT_INVALID, message)
    console.problem(message, detail=detail)
    return EXIT_INVALID


def run(argv: Sequence[str] | None = None) -> int:
    """Download the link, retrying temporary failures until it succeeds or the attempt limit is reached."""
    args = parse_args(argv)
    console = _Console(args.json)
    set_responsive(not args.full_speed)
    url = as_link(args.url)
    try:
        source = source_from_url(url)
        options = options_from_args(args)
    except ValueError as exc:
        return _invalid(str(exc), console=console)
    # A video opened inside a playlist means that video, unless the playlist is asked for.
    video_alone = bool(source.video_id) and not (args.whole_playlist or args.items)
    if video_alone:
        url, source = video_link(source, url), single_video(source)
    if photos_only(source, url):
        options = options.with_changes(kind="photo")  # a picture site's link saves pictures, whatever was asked
    elif source.site == "spotify" and not args.audio:
        args.audio = "mp3"  # Spotify's links are songs, saved as with --audio
        options = options_from_args(args)
    web.use_proxy(options.proxy)  # the lyrics lookup goes through --proxy too
    if args.cookies is not None and not args.cookies.is_file():
        return _invalid(f"The sign-in file wasn't found: {args.cookies}", console=console)
    try:
        tools = find_dependencies()
    except ToolsMissing as exc:
        return _invalid(_TOOLS_MISSING, f"Missing: {', '.join(exc.missing)}" if args.verbose else "", console)
    try:
        default_root = {"audio": default_audio_root, "photo": default_photo_root}.get(
            options.kind, default_download_root)()
        output_root = (args.output_dir or default_root).resolve()
        (output_root / ".archives").mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        folder = args.output_dir or "the download folder"
        return _invalid(f"Can't save to {folder}. Choose another folder with --output-dir.",
                        str(exc) if args.verbose else "", console)

    auth = None
    if args.cookies is not None:
        auth = Auth(cookies_file=str(args.cookies.resolve()))
    elif args.cookies_from_browser:
        auth = Auth(browser=args.cookies_from_browser)
    if options.kind == "photo":
        console.started(url, options.kind, output_root)
        pictures = _save_pictures(url, source, output_root, auth, options, tools, console, images_only=False)
        return _report(pictures, output_root, args.strict, options.kind, verbose=args.verbose, console=console)
    archive = archive_path(output_root, source, options.profile)
    paths = RunPaths(output_root, archive, job_folder(output_root, source, options.profile), cache_dir())
    spec = JobSpec(canonical_url(source, url), source, options, paths, auth, args.max_attempts,
                   args.retry_delay)
    holder: list[JobExecutor | LanesExecutor | SpotifyExecutor] = []
    reporter = _Reporter(holder, spec, args.verbose, console)
    executor: JobExecutor | LanesExecutor | SpotifyExecutor
    if source.site == "spotify":
        # Each song is found on YouTube and tagged with Spotify's details.
        executor = SpotifyExecutor(spec, lambda: tools, cache_dir() / "spotdl", on_file=console.saved,
                                   on_event=reporter, lyrics_fetch=fetch_json)
    elif options.videos_at_once > 1 and source.is_collection:
        executor = LanesExecutor(spec, lambda: tools, options.videos_at_once, on_file=reporter.in_turn(console.saved),
                                 on_event=reporter, lyrics_fetch=fetch_json)
    else:
        executor = JobExecutor(spec, lambda: tools, on_file=console.saved, on_event=reporter, lyrics_fetch=fetch_json,
                               details=None if auth else lambda: read_public(source, spec.url, WebPages()))
    holder.append(executor)
    console.started(url, options.kind, output_root)
    if video_alone:
        console.notice("This link is a video in a playlist, so only that video downloads. "
                       "Add --whole-playlist for every video.")
    result = executor.run(sleep=_sleep_reporting(executor, console))
    if has_photos_pass(source, options) and pictures_follow(result):
        # The post's pictures, after its videos: in --output-dir when given, else the Pictures folder.
        picture_root = output_root if args.output_dir else default_photo_root()
        result = merge_results(result, _save_pictures(spec.url, source, picture_root, auth, options, tools, console,
                                                      images_only=True))
    if options.kind == "video" and options.filename_style == "title-quality":
        try:
            normalize_downloads(output_root, archive, tools.ffprobe)
        except (OSError, UnicodeError, RuntimeError) as exc:
            console.notice("Some video names couldn't be tidied up; the files are saved.",
                           str(exc) if args.verbose else "")
    return _report(result, output_root, args.strict, options.kind, reporter, args.verbose, console)


def _save_pictures(url: str, source: Source, root: Path, auth: Auth | None, options: DownloadOptions,
                   tools: ToolSet, console: _Console, images_only: bool) -> JobResult:
    """Save a picture link's pictures, or (images_only) a post's after its videos, with gallery-dl."""
    if images_only and not tools.gallery_dl:
        # The videos are saved; the pictures need a tool the app downloads.
        console.notice(f"{CATEGORIES['gallery_missing'].message} {_CLI_HINTS['gallery_missing']}")
        return JobResult("done", kind="photo")
    spec = GallerySpec(url, source, root, job_folder(root, source, "photos"), auth, options, images_only)
    return GalleryExecutor(spec, lambda: tools, on_file=console.saved).run()


def _sleep_reporting(executor: JobExecutor | LanesExecutor | SpotifyExecutor,
                     console: _Console) -> Callable[[float], bool]:
    """The wait between attempts, saying when the next one starts."""
    def wait(seconds: float) -> bool:
        console.retrying(executor.retries, seconds)
        time.sleep(seconds)
        return False
    return wait


def _report(result: JobResult, output_root: Path, strict: bool, kind: str = "video",
            reporter: _Reporter | None = None, verbose: bool = False, console: _Console | None = None) -> int:
    """Say how the download ended; returns the exit status for it."""
    console = console or _Console()
    titles = reporter.titles if reporter else {}
    said = reporter.said if reporter else set()
    for failure in result.skipped:
        console.skipped(failure.item_id, titles.get(failure.item_id, ""), failure.category.final, kind)
    for error in result.rename_errors:
        name, _, detail = error.partition(": ")
        console.notice(f'"{name}" kept its original file name.', detail if verbose else "")
    counts = {"state": result.state, "saved": len(result.files), "skipped": len(result.skipped),
              "attempts": result.attempts, "output_dir": str(output_root)}
    if result.state == "done":
        code = EXIT_FAILED if strict and result.skipped else EXIT_OK
        return console.done(code, f"Finished: {result.message}. The files are in {output_root}", **counts)
    if result.state == "stopped":
        return console.done(EXIT_STOPPED, "Stopped. Run the same command to resume later.", error=True, **counts)
    failure = result.failure or Failure(CATEGORIES["unknown"], "")
    if failure.category.key == "tools":
        return _invalid(_TOOLS_BROKEN, failure.text if verbose else "", console)
    message = _with_hint(failure.category, failure.category.final)
    tries = f" after {result.attempts} attempts" if result.attempts > 1 else ""
    # The reason was the line above, unless the lines are read one event at a time.
    text = f"The download didn't finish{tries}."
    if console.json or failure.category.final not in said:
        text = f"The download didn't finish{tries}: {message}"
    return console.done(EXIT_FAILED, text, error=True, category=failure.category.key, **counts)


def console_safe() -> None:
    """Let titles in any script print: characters the console's code page lacks become "?" instead of
    an error (a title with "＊" stopped a finished download from reporting, piped on Windows)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")


def skill_command(argv: Sequence[str]) -> int:
    """`gfgmd skill ...`: install the skill that teaches AI coding agents to use gfgmd, or show it."""
    parser = argparse.ArgumentParser(prog=f"{AppInfo.CLI_NAME} skill",
                                     description="The Agent Skill that teaches AI coding agents to use gfgmd.")
    agent_skills.add_skill_commands(parser, AppInfo.CLI_NAME)
    return agent_skills.run_skill_command(parser.parse_args(argv), AppInfo.CLI_NAME)


def search_parser() -> argparse.ArgumentParser:
    """The `gfgmd search` command's options."""
    parser = argparse.ArgumentParser(prog=f"{AppInfo.CLI_NAME} search",
                                     description="Search YouTube for videos, or YouTube Music for songs, and list "
                                                 "each result's link to download.")
    parser.add_argument("words", nargs="+", help="what to search for")
    parser.add_argument("--music", action="store_true", help="search YouTube Music's songs instead of YouTube's videos")
    parser.add_argument("--limit", type=positive_int, default=FIRST_RESULTS, metavar="N",
                        help=f"how many results, up to {MORE_RESULTS} (default: {FIRST_RESULTS})")
    parser.add_argument("--json", action="store_true", help="one JSON object per line, for scripts and AI agents")
    return parser


def search_command(argv: Sequence[str]) -> int:
    """`gfgmd search WORDS`: search YouTube (or YouTube Music's songs) and list the links found."""
    args = search_parser().parse_args(argv)
    console = _Console(args.json)
    words = clean_query(" ".join(args.words))
    if not words:
        return _invalid("Type the words to search for.", console=console)
    try:
        tools = find_dependencies()
    except ToolsMissing:
        return _invalid(_TOOLS_MISSING, console=console)
    found: list[SearchResult] = []

    def show(result: SearchResult) -> None:
        found.append(result)
        if console.json:
            console.emit("result", position=len(found), id=result.id, title=result.title, url=result.url,
                         channel=result.channel, duration=result.duration, views=result.views,
                         thumbnail=result.thumbnail)
            return
        detail = "  ·  ".join(part for part in (result.channel, format_duration(result.duration) if result.duration
                                                else "", format_views(result.views)) if part)
        print(f"{len(found)}. {result.title}" + (f"\n   {detail}" if detail else "") + f"\n   {result.url}", flush=True)

    try:
        run_search(words, args.music, min(args.limit, MORE_RESULTS), tools, cache_dir(), on_result=show)
    except AnalyzeError:
        return console.done(EXIT_FAILED, "The search couldn't be run. Check your internet connection and try again.",
                            error=True, found=0)
    message = f"{len(found)} {'songs' if args.music else 'videos'} found." if found else "Nothing found. Try other words."
    return console.done(EXIT_OK, message, found=len(found))


def tools_parser() -> argparse.ArgumentParser:
    """The `gfgmd tools` command's options."""
    parser = argparse.ArgumentParser(prog=f"{AppInfo.CLI_NAME} tools",
                                     description="The programs that download and convert: yt-dlp, FFmpeg, Deno, "
                                                 "gallery-dl, and spotDL. They come from their projects' own releases, are "
                                                 "checked against the published checksums, and are shared with the app.")
    parser.add_argument("action", nargs="?", choices=("list", "install", "update"), default="list",
                        help="list the tools (default), install the missing ones, or update those installed here")
    parser.add_argument("--proxy", type=proxy_url, metavar="URL", help="download them through a proxy")
    parser.add_argument("-v", "--verbose", action="store_true", help="also show the details of a problem")
    parser.add_argument("--json", action="store_true", help="one JSON object per line, for scripts and AI agents")
    return parser


def _list_tools(console: _Console) -> int:
    """Each tool with its version and whose copy it is; status 2 when one that every download needs is missing."""
    root = tools_dir()
    managed, chosen, manifest = managed_tools(root), find_tools("managed", root), read_manifest(root)
    for name in (name for name in TOOL_NAMES if tool_install.runs_here(name)):
        path = chosen.get(name, "")
        origin = "" if not path else "app" if path == managed.get(name) else "path"
        version = str(manifest[name].get("version") or "") if origin == "app" else tool_version(name, path) if path else ""
        if console.json:
            console.emit("tool", name=name, version=version, path=path, origin=origin or "missing")
        else:
            print(f"{name:<11} {f'{version}  {path}' if path else 'not installed'}", flush=True)
    try:
        find_dependencies()
    except ToolsMissing:
        return _invalid(_TOOLS_MISSING, console=console)
    return console.done(EXIT_OK, "The download tools are ready.")


def _missing_tools(every: list[tool_install.Package], root: Path) -> list[tool_install.Package]:
    """The tools that aren't here, or whose copy here doesn't start."""
    here, found = managed_tools(root), find_tools("managed", root)
    return [package for package in every
            if any(name not in found or (name in here and not tool_version(name, here[name], _TOOL_START_S))
                   for name in package.programs)]


def _outdated_tools(every: list[tool_install.Package], root: Path, console: _Console,
                    verbose: bool) -> list[tool_install.Package]:
    """The tools installed here that have a newer version; an extra whose site doesn't answer is passed over."""
    here = managed_tools(root)
    outdated = []
    for package in every:
        if next(iter(package.programs)) not in here:
            continue
        try:
            if tool_install.update_available(package, root):
                outdated.append(package)
        except tool_install.ToolInstallError as error:
            if package.tool not in EXTRA_TOOLS:
                raise
            console.notice(f"Couldn't look for a newer {package.label}. The one installed stays.",
                           str(error) if verbose else "")
    return outdated


def tools_command(argv: Sequence[str]) -> int:
    """`gfgmd tools`: list, install, or update the download tools."""
    args = tools_parser().parse_args(argv)
    console = _Console(args.json)
    if args.action == "list":
        return _list_tools(console)
    web.use_proxy(args.proxy or "")
    root = tools_dir()
    ytdlp = read_manifest(root).get("yt-dlp")
    channel = str(ytdlp.get("channel") or "stable") if isinstance(ytdlp, dict) else "stable"  # as chosen in the app
    told = [0.0, ""]

    def show(stage: str, done: int, total: int) -> None:
        now = time.monotonic()
        if stage == told[1] and now - float(told[0]) < _PROGRESS_EVERY:
            return
        told[:] = [now, stage]
        if console.json:
            console.emit("tool_progress", stage=stage, downloaded=done, total=total)
        else:
            print(stage + (f"  {format_received(done, total)}" if done and total > 1 else ""), flush=True)

    try:
        every = tool_install.packages(channel)
        if args.action == "install":
            chosen = _missing_tools(every, root)
        elif managed_tools(root):
            chosen = _outdated_tools(every, root, console, args.verbose)
        else:
            return _invalid("No download tools were installed here, so there is nothing to update. "
                            "Run gfgmd tools install to get them.", console=console)
        if not chosen:
            ready = "The download tools are installed." if args.action == "install" else "The download tools are up to date."
            return console.done(EXIT_OK, ready, installed=[])
        installed, failed = tool_install.install_all(chosen, root, show, threading.Event(), channel)
    except (tool_install.ToolInstallError, OSError) as error:
        return console.done(EXIT_FAILED, _with_detail(tool_install.failure_text(error), error, args.verbose), error=True)
    for package, error in failed:
        console.notice(f"{package.label} wasn't installed. Downloads work without it, except for the links that need it.",
                       str(error) if args.verbose else "")
    labels = ", ".join(package.label for package in chosen if package.tool in installed)
    if not installed:
        return console.done(EXIT_FAILED, "Nothing was installed. Try again later.", error=True, installed=[])
    return console.done(EXIT_FAILED if failed else EXIT_OK, f"Installed: {labels}.", installed=installed)


def _with_detail(message: str, error: Exception, verbose: bool) -> str:
    """The message, and with --verbose what went wrong in the tools' own words."""
    return f"{message}\n  Details: {error}" if verbose else message


def main(argv: Sequence[str] | None = None) -> int:
    """Run the downloader and turn Ctrl+C into a stop that can be resumed."""
    restore_environment()
    console_safe()
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["skill"]:  # no link is ever the word "skill"
        return skill_command(args[1:])
    if args[:1] == ["search"]:  # nor the word "search"
        return search_command(args[1:])
    try:
        return tools_command(args[1:]) if args[:1] == ["tools"] else run(args)
    except KeyboardInterrupt:
        console = _Console("--json" in args)
        return console.done(EXIT_STOPPED, "\nStopped. Run the same command to resume later.", error=True,
                            state="stopped")


if __name__ == "__main__":
    raise SystemExit(main())
