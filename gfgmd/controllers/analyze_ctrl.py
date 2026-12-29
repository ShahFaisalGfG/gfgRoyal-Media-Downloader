# analyze_ctrl.py - read a link's details for Download options and queue it with chosen options
#
# Each link read is a _Read: YouTube's quick title and thumbnail (oEmbed, about a second), then
# yt-dlp's details (several seconds), or gallery-dl's list of pictures for a picture link and for a
# post with pictures only. A playlist's or channel's videos arrive page by page, and the details of
# videos a list names by link only follow in the background (core.describe). Reading
# starts when a link is pasted (prefetch), and finished reads are kept for a while, so opening
# Download options is often instant. The panel shows one read at a time; a read that finishes after
# another link was opened only fills the cache.

from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from gfgmd.config.defaults import FormatDefaults
from gfgmd.core.analyze import Analysis, AnalyzeError, Entry, analyze, analyze_list, entry_from, items_spec, parse_info
from gfgmd.core.archive import archive_path, read_archive_ids
from gfgmd.core.command import Auth
from gfgmd.core.describe import Details, describe, shared_uploader, unnamed, with_details
from gfgmd.core.details import can_start
from gfgmd.core.errors import Failure
from gfgmd.core.gallery import LIST_LIMIT, GallerySpec, list_pictures, photos_only
from gfgmd.core.options import DownloadOptions
from gfgmd.core.page_media import media_kind, nameless, page_source
from gfgmd.core.progress import is_container
from gfgmd.core.public_pages import Pages, read_public
from gfgmd.core.quick_info import QuickInfo, quick_info
from gfgmd.core.schedule import live_launch_time
from gfgmd.core.secret_store import SecretError
from gfgmd.core.sites import site_by_key
from gfgmd.core.spotify import EMBED_LIMIT, SpotifyError, read_page, to_analysis
from gfgmd.core.sources import MIX_LIMIT, Source, canonical_url, is_mix, single_video, source_from_url, video_link
from gfgmd.core.youtube import Fetch as YouTubeFetch, page_video_id, read_list, read_video
from gfgmd.controllers.queue_ctrl import QueueController, base_options, with_network
from gfgmd.models.entry_model import EntryModel
from gfgmd.services.context import VAULT_METHODS, AppContext
from gfgmd.services.tasks import TaskRunner, unnamed_errors
from gfgmd.utils.format import count_media, format_bytes, format_duration
from gfgmd.utils.helpers import DOT
from gfgmd.utils.languages import language_name, subtitle_tracks
from gfgmd.utils.logging import write_log
from gfgmd.utils.settings import load_settings


# What reading a link says when it failed for a reason the app doesn't recognize.
_UNREADABLE = "This link couldn't be read. Check that it opens in your browser, then try again."
_NOT_PRIVATE = "This can't be downloaded from Incognito. Open one finished video, or switch to Normal."
_NO_TOOLS = "The download tools aren't installed yet. Click Download tools."
# Sites whose lists are songs, not videos (for "19 songs").
_MUSIC_SITES = ("soundcloud.com", "bandcamp.com", "mixcloud.com", "audiomack.com", "jiosaavn.com", "deezer.com")
# Sites whose videos the app reads whole: their pages hold nothing better, and Spotify's hold no video.
READ_WHOLE = ("youtube", "spotify")
# Failures that a page opened in the browser can get past, unlike a full disk or missing tools.
_BROWSER_MAY_HELP = frozenset({"unsupported", "no_formats", "extractor_broken", "refused", "bot_check", "auth_required",
                               "limited_or_private", "format", "reload", "unknown"})
# What Best expects at least of a site the app doesn't know, whose link often gives only a small fallback file.
_BEST_AT_LEAST = 720
_PAGE = re.compile(r"Downloading (?:API JSON )?page (\d+)", re.IGNORECASE)
# Finished reads are kept this long, and this many at most, for opening the same link again.
KEEP_SECONDS = 600
KEEP_READS = 20


@dataclass(eq=False)
class _Read:
    """One link being read, or read."""

    url: str  # the link yt-dlp reads (a video inside a playlist: the video's own link, unless the playlist is wanted)
    source: Source
    key: tuple[str, int]  # the link and the signed-in account it was read with
    streams: bool  # a YouTube playlist or channel: its videos arrive as each page is read
    stop: threading.Event = field(default_factory=threading.Event)
    finished_at: float = 0.0
    quick: QuickInfo | None = None
    # A YouTube video's qualities and sizes from its page, shown until yt-dlp's read is in.
    preview: Analysis | None = None
    result: Analysis | None = None
    archived: set[str] = field(default_factory=set)
    error: str = ""
    action: str = ""
    status: str = "Reading the link..."
    # Videos read so far (the worker adds them; the GUI shows them), and whether one is itself a list.
    entries: list[Entry] = field(default_factory=list)
    containers: bool = False
    # The details of videos the list named by link only (see core.describe): found on the pool and not
    # shown yet, every one found so far, and whether more are being read.
    found: list[Details] = field(default_factory=list)
    described: dict[str, Details] = field(default_factory=dict)
    describing: bool = False
    # A video found on the Browser page, with its details read there already; an Incognito page's names
    # neither the page nor a picture (which would be fetched again outside its session).
    page_info: dict[str, Any] | None = None
    private: bool = False
    # Why reading failed (see core.errors), "" when it didn't.
    error_key: str = ""
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def done(self) -> bool:
        return self.finished_at > 0


