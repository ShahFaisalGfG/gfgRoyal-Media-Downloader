"""Build yt-dlp command lines. Pure functions: no I/O, so every flag is covered by unit tests.

Every command:
- loads no yt-dlp configuration, plugin, or remote component, so nothing outside the app can add
  options such as --exec (the original script used --no-config-locations, which still loaded config.txt);
- names ffmpeg and Deno by absolute path, so PATH never decides which program runs;
- passes links after "--", so a link that begins with "-" can never be read as an option.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from gfgmd.config.defaults import FormatDefaults
from gfgmd.core.gpu import cut_args
from gfgmd.core.options import DownloadOptions
from gfgmd.core.platform import hide_folder
from gfgmd.core.sites import site_by_key
from gfgmd.core.sources import CHANNEL_TABS, Source
from gfgmd.core.tools import ToolSet

# The start of the lines the app asks yt-dlp to print. Each run uses its own random one (run_marker),
# so a site's title that yt-dlp prints in its messages can't pass for one of them.
MARKER = "@@gfgr:"
# The folder --split-chapters writes a video's chapters to, beside the whole file, followed by its ID;
# the app moves them to a folder named after the video once it is saved.
CHAPTERS_FOLDER = ".chapters-"
# The archive file of a Download again, in the job's folder (see RunPaths.session_archive).
SESSION_ARCHIVE = "session-archive.txt"
# The folder below a download root that holds unfinished files.
INCOMPLETE = ".incomplete"
# The archive of a download saved into a gfgLock vault, kept in its job's folder (removed with the job).
VAULT_ARCHIVE = "vault-archive.txt"
# More links than this go through a batch file, which keeps the command line short.
MAX_INLINE_URLS = 50
# --match-filters entries beyond this are dropped; the skipped items then fail fast and are skipped again.
MAX_SKIP_FILTERS = 200

# An item line's filename is where the video will be saved, known before it downloads. Its sizes are those of
# a stream with picture and sound in one, which yt-dlp doesn't list among the "parts" (see progress.py).
_ITEM_FIELDS = ("id,extractor_key,title,uploader,channel,duration,live_status,playlist_title,"
                "playlist_index,n_entries,format_id,webpage_url,filename,thumbnail,release_timestamp,"
                "filesize,filesize_approx,tbr,section_start,section_end")
# requested_subtitles: the subtitle languages yt-dlp fetched for the file (saved beside or inside it).
_FILE_FIELDS = ("id,extractor_key,title,filepath,height,width,vcodec,acodec,webpage_url,duration,uploader,"
                "channel,playlist_title,playlist_index,thumbnail,artist,creator,track,album,chapters,"
                "requested_subtitles")
_ENTRY_FIELDS = ("id,url,title,duration,live_status,availability,release_timestamp,timestamp,"
                 "playlist_index,ie_key,channel,uploader")
_DOWNLOAD_PROGRESS = (
    'dl {"p":%(progress.{status,downloaded_bytes,total_bytes,total_bytes_estimate,'
    'speed,eta,fragment_index,fragment_count,tmpfilename,filename,elapsed})j,'
    '"i":%(info.{id,format_id,vcodec,acodec,playlist_index,is_live})j}'
)
_POSTPROCESS_PROGRESS = 'pp {"p":%(progress.{status,postprocessor})j,"i":%(info.{id,filepath})j}'
# Characters a Windows folder name can't hold, and control characters.
_UNSAFE_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_STAGES = {"video", "after_move", "playlist", "before_dl", "pre_process", "after_filter", "post_process"}
# Each order ranks "lang" before any audio field, so the audio track in the video's original language
# wins over dubbed ones. yt-dlp always ranks its own "ie_pref" first, which keeps watermarked TikTok
# formats last.
# At the same resolution, prefer separate video so yt-dlp can select the audio track. Among
# equivalent streams, "balanced" prefers plain files: they start at once and their size is known.
SORT_PROFILES = {
    "balanced": "res,+hasaud,lang,proto:https,vcodec:h264,acodec:aac",
    "compatible": "vcodec:h264,lang,quality,res,+hasaud,fps,hdr:12,acodec:aac",
    "best": "res,+hasaud,lang,fps,hdr:12",
}
# "balanced" after plain files failed: the streams that come in pieces, from other servers.
_PIECES_SORT = "res,+hasaud,lang,proto:m3u8,vcodec:h264,acodec:aac"
# yt-dlp's name for the YouTube client whose links need no JavaScript challenge, which takes seconds.
_QUICK_CLIENT = "youtube:player_client=visionos"
_QUICK_MAX_HEIGHT = 2160
# Audio-only downloads: the original language, then the highest bitrate and sample rate.
AUDIO_SORT = "lang,abr,asr"
# The best audio that isn't YouTube's "stable volume" copy (format IDs ending "-drc"), whose squeezed
# loudness range spoils music; the plain "ba" after it still takes one when nothing else is offered.
FULL_AUDIO = "ba[format_id!*=drc]"
_AUDIO_SELECTORS = {
    "mp3": f"ba[acodec^=mp3]/{FULL_AUDIO}/ba/b",
    "m4a": f"ba[ext=m4a][format_id!*=drc]/ba[ext=m4a]/ba[acodec^=mp4a]/{FULL_AUDIO}/ba/b",
    "opus": f"ba[acodec^=opus][format_id!*=drc]/ba[acodec^=opus]/{FULL_AUDIO}/ba/b",
    "vorbis": f"ba[acodec^=vorbis]/{FULL_AUDIO}/ba/b",
    "flac": f"{FULL_AUDIO}/ba/b",
    "wav": f"{FULL_AUDIO}/ba/b",
    "best": f"{FULL_AUDIO}/ba/b",
}
# A centre crop to a square, for covers. The single quotes keep ffmpeg from reading the commas
# inside the expressions as filter separators.
SQUARE_CROP = "crop='if(gt(ih,iw),iw,ih)':'if(gt(iw,ih),ih,iw)'"
# yt-dlp splits these arguments like a shell, so the single quotes reach ffmpeg.
SQUARE_COVER = f'ThumbnailsConvertor+ffmpeg_o:-c:v mjpeg -qmin 1 -qscale:v 1 -vf "{SQUARE_CROP}"'
# What a music video's title says about the video, not the song: "(Official Video)", "[Lyrics]",
# "(HD)", "(4K Remaster)". Songs leave it out of their title tag and file name; "(Live)" and
# "(Remix)" stay, as they name the song.
MUSIC_TITLE_NOISE = r"(?i)\s*[(\[](?:official\s+(?:music\s+|lyrics?\s+)?(?:video|audio|visuali[sz]er|m/?v)(?:\s+hd)?|(?:lyrics?|music)\s+video|with\s+lyrics|lyrics|audio|visuali[sz]er|m/?v|hd|hq|[48]k|(?:[48]k\s+|hd\s+)?remaster(?:ed)?(?:\s+\d{4})?)[)\]]"
# Channel names that aren't the artist: YouTube Music's "<Artist> - Topic" and "<Artist>VEVO".
ARTIST_SUFFIX = r"( - Topic|VEVO)$"
# Facebook titles reels "9.9K views · 340 reactions | <caption>"; the counts don't belong in a file name.
_FACEBOOK_COUNTS = r"^[\d.,]+[KMB]? (?:views|plays)(?: · [\d.,]+[KMB]? reactions)? \| "
# On a page without its own support, yt-dlp numbers the videos' titles and IDs, even a page's only one:
# "Harbour walk (1)", "page-1". Alone, it keeps the page's name.
ONLY_VIDEO = r"%(playlist_index|)s%(extractor|)s@@%(id)s@@%(title)s:^html5@@.+-1@@(?P<title>.+) \(1\)$"
# When the site names no artist, an "Artist - Song | labels" title gives the tags their artist and
# title (meta_ fields change only the tags, not the file name). "%(artist|)s" is empty then, so the
# text starts with "@@" and the pattern can match only in that case.
ARTIST_TITLE = r"(?P<meta_artist>[^|]+?) - (?P<meta_title>[^|]+?)(?:\s+\|.*)?$"
_TITLE_TAGS = "%(artist|)s@@%(title)s:^@@" + ARTIST_TITLE
_FILENAME_PREFIX = {
    "title-quality": "",
    "title": "",
    "date-title": "%(upload_date>%Y-%m-%d&{} - |)s",
    "index-title": "%(playlist_index&{:03d} - |)s",
}


@dataclass(frozen=True)
class RunPaths:
    """Where one download writes: its root folder, archive, scratch folder, and yt-dlp cache. `private`
    names a folder for its partial files alone, which goes with everything in it."""

    root: Path
    archive: Path
    job_dir: Path
    cache_dir: Path
    private: str = ""

    @property
    def journal(self) -> Path:
        """yt-dlp's own record of each finished file, written as it moves the file into place."""
        return self.job_dir / "files.jsonl"

    @property
    def incomplete(self) -> Path:
        """Where partial files live until yt-dlp moves them into the download folder."""
        return self.root / INCOMPLETE / self.private

    def prepare(self) -> None:
        """Create the folders a download writes to, hiding the archive and unfinished-file folders."""
        self.job_dir.mkdir(parents=True, exist_ok=True)
        self.incomplete.mkdir(parents=True, exist_ok=True)
        for folder in (self.archive.parent, self.root / INCOMPLETE):
            folder.mkdir(parents=True, exist_ok=True)
            hide_folder(folder)

    @property
    def convert_progress(self) -> Path:
        """Where ffmpeg writes how far an audio conversion has got (yt-dlp reports only its start and end)."""
        return self.job_dir / "convert.progress"

    @property
    def session_archive(self) -> Path:
        """The videos a Download again saved so far, so a pause, a restart, or a retry doesn't fetch
        them a second time; the queue clears it when Download again starts over."""
        return self.job_dir / SESSION_ARCHIVE

    @property
    def lists(self) -> Path:
        """Where yt-dlp writes each playlist's details, with its videos, before downloading them."""
        return self.job_dir / "lists"


@dataclass(frozen=True)
class Auth:
    """How a run signs in: a cookies file, or cookies read from a browser on each run."""

    cookies_file: str = ""
    browser: str = ""  # yt-dlp's --cookies-from-browser value, such as "firefox" or "firefox:Profile"


def escape_template(text: str) -> str:
    """A literal for a yt-dlp output template ("%" is its field marker)."""
    return text.replace("%", "%%")


def folder_name(text: str) -> str:
    """A name Windows accepts for one folder: no path separators or reserved characters, at most 100 long."""
    cleaned = _UNSAFE_NAME.sub("_", text).strip().rstrip(". ")
    return cleaned[:100].rstrip(". ") or "Downloads"


def print_arg(stage: str, template: str) -> list[str]:
    """A --print argument for an allowed stage (yt-dlp silently prints a mistyped stage as text)."""
    if stage not in _STAGES:
        raise ValueError(f"Unknown --print stage: {stage}")
    return ["--print", f"{stage}:{template}"]


def base_args(tools: ToolSet, cache_dir: Path) -> list[str]:
    """The options every yt-dlp run starts with."""
    return [
        tools.ytdlp,
        "--ignore-config",
        "--no-plugin-dirs",
        "--no-remote-components",
        "--no-js-runtimes",
        "--js-runtimes", f"deno:{tools.deno}",
        "--ffmpeg-location", tools.ffmpeg_dir,
        "--cache-dir", str(cache_dir),
        "--color", "never",
        "--encoding", "utf-8",
        "--windows-filenames",
        "--socket-timeout", "30",
        "--no-quiet",
        "--newline",
    ]