class AnalyzeController(QObject):
    """Download options: details, qualities, subtitles, entries, and Download."""

    changed = Signal()
    busyChanged = Signal()
    statusChanged = Signal()
    notice = Signal(str)

    def __init__(self, context: AppContext, queue: QueueController, parent: QObject | None = None,
                 quick_fetch: Any = None, youtube_fetch: YouTubeFetch | None = None,
                 pages: Pages | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._queue = queue
        # Reads in one pool and the quick titles in another, so a title never waits for a read; the
        # details of lists' unnamed videos one list at a time (each runs several yt-dlp runs itself).
        self._runner = TaskRunner(2, self)
        self._quick_runner = TaskRunner(2, self)
        self._describe_runner = TaskRunner(1, self)
        # The app reads YouTube's oEmbed page; tests pass a fake (None skips the quick title).
        self._quick_fetch = quick_fetch
        # The same for YouTube's pages, which list a video's qualities and a playlist's videos at once.
        self._youtube_fetch = youtube_fetch
        # And for the pages some sites serve to everyone, where yt-dlp needs an account.
        self._pages = pages
        self._entries = EntryModel(self)
        self._reads: dict[tuple[str, int], _Read] = {}
        self._current: _Read | None = None
        # The Browser's tab that asked for what is shown; None for the Downloads page.
        self.owner: object | None = None
        self._shown = 0  # how many of the current read's entries the list shows
        # The link as given, and for a video inside a playlist which one is read ("video", "playlist").
        self._link = ""
        self._scope = ""
        # Several links shown at once (Smart Mode off): one set of choices for all of them.
        self._links: list[str] = []
        self._error = ""
        self._action = ""
        # Worker threads write a read's status and entries; this timer shows them on the GUI thread.
        self._tick = QTimer(self)
        self._tick.setInterval(400)
        self._tick.timeout.connect(self._show_progress)

    # ── Properties ────────────────────────────────────────────────────────

    @property
    def _result(self) -> Analysis | None:
        """What is known of the link: yt-dlp's read, or what a video's page says until it is in."""
        current = self._current
        return (current.result or current.preview) if current else None

    @Property(bool, notify=changed)
    def inBrowser(self) -> bool:
        """True for what a tab of the Browser asked for, which the Downloads page doesn't show."""
        return self.owner is not None

    @Property(QObject, constant=True)
    def entries(self) -> EntryModel:
        return self._entries

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        """True while the link is read and its qualities aren't known yet."""
        return self._current is not None and not self._current.done and self._current.preview is None

    @Property(str, notify=statusChanged)
    def status(self) -> str:
        """What reading the link is doing, in plain words, while busy."""
        return self._current.status if self._current is not None and self.busy else ""

    @Property(bool, notify=changed)
    def hasResult(self) -> bool:
        """True when the choices can show: the video's details are read, a list's videos are arriving,
        or several links are shown."""
        if self._links:
            return True
        current = self._current
        return current is not None and not current.error and (self._result is not None or current.streams)

    @Property(bool, notify=changed)
    def ready(self) -> bool:
        """True when Download can queue: everything is read (or several links are shown)."""
        return bool(self._links) or self._result is not None

    @Property(bool, notify=changed)
    def complete(self) -> bool:
        """True once everything about the link is read: until then a YouTube video shows its qualities,
        and its subtitles, dubbed tracks, and chapters are still to come."""
        return bool(self._links) or (self._current is not None and self._current.result is not None)

    @Property(int, notify=changed)
    def linkCount(self) -> int:
        """How many links share the choices (0 when one link is read)."""
        return len(self._links)

    @Property(str, notify=changed)
    def error(self) -> str:
        return self._current.error if self._current is not None and self._current.error else self._error

    @Property(str, notify=changed)
    def errorAction(self) -> str:
        """The button the error offers: signin, update_tools, or ""."""
        return self._current.action if self._current is not None and self._current.error else self._action

    @Property(str, notify=changed)
    def errorSite(self) -> str:
        """The key of the site the error's Sign in is for."""
        return self._current.source.site if self._current is not None else ""

    @Property(bool, notify=changed)
    def suggestsBrowser(self) -> bool:
        """True when the page may hold a better video than the link gave: nothing usable was found, or
        less than Preferences asks for. Of a site the app doesn't know, Best expects 720p, and a file of
        unknown quality may be a small stand-in for what the page plays."""
        current = self._current
        if current is None or current.page_info is not None or current.private or current.source.site in READ_WHOLE:
            return False
        if current.error:
            return current.error_key in _BROWSER_MAY_HELP
        result = self._result
        if result is None or result.kind != "video":
            return False
        known = site_by_key(current.source.site) is not None
        if not result.heights:
            return not known and not media_kind(current.url)[0]  # a link to the file itself has no page
        limit = int(load_settings().get("formats", {}).get("max_height", 0) or 0)
        return result.heights[0] < (limit or (0 if known else _BEST_AT_LEAST))

    @Property(bool, notify=changed)
    def private(self) -> bool:
        """True for a video from an Incognito page."""
        return self._current is not None and self._current.private

    @Property(str, notify=changed)
    def url(self) -> str:
        return self._current.url if self._current and not self._current.private else ""

    @Property(str, notify=changed)
    def link(self) -> str:
        """The link as given (a video inside a playlist keeps its list, for switching between the two)."""
        return self._link

    @Property(bool, notify=changed)
    def inPlaylist(self) -> bool:
        """True for a link to a video inside a playlist, which can be read as the video or the playlist."""
        return self._scope != ""

    @Property(str, notify=changed)
    def scope(self) -> str:
        """For a video inside a playlist: "video" or "playlist", whichever is read."""
        return self._scope

    @Property(str, notify=changed)
    def siteKey(self) -> str:
        return self._current.source.site if self._current else ""

    @Property(str, notify=changed)
    def siteLabel(self) -> str:
        return self._context.site(self._current.source.site).label if self._current else ""

    @Property(str, notify=changed)
    def title(self) -> str:
        if self._links:
            return f"{len(self._links)} links"
        current = self._current
        if current is None:
            return ""
        if self._result is not None:
            return self._result.title
        return current.quick.title if current.quick else ""

    @Property(str, notify=changed)
    def uploader(self) -> str:
        current = self._current
        if current is None:
            return ""
        if self._result is not None and self._result.uploader:
            return self._result.uploader
        shared = shared_uploader(current.described.values())  # a list that names no uploader: its videos'
        if shared:
            return shared
        return current.quick.uploader if current.quick else ""

    @Property(str, notify=changed)
    def thumbnail(self) -> str:
        current = self._current
        if current is None:
            return ""
        if self._result is not None and not current.private:
            cover = _cover(self._result)
            if cover:
                return cover
        return current.quick.thumbnail if current.quick else ""

    @Property(bool, notify=changed)
    def isPlaylist(self) -> bool:
        current = self._current
        if current is None:
            return False
        return current.result.kind == "playlist" if current.result is not None else current.streams and not current.error

    @Property(bool, notify=changed)
    def songsOnly(self) -> bool:
        """True for a Spotify link: its songs come from YouTube as audio, whatever Video | Audio says."""
        return self._current is not None and self._current.source.site == "spotify"

    @Property(str, notify=changed)
    def listNote(self) -> str:
        """A word on what the list shows: a Spotify playlist past the 100 songs its page lists."""
        result = self._result
        if self.songsOnly and result is not None and result.kind == "playlist" and len(result.entries) >= EMBED_LIMIT:
            return (f"Spotify's page lists the first {EMBED_LIMIT} songs. With all of them selected, the download "
                    "reads the whole playlist with spotDL first, which can take a few minutes.")
        return ""

    @Property(bool, notify=changed)
    def photos(self) -> bool:
        """True when the link saves pictures: a picture site's, a direct picture, or a post with pictures only."""
        return self._result is not None and self._result.kind == "photo"

    @Property(list, notify=changed)
    def pictures(self) -> list[dict[str, Any]]:
        """The pictures listed for a picture link ({name, preview}), the first LIST_LIMIT at most."""
        result = self._result
        if result is None or result.kind != "photo":
            return []
        return [{"name": entry.title, "preview": entry.thumbnail} for entry in result.entries]

    @Property(bool, notify=changed)
    def postPictures(self) -> bool:
        """True for a post on a site whose posts can hold pictures too (Instagram, X, ...): Download
        options offers to save them along with its videos."""
        current = self._current
        site = site_by_key(current.source.site) if current is not None else None
        return (current is not None and current.source.kind == "post" and site is not None and site.photos
                and not self.photos)

    @Property(bool, notify=changed)
    def selectable(self) -> bool:
        current = self._current
        if current is None:
            return False
        return current.result.selectable if current.result is not None else current.streams and not current.containers

    @Property(str, notify=changed)
    def liveStatus(self) -> str:
        """is_live, is_upcoming, was_live, not_live, or ""."""
        return self._result.live_status if self._result else ""

    @Property(str, notify=changed)
    def startsText(self) -> str:
        """When a scheduled stream or premiere begins."""
        if self._result and self._result.release_timestamp and self._result.live_status == "is_upcoming":
            return datetime.fromtimestamp(self._result.release_timestamp).strftime("%a %d %b, %H:%M")
        return ""

    @Property(str, notify=changed)
    def details(self) -> str:
        """Duration, size estimate, and entry count in one line."""
        if self._links:
            return "One set of choices for every link"
        current = self._current
        if current is None:
            return ""
        result = self._result
        if result is None:
            return f"{count_media(self._shown, self._media_kind())} so far" if current.streams and self._shown else ""
        parts = []
        if result.kind == "photo":
            count = len(result.entries)
            return f"{LIST_LIMIT} or more pictures" if count >= LIST_LIMIT else count_media(count, "photo")
        if result.kind == "playlist":
            parts.append(count_media(len(result.entries), self._media_kind()))
        elif result.duration:
            parts.append(format_duration(result.duration))
        if result.heights:
            parts.append(f"Up to {result.heights[0]}p")
        if result.size_estimate:
            parts.append(f"About {format_bytes(result.size_estimate)}")
        return DOT.join(parts)

    def _media_kind(self) -> str:
        """"audio" for a link to music (YouTube Music, SoundCloud, Bandcamp, Spotify), whose lists hold songs."""
        if self._current is not None and self._current.source.site == "spotify":
            return "audio"
        host = (urlsplit(self._current.url if self._current else "").hostname or "").lower()
        music = host.startswith("music.") or any(host == site or host.endswith("." + site) for site in _MUSIC_SITES)
        return "audio" if music else "video"

    @Property(list, notify=changed)
    def heightOptions(self) -> list[dict[str, Any]]:
        """The resolution limits; for one video, the qualities it offers with about how big each is."""
        result = self._result
        if result is None or not result.heights:
            # One video whose qualities the site doesn't tell has only its best to give.
            limits = FormatDefaults.HEIGHT_OPTIONS[:1] if result is not None and result.kind == "video" else FormatDefaults.HEIGHT_OPTIONS
            return [{"label": label, "code": code} for label, code in limits]
        rows, seen = [], set()
        for _label, limit in FormatDefaults.HEIGHT_OPTIONS:
            height = next((height for height in result.heights if not limit or height <= limit), 0)
            if height and height not in seen:
                seen.add(height)
                size = result.height_sizes.get(height, 0)
                rows.append({"label": (f"Best ({height}p)" if not limit else f"{height}p")
                             + (f"{DOT}{format_bytes(size)}" if size else ""), "code": limit})
        return rows

    @Property(list, notify=changed)
    def subtitleTracks(self) -> list[dict[str, Any]]:
        """The video's subtitles ({code, name, kind}): the creator's, then YouTube's automatic captions of
        its speech, then their machine translations; empty for a list, whose videos differ."""
        result = self._result
        if result is None or result.kind != "video":
            return []
        return subtitle_tracks(result.subtitle_langs, result.auto_subtitle_langs)

    @Property(list, notify=changed)
    def audioTracks(self) -> list[dict[str, Any]]:
        """The video's audio languages ({code, label, original}), original first; empty with just one."""
        if self._result is None:
            return []
        return [{"code": track.code, "label": language_name(track.code) or track.label, "original": track.original}
                for track in self._result.audio_tracks]

    @Property(str, notify=changed)
    def language(self) -> str:
        """The video's own language code ("" when the site doesn't say)."""
        return self._result.language if self._result else ""

    @Property(float, notify=changed)
    def duration(self) -> float:
        """The video's length in seconds (0 for a list, or when the site doesn't say)."""
        result = self._result
        return result.duration if result is not None and result.kind == "video" else 0.0

    @Property(list, notify=changed)
    def chapters(self) -> list[dict[str, Any]]:
        """The video's chapters ({title, start, end} in seconds), for picking a part or splitting by them."""
        result = self._result
        if result is None or result.kind != "video":
            return []
        return [{"title": chapter.title, "start": chapter.start, "end": chapter.end} for chapter in result.chapters]

    # ── Reading ───────────────────────────────────────────────────────────

    @Slot(str)
    @Slot(str, str)
    def analyze(self, url: str, scope: str = "", owner: object | None = None) -> None:
        """Show a link's details, reading them unless they were read (or are being read) already.

        For a link to a video inside a playlist, `scope` says which is read: "video" or "playlist";
        without it, the answer remembered in Preferences, else the video.
        """
        if not scope:  # with one, it is the link shown that is read another way
            self.owner = owner
        self._links = []
        try:
            source = source_from_url(url)
        except ValueError as error:
            self._show_failure(str(error), "")
            return
        self._link, self._scope = url, ""
        if source.video_id:
            self._scope = scope if scope in ("video", "playlist") else self._remembered_scope()
            if self._scope == "video":
                url, source = video_link(source, url), single_video(source)
        read = self._read_for(url, source)
        if read is None:
            self._show_failure(_NO_TOOLS, "repair_tools")
            return
        self._show(read)

    def show_page_video(self, info: dict[str, Any], page: str, private: bool, owner: object | None = None) -> None:
        """Show a video found on the Browser page, whose details are known already."""
        self.owner = owner
        self._links, self._scope, self._link = [], "", "" if private else page
        source = page_source(str(info["id"]), page, private)
        self._show(_Read(self._link, source, (self._link, 0), False, finished_at=time.monotonic(),
                         result=parse_info(info, _read_options()), page_info=info, private=private))

    def read_private(self, url: str, owner: object | None = None) -> None:
        """Read the link of a page open in Incognito: without a sign-in, and remembered nowhere."""
        self.owner = owner
        try:
            source = source_from_url(url)
            tools = self._context.tools()
        except ValueError as error:
            self._show_failure(str(error), "")
            return
        except RuntimeError as error:
            write_log(f"Reading a link can't start: {error}", "critical")
            self._show_failure(_NO_TOOLS, "repair_tools")
            return
        if source.video_id:
            url, source = video_link(source, url), single_video(source)
        self._links, self._scope, self._link = [], "", ""
        read = _Read(canonical_url(source, url), source, ("", 0), False, private=True)
        self._runner.start(unnamed_errors(self._private_work), read, tools, _read_options(),
                           on_done=lambda outcome: self._finished(read, outcome),
                           on_error=lambda _message: self._finished(read, (None, None)))
        self._show(read)

    def _private_work(self, read: _Read, tools: Any, options: DownloadOptions) -> tuple[Analysis | None, Failure | None]:
        """On the pool: read an Incognito page's link; its details are what the download then starts from."""
        found: list[dict[str, Any]] = []
        try:
            result = analyze(read.url, tools, self._context.cache_dir, None, options, single=True, stop=read.stop,
                             on_info=found.append)
        except AnalyzeError as error:
            return None, error.failure
        if found and can_start(found[-1], options):
            read.page_info = nameless(found[-1])
        return result, None

    @Slot(str)
    def prefetch(self, url: str) -> None:
        """Start reading a pasted link before Download options open; nothing shows until they do."""
        try:
            source = source_from_url(url)
        except ValueError:
            return
        if source.video_id and self._remembered_scope() == "video":
            url, source = video_link(source, url), single_video(source)
        # Only the newest pasted link is worth reading ahead; an older one still being read stops.
        for read in list(self._reads.values()):
            if read is not self._current and not read.done:
                read.stop.set()
                self._reads.pop(read.key, None)
        self._read_for(url, source)

    @Slot("QVariantList")
    def showLinks(self, links: list[str]) -> None:
        """Show several links with one set of choices (Smart Mode off); one link is read as usual."""
        links = [str(link) for link in links if str(link).strip()]
        if len(links) == 1:
            self.analyze(links[0])
            return
        self.owner = None
        self._current, self._links, self._link, self._scope = None, links, "", ""
        self._error = self._action = ""
        self._entries.load([], set())
        self._tick.stop()
        self.changed.emit()
        self.busyChanged.emit()
        self.statusChanged.emit()

    def _remembered_scope(self) -> str:
        answer = load_settings().get("downloads", {}).get("playlist_links", "ask")
        return "playlist" if answer == "playlist" else "video"

    def _read_for(self, url: str, source: Source) -> _Read | None:
        """The read of this link with today's sign-in: kept from before, or started now (None without tools)."""
        account = self._context.account_for(source.site)
        key = (canonical_url(source, url), int(account["id"]) if account else 0)
        self._forget_old()
        read = self._reads.get(key)
        if read is not None and not read.error:
            return read
        try:
            tools = self._context.tools()
        except RuntimeError as error:
            write_log(f"Reading a link can't start: {error}", "critical")
            return None
        streams = source.site == "youtube" and source.kind in ("playlist", "channel")
        read = _Read(key[0], source, key, streams)
        self._reads[key] = read
        self._runner.start(self._work, read, tools, _read_options(),
                           on_done=lambda outcome, r=read: self._finished(r, outcome),
                           on_error=lambda _message, r=read: self._finished(r, (None, None)))
        if self._quick_fetch is not None:
            self._quick_runner.start(quick_info, source, read.url, self._quick_fetch,
                                     on_done=lambda info, r=read: self._quick_done(r, info),
                                     on_error=lambda _message: None)
        if self._youtube_fetch is not None and page_video_id(source):
            self._quick_runner.start(read_video, source, _read_options(), self._youtube_fetch,
                                     on_done=lambda preview, r=read: self._previewed(r, preview),
                                     on_error=lambda _message: None)
        return read

    def _previewed(self, read: _Read, preview: Analysis | None) -> None:
        if preview is None or read.done:
            return
        read.preview = preview
        if read is self._current:
            self.changed.emit()
            self.busyChanged.emit()
            self.statusChanged.emit()

    def _forget_old(self) -> None:
        """Drop finished reads past their time, and the oldest beyond the limit (never the one shown)."""
        now = time.monotonic()
        done = sorted((read for read in self._reads.values() if read.done and read is not self._current),
                      key=lambda read: read.finished_at)
        for read in done:
            if now - read.finished_at > KEEP_SECONDS or len(self._reads) > KEEP_READS:
                self._reads.pop(read.key, None)

    def _work(self, read: _Read, tools: Any, options: DownloadOptions) -> tuple[Analysis | None, Failure | None]:
        """On the pool: run yt-dlp with the site's sign-in, after reading which entries are archived.
        A picture link is read by gallery-dl instead, and so is a post that yt-dlp finds no video in.

        A link that can't be read comes back as its Failure, so the panel can offer the fix it needs
        (Sign in, Update yt-dlp) rather than only its message.
        """
        context = self._context
        with self._signed_in(read.source.site, "analyze") as auth:
            read.archived = read_archive_ids(archive_path(context.download_root(options.kind), read.source,
                                                          options.profile))
            pictures = GallerySpec(read.url, read.source, context.download_root("photo"),
                                   context.cache_dir / "gallery-dl", auth, options)
            try:
                if read.source.site == "spotify":
                    try:
                        result = to_analysis(read_page(read.url))
                    except SpotifyError as error:
                        return None, error.failure
                elif photos_only(read.source, read.url):
                    result = list_pictures(pictures, tools, stop=read.stop)
                elif (listed := self._quick_list(read, options)) is not None:
                    result = listed
                elif (info := self._public(read, auth)) is not None:
                    context.details.keep(read.key, info)
                    result = parse_info(info, options)
                elif read.streams:
                    result = analyze_list(read.url, tools, context.cache_dir, auth, options, stop=read.stop,
                                          on_entry=lambda data: self._listed(read, data),
                                          on_line=lambda line: self._progress_line(read, line),
                                          limit=MIX_LIMIT if is_mix(read.source) else 0)
                else:
                    result = analyze(read.url, tools, context.cache_dir, auth, options,
                                     single=not read.source.is_collection, stop=read.stop,
                                     on_line=lambda line: self._progress_line(read, line),
                                     on_info=lambda details: context.details.keep(read.key, details))
            except AnalyzeError as error:
                site = site_by_key(read.source.site)
                if error.failure.category.key != "no_video" or site is None or not site.photos:
                    return None, error.failure
                try:
                    result = list_pictures(pictures, tools, stop=read.stop)  # a post with pictures only
                except AnalyzeError as again:
                    return None, again.failure
        return result, None

    def _public(self, read: _Read, auth: Auth | None) -> dict[str, Any] | None:
        """On the pool: a video its site serves to everyone, read without yt-dlp; None leaves it to yt-dlp."""
        return read_public(read.source, read.url, self._pages) if self._pages is not None and auth is None else None

    def _quick_list(self, read: _Read, options: DownloadOptions) -> Analysis | None:
        """On the pool: a YouTube playlist's videos straight from YouTube; None leaves the link to yt-dlp."""
        if self._youtube_fetch is None:
            return None
        return read_list(read.source, options, self._youtube_fetch, read.stop)

    @contextmanager
    def _signed_in(self, site: str, label: str) -> Iterator[Auth | None]:
        """The sign-in reading this site uses: the browser's, or the app's saved cookies, handed out
        for the read and taken back after it (`label` names the hand-out's folder)."""
        context = self._context
        account = context.account_for(site)
        auth: Auth | None = context.browser_auth(account)
        checkout = None
        if account is not None and account["method"] in VAULT_METHODS and context.vault.exists(account["id"]):
            try:
                checkout = context.vault.checkout(account["id"], context.site(site),
                                                  context.run_root / f"{label}-{int(time.time() * 1000)}")
                auth = Auth(cookies_file=str(checkout.path))
            except (SecretError, OSError, TimeoutError):
                checkout = None
        try:
            yield auth
        finally:
            if checkout is not None and account is not None:
                context.vault.checkin(account["id"], checkout)

    @staticmethod
    def _listed(read: _Read, data: dict[str, Any]) -> None:
        # On the pool: one video of a list arrived; the GUI shows it at its next tick.
        with read.lock:
            entry = entry_from(data, len(read.entries) + 1)
            if entry is not None:
                read.entries.append(entry)
            read.containers = read.containers or is_container(data)
            read.status = f"Reading the list ({count_media(len(read.entries), 'video')} so far)..."

    @staticmethod
    def _progress_line(read: _Read, line: str) -> None:
        # On the pool; yt-dlp's own lines aren't shown: a long playlist says which page it has reached.
        page = _PAGE.search(line)
        if page and not read.streams:
            read.status = f"Reading the playlist (page {page.group(1)})..."

    def _quick_done(self, read: _Read, info: QuickInfo | None) -> None:
        read.quick = info
        if read is self._current and info is not None:
            self.changed.emit()

    def _finished(self, read: _Read, outcome: tuple[Analysis | None, Failure | None]) -> None:
        result, failure = outcome
        read.finished_at = time.monotonic()
        if read.private and result is not None and read.page_info is None:
            read.error = _NOT_PRIVATE  # a list, or live: its download would need the link itself
        elif result is None:
            if read.stop.is_set():
                self._reads.pop(read.key, None)
                return
            # A reason the app knows names it; anything else is said plainly, as nothing was downloading yet.
            known = failure is not None and failure.category.key != "unknown"
            read.error = failure.category.final if failure is not None and known else _UNREADABLE
            read.error_key = failure.category.key if failure is not None else "unknown"
            action = failure.category.action if failure is not None else ""
            # The page itself is offered beside it (suggestsBrowser); Incognito uses none of the app's sign-ins.
            read.action = "" if action == "open_browser" or read.private and action == "signin" else action
        else:
            read.result = result
            self._describe(read)
        if read is self._current:
            self._show(read)

    # ── Videos a list names by link only ──────────────────────────────────

    def _describe(self, read: _Read) -> None:
        """Read the details of the list's videos it named by link only, a few at a time; the rows fill
        in as they arrive (see core.describe)."""
        result = read.result
        if result is None or result.kind != "playlist" or read.source.site == "spotify":
            return
        videos = unnamed(result.entries)
        if not videos:
            return
        try:
            tools = self._context.tools()
        except RuntimeError as error:
            write_log(f"The list's video details can't be read: {error}", "critical")
            return
        read.describing = True
        self._describe_runner.start(self._describe_work, read, videos, tools, _read_options(),
                                    on_done=lambda _none, r=read: self._described(r),
                                    on_error=lambda _message, r=read: self._described(r))

    def _describe_work(self, read: _Read, videos: list[tuple[str, str]], tools: Any,
                       options: DownloadOptions) -> None:
        """On the pool: read the videos' details with the site's sign-in."""
        with self._signed_in(read.source.site, "describe") as auth:
            describe(videos, tools, self._context.cache_dir, lambda details: self._found(read, details), auth,
                     options, read.stop)

    @staticmethod
    def _found(read: _Read, details: Details) -> None:
        # On the pool: one video's details arrived; the GUI shows them at its next tick.
        with read.lock:
            read.found.append(details)

    def _described(self, read: _Read) -> None:
        read.describing = False
        if self._apply_details(read) and read is self._current:
            self.changed.emit()

    def _apply_details(self, read: _Read) -> bool:
        """Give the read's entries the details found since the last look (on the GUI thread); True when any."""
        with read.lock:
            found, read.found = read.found, []
        result = read.result
        if not found or result is None:
            return False
        fresh = {details.id: details for details in found}
        read.described.update(fresh)
        result.entries = [with_details(entry, fresh[entry.id]) if entry.id in fresh else entry
                          for entry in result.entries]
        if read is self._current:
            self._entries.refresh(entry for entry in result.entries if entry.id in fresh)
        return True

    # ── Showing ───────────────────────────────────────────────────────────

    def _show(self, read: _Read) -> None:
        """Make this read the one Download options shows."""
        fresh = read is not self._current
        self._current = read
        self._error = self._action = ""
        self._apply_details(read)
        if read.result is not None and not read.streams:
            self._entries.load(read.result.entries, read.archived)
            self._shown = len(read.result.entries)
        else:
            if fresh:
                self._entries.start(read.archived)
                self._shown = 0
            self._show_entries(read.result.entries if read.result is not None else None)
        if read.done and not read.describing:
            self._tick.stop()
        else:
            self._tick.start()
        self.changed.emit()
        self.busyChanged.emit()
        self.statusChanged.emit()

    def _show_entries(self, final: list[Entry] | None = None) -> None:
        """Add the current list's videos read since the last look."""
        read = self._current
        if read is None:
            return
        with read.lock:
            arrived = (final if final is not None else read.entries)[self._shown:]
        if arrived:
            self._shown += len(arrived)
            self._entries.extend(arrived)

    def _show_progress(self) -> None:
        current = self._current
        if current is None:
            self._tick.stop()
            return
        if current.done:
            # Read: only the details of videos the list named by link only are still arriving.
            if self._apply_details(current):
                self.changed.emit()
            if not current.describing:
                self._tick.stop()
            return
        before = self._shown
        self._show_entries()
        if self._shown != before:
            self.changed.emit()
        self.statusChanged.emit()

    def _show_failure(self, message: str, action: str) -> None:
        self._current, self._links = None, []
        self._error, self._action = message, action
        self._entries.load([], set())
        self._tick.stop()
        self.changed.emit()
        self.busyChanged.emit()
        self.statusChanged.emit()

    @Slot(str)
    def signedIn(self, site: str) -> None:
        """A site was just signed in: read the link again when it failed for want of that sign-in."""
        current = self._current
        if current is not None and current.action == "signin" and current.source.site == site and self._link:
            for read in [read for read in self._reads.values() if read.source.site == site]:
                self._reads.pop(read.key, None)
            self.analyze(self._link, self._scope)

    @Slot()
    def cancel(self) -> None:
        """Stop reading the link shown (a finished read stays kept)."""
        current = self._current
        if current is not None and not current.done:
            current.stop.set()
            self._reads.pop(current.key, None)
            self._current = None
            self._tick.stop()
            self.changed.emit()
            self.busyChanged.emit()
            self.statusChanged.emit()

    @Slot()
    def clear(self) -> None:
        """Close what Download options show."""
        self.cancel()
        self.owner = None
        self._current, self._links, self._link, self._scope = None, [], "", ""
        self._error = self._action = ""
        self._entries.load([], set())
        self.changed.emit()
        self.busyChanged.emit()

    @Slot("QVariantMap")
    def refreshArchived(self, options: dict[str, Any]) -> None:
        """Mark entries already downloaded in the chosen format (each format has its own archive)."""
        current = self._current
        if current is None:
            return
        try:
            chosen = DownloadOptions.from_dict({**base_options(load_settings()).to_dict(), **options})
        except ValueError:
            return
        root = self._context.download_root(chosen.kind)
        current.archived = read_archive_ids(archive_path(root, current.source, chosen.profile))
        self._entries.set_archived(current.archived)

    @Slot("QVariantMap", result=dict)
    def savedCopy(self, options: dict[str, Any]) -> dict[str, Any]:
        """The file this link was saved as before, for these choices ({} for none; see QueueController.saved_copy)."""
        current, result = self._current, self._result
        if current is None or result is None or current.private or self._links:
            return {}
        try:
            chosen = DownloadOptions.from_dict({**base_options(load_settings(), str(options.get("kind"))).to_dict(), **options})
            if current.page_info is not None:  # its page may hold others, so only its ID tells
                return self._queue.saved_copy("", page_source(str(current.page_info["id"]), current.url, False), chosen, result.heights)
            return self._queue.saved_copy(canonical_url(current.source, current.url), current.source, chosen, result.heights)
        except ValueError:
            return {}  # a time being typed

    # ── Queueing ──────────────────────────────────────────────────────────

    @Slot("QVariantMap", result=bool)
    def addToQueue(self, options: dict[str, Any]) -> bool:
        """Queue the link (or the links) with the chosen options and entries; True when queued."""
        if self._links:
            queued = self._queue.addLinksWith("\n".join(self._links), options) > 0
            if queued:
                self.clear()
            return queued
        current = self._current
        result = self._result
        if current is None or result is None:
            return False
        if current.page_info is not None:
            queued = self._queue.add_page_video(current.page_info, "" if current.private else current.url, options,
                                                current.private)
            if queued:
                self.clear()
            return queued
        self._apply_details(current)
        chosen = dict(options)
        if result.kind == "photo":
            chosen["kind"] = "photo"  # every picture the link holds; the list showed the first ones
        items: list[dict[str, Any]] = []
        if result.kind == "playlist" and result.selectable:
            selected = self._entries.selected()
            if not selected:
                self.notice.emit("Choose at least one video.")
                return False
            if not self._entries.all_selected():
                chosen["items"] = items_spec(entry.index for entry in selected)
            # A video still named by its link goes without a title, which the queue reads for it.
            items = [{"id": e.id, "title": e.title if e.named else "", "index": e.index, "duration": e.duration,
                      "url": e.url, "thumbnail": e.thumbnail} for e in selected]
        if current.source.site == "spotify":
            # The songs are listed as each is found on YouTube; the picked ones travel as their positions.
            chosen["kind"] = "audio"
            items = []
        not_before = 0.0
        if result.live_status == "is_upcoming":
            chosen["wait_for_video"] = True
            if result.release_timestamp:
                not_before = live_launch_time(result.release_timestamp, time.time())
        queued = self._queue.addJob(current.url, chosen, items, result.title, _cover(result), not_before)
        if queued:
            self.clear()
        return queued

    def shutdown(self) -> None:
        for read in self._reads.values():
            read.stop.set()
        self._runner.shutdown(3000)
        self._quick_runner.shutdown(3000)
        self._describe_runner.shutdown(3000)


def _read_options() -> DownloadOptions:
    """The options a link is read with: today's download kind and network settings."""
    settings = load_settings()
    kind = "audio" if settings.get("downloads", {}).get("kind") == "audio" else "video"
    return with_network(base_options(settings, kind), settings)


def _cover(result: Analysis) -> str:
    """The list's or video's picture; a list without one shows its first video's."""
    return result.thumbnail or next((entry.thumbnail for entry in result.entries if entry.thumbnail), "")