def retry_args() -> list[str]:
    """yt-dlp's own retries inside one attempt (the original script's values)."""
    return [
        "--retries", "10",
        "--fragment-retries", "10",
        "--extractor-retries", "5",
        "--file-access-retries", "5",
        "--retry-sleep", "http:exp=1:30",
        "--retry-sleep", "fragment:exp=1:30",
        "--retry-sleep", "extractor:exp=1:30",
        "--retry-sleep", "file_access:exp=1:30",
    ]


def auth_args(auth: Auth | None) -> list[str]:
    """--cookies or --cookies-from-browser, when the run signs in."""
    if auth is None:
        return []
    if auth.cookies_file:
        return ["--cookies", auth.cookies_file]
    if auth.browser:
        return ["--cookies-from-browser", auth.browser]
    return []


def network_args(options: DownloadOptions) -> list[str]:
    """Proxy, IPv4, and speed limit options."""
    args: list[str] = []
    if options.proxy:
        args += ["--proxy", options.proxy]
    if options.force_ipv4:
        args.append("--force-ipv4")
    if options.limit_rate > 0:
        args += ["--limit-rate", str(options.limit_rate)]
    return args


def url_args(urls: Sequence[str], job_dir: Path) -> tuple[list[str], str]:
    """The links after "--", or a batch file for many links; returns (args, batch file text or "")."""
    if len(urls) > MAX_INLINE_URLS:
        batch = job_dir / "urls.txt"
        return ["--batch-file", str(batch)], "".join(f"{url}\n" for url in urls)
    return ["--", *urls], ""


def format_selector(options: DownloadOptions) -> str:
    """The -f selector: the best format whose shorter side fits the limit (the original script's rule).

    Portrait formats (aspect ratio below 1) are capped by width and landscape ones by height, so
    one limit fits Shorts and regular videos alike. The last pair accepts formats a site reports
    without a height. Each group ranks combined and video-only streams together so a lower quality
    cannot win just because it has separate audio. Audio selectors prefer streams needing no conversion.
    """
    if options.kind == "audio":
        return _AUDIO_SELECTORS[options.audio_format]
    height = options.max_height
    if not height:
        return _with_audio("bv*", "b", options)
    portrait = _with_audio(f"bv*[width<={height}][aspect_ratio<1]", f"b[width<={height}][aspect_ratio<1]", options)
    landscape = _with_audio(f"bv*[height<={height}]", f"b[height<={height}]", options)
    unknown = _with_audio(f"bv*[height<=?{height}]", f"b[height<=?{height}]", options)
    return f"{portrait}/{landscape}/{unknown}"


def _with_audio(video: str, combined: str, options: DownloadOptions) -> str:
    """The best `video`, with separate audio when needed, and dubbed tracks when requested.

    The original-language track comes from the "lang" sort; each chosen language adds its own best
    track. When a video lacks one of them, the next alternative keeps just the original. The combined
    fallback covers sites without standalone audio. yt-dlp keeps one audio stream unless asked for more.
    """
    plain = f"{video}+{FULL_AUDIO}/{video}+ba/{combined}"
    if not options.multi_audio:
        return plain
    extra = "".join(f"+ba[language^={code}][format_id!*=drc]" for code in options.audio_langs)
    return f"{video}+{FULL_AUDIO}{extra}/{plain}"


def format_sort(options: DownloadOptions, pieces: bool = False) -> str:
    """The -S order that breaks ties between formats the selector allows. `pieces` puts streams that
    come in pieces ahead of plain files in the balanced order (for a try after those failed)."""
    if options.kind == "audio":
        return AUDIO_SORT
    if options.container == "webm":
        return "res,+hasaud,lang,vcodec:vp9,acodec:opus"
    return _PIECES_SORT if pieces and options.codec_profile == "balanced" else SORT_PROFILES[options.codec_profile]


def folder_template(source: Source) -> str:
    """The folder under the download root: the root itself for one video, a folder of its own for several.

    A video, Short, or song goes straight into the root ("."). A playlist, channel, or profile gets a
    folder named after it, YouTube's as the original script named them. A post or another page gets
    one when it holds several videos, which yt-dlp then reports as a playlist; with one video it names
    no playlist and the "." default keeps the file in the root. An empty default would not: the file
    name would then start with "/" and land at the top of the drive.
    """
    if source.kind in ("video", "short"):
        return "."
    if source.kind == "channel":
        tab = CHANNEL_TABS.get(source.tab, "")
        sub = escape_template(tab) if tab else "%(playlist_title|Videos).100B"
        return f"%(channel,uploader,playlist_uploader|Channel).100B/{sub}"
    if source.kind == "playlist" and source.site == "youtube":
        # As the original script named them; "." when the list can't be read and yt-dlp takes just
        # the video the link also names (watch?v=...&list=...), so it isn't filed under "NA".
        return "%(playlist|.).100B"
    if source.kind == "profile":
        return "%(uploader,channel,playlist_uploader,playlist_title|Profile).100B"
    return "%(playlist_title,playlist|.).100B"


def output_template(source: Source, options: DownloadOptions, folder: str = "") -> str:
    """The staged file name: title, ID, and requested profile, renamed to a clean name afterwards.

    `folder` names the folder outright, as a path below the download root ("Mix", "Channel/Videos"),
    instead of from the video's details: a playlist subscription's new uploads, or a list's video
    downloaded by its own link, carry no playlist name.
    """
    prefix = _FILENAME_PREFIX[options.filename_style]
    # A part's times are in its name, so two parts of one video don't overwrite each other.
    part = f" ({options.section_label})" if options.has_section else ""
    return f"{_output_folder(source, folder)}/{prefix}%(title).100B{part} [%(id).64B] (requested-{options.profile}).%(ext)s"


def chapter_template(source: Source, options: DownloadOptions, folder: str = "") -> str:
    """Where --split-chapters writes each chapter: a folder of the video's own beside the whole file,
    named by its ID so the app finds it when yt-dlp reports the whole file (it prints nothing for the
    chapters), and numbered by the chapter's place in the video."""
    return (f"{_output_folder(source, folder)}/{CHAPTERS_FOLDER}%(id).64B/%(section_number)03d "
            f"%(section_title).100B [%(id).64B] (requested-{options.profile}).%(ext)s")


def _output_folder(source: Source, folder: str) -> str:
    """The download's folder as a template: `folder` named outright, or from the video's details."""
    return "/".join(escape_template(folder_name(part)) for part in folder.split("/")) if folder \
        else folder_template(source)


def media_args(source: Source, options: DownloadOptions, pieces: bool = False) -> list[str]:
    """Format, container, subtitle, lyrics, and embedding options."""
    args = ["--format", format_selector(options), "--format-sort", format_sort(options, pieces)]
    if options.kind == "audio":
        args += _audio_args(source, options)
    else:
        if options.container == "webm":
            args += ["--merge-output-format", "webm/mkv"]
        else:
            args += ["--merge-output-format", options.container, "--remux-video", options.container]
        if options.multi_audio:
            args.append("--audio-multistreams")
        args += _subtitle_args(options)
        if options.embed_thumbnail and options.container in ("mp4", "mkv"):
            args += ["--embed-thumbnail", "--convert-thumbnails", "jpg"]
    # Embedding details also writes each audio track's language, which players show to pick a dub, so
    # several tracks always get it.
    if options.embed_metadata or options.multi_audio:
        args.append("--embed-metadata")
    # A part or a chapter's file would carry the whole video's chapter marks, at the wrong times.
    if options.embed_chapters and not options.has_section and not options.split_chapters:
        args.append("--embed-chapters")
    if site_by_key(source.site) is None:
        args += ["--parse-metadata", ONLY_VIDEO]
    if source.site == "facebook":
        args += ["--replace-in-metadata", "title", _FACEBOOK_COUNTS, ""]
    if options.sponsorblock != "off" and source.site == "youtube":
        # SponsorBlock's times are the whole video's, so a part can only have them marked, not cut out.
        cut = options.sponsorblock == "remove" and not options.has_section
        args += ["--sponsorblock-remove" if cut else "--sponsorblock-mark", ",".join(options.sponsorblock_categories)]
    return args


def cuts_segments(source: Source, options: DownloadOptions) -> bool:
    """True when SponsorBlock cuts parts out, which shifts every caption and lyric timing after them."""
    return options.sponsorblock == "remove" and source.site == "youtube" and not options.has_section


def keeps_caption_timings(source: Source, options: DownloadOptions) -> bool:
    """True when the saved file starts where the video does and keeps its length, so the site's
    captions line up with it: not a part, not a chapter, and nothing cut out."""
    return not (cuts_segments(source, options) or options.has_section or options.split_chapters)


def _audio_args(source: Source, options: DownloadOptions) -> list[str]:
    """Extraction, bitrate, cover, metadata, and lyrics captions for an audio download."""
    # Before anything reads the title: the file name and the tags both take the song's own.
    args = ["--extract-audio", "--audio-format", options.audio_format,
            "--replace-in-metadata", "title", MUSIC_TITLE_NOISE, ""]
    if not options.lossless_audio:
        # yt-dlp counts Vorbis' levels from the best, 0, to 10.
        args += ["--audio-quality", str(10 - FormatDefaults.VORBIS_LEVELS[options.audio_quality])
                 if options.audio_format == "vorbis" else f"{options.audio_bitrate}K"]
    if options.embed_thumbnail:
        # WAV can't hold a cover, so the cover is saved beside it as "<name>.jpg". The empty template
        # leaves out the list's own cover, which yt-dlp would save in the list's folder; that file
        # belongs to no song and would keep the folder once its songs were deleted.
        cover = ["--write-thumbnail", "--output", "pl_thumbnail:"] if options.audio_format == "wav" \
            else ["--embed-thumbnail"]
        args += [*cover, "--convert-thumbnails", "jpg"]
        if options.cover == "square":
            args += ["--postprocessor-args", SQUARE_COVER]
    if options.embed_metadata:
        args += ["--replace-in-metadata", "uploader", ARTIST_SUFFIX, "", "--parse-metadata", _TITLE_TAGS]
    if options.lyrics and keeps_caption_timings(source, options):
        # Captions become timed lyrics (.lrc) beside the audio; the lyrics step names and checks them.
        # Cut segments would shift every line, so those downloads look lyrics up by length instead;
        # a chapter's song is looked up on its own, and a part gets none.
        args.append("--write-subs")
        if options.auto_subtitles:
            args.append("--write-auto-subs")
        args += ["--sub-langs", options.subtitle_langs, "--convert-subs", "lrc"]
    return args


def _subtitle_args(options: DownloadOptions) -> list[str]:
    """A video's subtitles: embedded, separate files, or both."""
    if options.subtitles == "none":
        return []
    args = ["--write-subs"]
    if options.auto_subtitles:
        args.append("--write-auto-subs")
    args += ["--sub-langs", options.subtitle_langs]
    if options.subtitles in ("sidecar", "both"):
        args += ["--convert-subs", options.subtitle_format]
    if options.subtitles in ("embed", "both"):
        args.append("--embed-subs")
    if options.subtitles == "embed":
        args += ["--compat-options", "no-keep-subs"]
    return args


def playlist_list_args(lists: Path) -> list[str]:
    """Have yt-dlp write each playlist's details, with every video in it, before the first download.

    Only the playlist file is written: the empty "infojson" template leaves out one per video, and
    --no-clean-info-json keeps the list of videos, which cleaning would drop. yt-dlp announces the file
    with "[info] Writing playlist metadata as JSON to: <path>" (read in progress.py). A channel's tabs
    each get a file of their own, so the name carries the title as well as the ID.
    """
    template = escape_template(str(lists)) + "/%(id).40B %(title).60B.%(ext)s"
    return ["--write-info-json", "--no-clean-info-json", "--no-embed-info-json",
            "--output", "infojson:", "--output", f"pl_infojson:{template}"]


def run_marker() -> str:
    """A marker for one run's lines, which no site can know in advance."""
    return f"@@gfgr-{secrets.token_hex(8)}:"


def structured_output_args(journal: Path, marker: str = MARKER) -> list[str]:
    """Progress, item, and finished-file lines the app parses, plus yt-dlp's own file journal."""
    file_line = f"%(.{{{_FILE_FIELDS}}})j"
    return [
        "--progress",
        "--progress-delta", "0.5",
        "--no-simulate",
        "--progress-template", f"download:{marker}{_DOWNLOAD_PROGRESS}",
        "--progress-template", f"postprocess:{marker}{_POSTPROCESS_PROGRESS}",
        *print_arg("video", f"{marker}item %(.{{{_ITEM_FIELDS}}})j"),
        *print_arg("video", f"{marker}parts %(requested_formats.:.{{format_id,vcodec,acodec,filesize,filesize_approx,tbr}})j"),
        *print_arg("after_move", f"{marker}file {file_line}"),
        "--print-to-file", f"after_move:{file_line}", escape_template(str(journal)),
    ]


def skip_filter(skip_ids: Sequence[str]) -> list[str]:
    """A --match-filters that leaves out items known to fail for good (private, removed)."""
    ids = [item for item in dict.fromkeys(skip_ids) if item and all(ch.isalnum() or ch in "-_" for ch in item)]
    if not ids:
        return []
    return ["--match-filters", " & ".join(f"id!={item}" for item in ids[:MAX_SKIP_FILTERS])]


def items_hold(items: str, number: int) -> bool:
    """Whether a --playlist-items choice ("" for every video, or such as "1:5,8" or a run's "2::3")
    takes this playlist number; a part counted from the end is never taken to."""
    if not items.strip():
        return True
    for part in (piece.strip().replace("-", ":", 1) for piece in items.split(",")):
        start, colon, rest = part.partition(":")
        stop, _, step = rest.partition(":")
        try:
            first = int(start) if start else 1
            last = int(stop) if stop else None
            every = int(step) if step else 1
        except ValueError:
            continue
        if not colon:
            last = first
        if first > 0 and every > 0 and (last is None or last > 0) and first <= number \
                and (last is None or number <= last) and (number - first) % every == 0:
            return True
    return False


def items_first(items: str, first: Sequence[int]) -> str:
    """A --playlist-items choice that downloads the playlist numbers in `first`, in that order, before
    the rest of `items` ("" for every video); numbers the choice doesn't take are left out. yt-dlp keeps
    the order given, fetches each video once, and still names each by its own number."""
    wanted = [str(number) for number in dict.fromkeys(first) if number > 0 and items_hold(items, number)]
    return ",".join([*wanted, items.strip() or "1:"]) if wanted else items


def first_links(urls: Sequence[str], first: Sequence[str]) -> tuple[str, ...]:
    """A list of links with those in `first` (in that order) ahead of the rest; others are left out."""
    ahead = [url for url in dict.fromkeys(first) if url in urls]
    return (*ahead, *(url for url in urls if url not in ahead))


def staging_folder(paths: RunPaths, pieces: bool = False) -> Path:
    """Where an attempt writes its partial files. Streams in pieces have a folder of their own: yt-dlp
    would go on with a plain file's partial from another stream of the same name, and spoil it."""
    return paths.incomplete / "pieces" if pieces else paths.incomplete


def quick_read(source: Source, options: DownloadOptions, signed_in: bool) -> bool:
    """True when a download can first try the YouTube client that needs no JavaScript challenge: one
    video, signed out, in its original language, at a quality that client is known to offer."""
    return (source.site == "youtube" and source.kind in ("video", "short") and not signed_in
            and options.audio_tracks == "original" and not options.live_from_start and not options.wait_for_video
            and (options.kind == "audio" or 0 < options.max_height <= _QUICK_MAX_HEIGHT))


def download_command(url: str, source: Source, options: DownloadOptions, tools: ToolSet, paths: RunPaths,
                     auth: Auth | None = None, skip_ids: Sequence[str] = (), urls: Sequence[str] = (),
                     folder: str = "", marker: str = MARKER, video_encoder: str = "", details: bool = False,
                     quick: bool = False, pieces: bool = False) -> list[str]:
    """One download attempt: resumable, archived, and reporting progress as JSON lines.

    `urls`, when given, are downloaded in place of `url` (a subscription's new uploads); over
    MAX_INLINE_URLS they go through a batch file the caller writes (see url_args). `folder` names the
    folder outright (see output_template). `marker` starts the lines the app reads (see run_marker).
    `video_encoder` is the graphics card encoder an Exact cut encodes with (see core/gpu.py).
    With `details`, yt-dlp reads the link's details from its input and downloads from them without reading
    the link again (they can hold the site's cookies, so they are never written to a file); `quick` reads YouTube only as the client that needs no JavaScript challenge.
    `pieces` prefers streams that come in pieces (see format_sort).
    """
    root = paths.root
    command = base_args(tools, paths.cache_dir) + retry_args() + [
        "--yes-playlist" if source.is_collection else "--no-playlist",
        "--no-abort-on-error",
        "--abort-on-unavailable-fragments",
        "--continue",
        "--part",
        "--no-overwrites",
        *_archive_args(options, paths),
        "--paths", str(root),
        "--paths", f"temp:{staging_folder(paths, pieces)}",
        "--output", output_template(source, options, folder),
        "--http-chunk-size", "8M",
        "--concurrent-fragments", str(options.fragments),
    ]
    if quick:
        command += ["--extractor-args", _QUICK_CLIENT]
    if options.split_chapters:
        command += ["--split-chapters", "--output", f"chapter:{chapter_template(source, options, folder)}"]
    command += media_args(source, options, pieces)
    if options.kind == "audio":
        # ffmpeg's own progress, written as it converts; forward slashes, since yt-dlp splits these
        # arguments like a shell, and quotes for the spaces in the app's data folder.
        command += ["--postprocessor-args", f'ExtractAudio+ffmpeg_o:-progress "{paths.convert_progress.as_posix()}"']
    command += network_args(options)
    command += auth_args(auth)
    if options.items:
        command += ["--playlist-items", options.items]
    if options.live_from_start:
        command.append("--live-from-start")
    if options.wait_for_video:
        command += ["--wait-for-video", "15-120"]
    if options.has_section:
        start, end = options.section
        command += ["--download-sections", f"*{start:g}-{'inf' if end is None else f'{end:g}'}"]
        if options.exact_cut:
            command.append("--force-keyframes-at-cuts")
            if gpu_cut(options):
                command += cut_args(video_encoder)
    command += skip_filter(skip_ids)
    command += structured_output_args(paths.journal, marker)
    command += playlist_list_args(paths.lists)
    if details:
        return command + ["--load-info-json", "-"]
    return command + (url_args(urls, paths.job_dir)[0] if urls else ["--", url])


def gpu_cut(options: DownloadOptions) -> bool:
    """Whether the download encodes video again (an Exact cut of a Part) into a file a graphics card's
    H.264 encoder can write: an MP4 or MKV video, not WebM, which holds no H.264."""
    return options.has_section and options.exact_cut and options.kind == "video" and options.container != "webm"


def _archive_args(options: DownloadOptions, paths: RunPaths) -> list[str]:
    """The download archive: the job's own, or one for this run only when downloading again past it
    (so a restart after a stall doesn't fetch what the run already saved). A part keeps none: yt-dlp
    would record the whole video as downloaded, and another part, or the whole video later, would be
    skipped."""
    if options.has_section:
        return ["--no-download-archive"]
    return ["--download-archive", str(paths.session_archive if options.ignore_archive else paths.archive)]


def analyze_command(url: str, tools: ToolSet, cache_dir: Path, auth: Auth | None = None,
                    options: DownloadOptions | None = None, single: bool = False) -> list[str]:
    """Read a link's details without downloading: one JSON document, playlists listed flat."""
    command = base_args(tools, cache_dir) + [
        "--dump-single-json",
        "--flat-playlist",
        "--no-playlist" if single else "--yes-playlist",
        "--extractor-retries", "3",
    ]
    if options is not None:
        command += network_args(options)
    command += auth_args(auth)
    return command + ["--", url]


# What a list's read prints for each of its videos, and for the list itself once it is read.
_LIST_ENTRY_FIELDS = f"{_ENTRY_FIELDS},thumbnails,_type,view_count"
_LIST_FIELDS = "id,title,uploader,channel,playlist_uploader,webpage_url,extractor_key,thumbnails"


def list_command(url: str, tools: ToolSet, cache_dir: Path, auth: Auth | None = None,
                 options: DownloadOptions | None = None, marker: str = MARKER, limit: int = 0) -> list[str]:
    """Read a playlist's or channel's videos flat as they arrive, without downloading: one marked
    line per video ("entry"), then the list's own details ("pl") once its last page is read.
    `limit` reads only that many videos (0: every one)."""
    command = base_args(tools, cache_dir) + [
        "--flat-playlist",
        "--lazy-playlist",
        "--yes-playlist",
        "--extractor-retries", "3",
        *print_arg("video", f"{marker}entry %(.{{{_LIST_ENTRY_FIELDS}}})j"),
        *print_arg("playlist", f"{marker}pl %(.{{{_LIST_FIELDS}}})j"),
    ]
    if limit:
        command += ["--playlist-items", f"1:{limit}"]
    if options is not None:
        command += network_args(options)
    command += auth_args(auth)
    return command + ["--", url]


def check_command(urls: Sequence[str], tools: ToolSet, archive: Path, cache_dir: Path, job_dir: Path,
                  auth: Auth | None = None, newest: int = 60,
                  options: DownloadOptions | None = None, marker: str = MARKER,
                  whole: bool = False) -> tuple[list[str], str]:
    """List a subscription's newest uploads that aren't in its archive, without downloading.

    Channel tabs are newest first, so the scan stops at the first archived item; yt-dlp then exits
    with status 101, which means success here. A playlist (`whole`) is read to its end, up to
    `newest` entries: its new videos are usually added last. Returns (command, batch file text or "").
    """
    command = base_args(tools, cache_dir) + [
        "--flat-playlist",
        "--lazy-playlist",
        "--yes-playlist",
        "--playlist-items", f"1:{max(newest, 1)}",
        "--download-archive", str(archive),
        *(() if whole else ("--break-on-existing", "--break-per-input")),
        "--sleep-requests", "1",
        *print_arg("video", f"{marker}entry %(.{{{_ENTRY_FIELDS}}})j"),
        *print_arg("playlist", f"{marker}pl %(.{{id,title,uploader,channel,webpage_url,extractor_key}})j"),
    ]
    if options is not None:
        command += network_args(options)
    command += auth_args(auth)
    links, batch = url_args(urls, job_dir)
    return command + links, batch


def account_check_command(url: str, tools: ToolSet, cache_dir: Path, auth: Auth) -> list[str]:
    """Read the first entry of a list only a signed-in account can see (YouTube's Watch later).

    Exit status 0 means the sign-in works; nothing is downloaded.
    """
    return base_args(tools, cache_dir) + [
        "--flat-playlist",
        "--playlist-items", "1",
        "--skip-download",
        "--extractor-retries", "2",
    ] + auth_args(auth) + ["--", url]


# yt-dlp's exit status when --break-on-existing stopped at an archived item.
EXIT_BREAK_ON_EXISTING = 101
