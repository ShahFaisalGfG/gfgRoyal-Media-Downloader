# queue_ctrl.py - the download queue: adding, running, pausing, retrying, and finishing jobs
#
# Jobs live in library.db, so the queue survives restarts and crashes. Each running job is a
# JobExecutor on the task pool; a 4 Hz timer copies its progress into the list model, totals, and
# the taskbar. The pump starts queued jobs while there is room: within the concurrency limit, the
# site's own limit, after any scheduled start time, and never two jobs sharing one archive.

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import os
import shutil
import sqlite3
import threading
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, Iterable

from PySide6.QtCore import Property, QCoreApplication, QEvent, QEventLoop, QObject, QTimer, Signal, Slot

from gfgmd.config.defaults import DownloadDefaults, FormatDefaults
from gfgmd.controllers.queue_rows import (FINISHED_ITEMS, PAUSABLE, RESUMABLE, ROLES, TROUBLED, WAITING_GROUP,
                                          collection_values, entries_by_group, entry_key, entry_row, item_controls,
                                          job_group, job_key, job_row, jobs_by_group, kind_of, record_facts,
                                          running_values, saved_picture, untitled, vault_key, vault_row, videos_at_once_values)
from gfgmd.core.archive import archive_path, read_archive_ids
from gfgmd.core.auth import Checkout
from gfgmd.core.captions import companion_files, sidecars
from gfgmd.core.command import INCOMPLETE, SESSION_ARCHIVE, VAULT_ARCHIVE, Auth, RunPaths, folder_name
from gfgmd.core.describe import Details, describe
from gfgmd.core.errors import Failure, classify
from gfgmd.core.extract import AudioExtractor, ExtractSpec
from gfgmd.core.gallery import (GalleryExecutor, GallerySpec, has_photos_pass, kind_for, merge_results, photos_only,
                                pictures_follow)
from gfgmd.core.jobs import STALL_SECONDS, ItemControls, JobExecutor, JobResult, JobSpec
from gfgmd.core.lanes import LanesExecutor, active_items
from gfgmd.core.lyrics import Fetch
from gfgmd.core.public_pages import Pages, read_public
from gfgmd.core.quick_info import Fetch as QuickFetch, QuickInfo, quick_info
from gfgmd.core.naming import (
    AUDIO_EXTENSIONS, IMAGE_EXTENSIONS, group_of, remove_empty_folders, remove_empty_scratch, remove_partials)
from gfgmd.core.options import DownloadOptions
from gfgmd.core.page_media import page_source
from gfgmd.core.progress import PHASE_DOWNLOAD, PHASE_POST, Event, Snapshot
from gfgmd.core.repeats import same_file, saved_as
from gfgmd.core.runner import Runner, run_to_completion
from gfgmd.core.schedule import limit_at, next_queue_start, per_job_limit
from gfgmd.core.secret_store import SecretError, wipe
from gfgmd.core.secure_dns import proxy_for
from gfgmd.core.spotify import SpotifyExecutor
from gfgmd.core.sources import (VIDEO_ID, Source, as_link, canonical_url, is_mix, playlist_link, single_video,
                                 source_from_url, video_link, watch_link)
from gfgmd.core.store import ACTIVE_STATES, PAGE_ORIGIN, PRIVATE_ORIGIN, trouble_text
from gfgmd.models.list_model import DictListModel
from gfgmd.services import power
from gfgmd.services.context import VAULT_METHODS, AppContext
from gfgmd.services.notifier import Notifier
from gfgmd.services.recycle import failure_notice, recycle_saved
from gfgmd.services.taskbar import INDETERMINATE, NORMAL, PAUSED, TaskbarProgress
from gfgmd.services.tasks import TaskRunner, unnamed_errors
from gfgmd.services.thumbnails import cache_file
from gfgmd.services.tool_manager import ToolManager
from gfgmd.services.vault_sealer import SealBatch, VaultSealer, staged_beside, staging_root
from gfgmd.system import SYSTEM_NAME, TRASH
from gfgmd.utils import paths
from gfgmd.utils.format import count_media, format_bytes
from gfgmd.utils.helpers import DOT, replace_text
from gfgmd.utils.logging import write_log
from gfgmd.utils.settings import load_settings, save_settings

POLL_MS = 250
TICK_MS = 15_000
# How long a download's end waits to be recorded again after the library couldn't be written, and how
# often the user hears why.
RECORD_AGAIN_MS = 10_000
TROUBLE_AGAIN_S = 300.0
# Playlists with up to this many videos open in the list; longer ones start closed.
OPEN_UP_TO = 50
# The most videos of one list waiting to go first (see firstEntry); the oldest ask drops off.
MAX_FIRST = 20
_WAITING = ("queued", "scheduled", "waiting_live")
_LIVE_STATES = ("running", "retry_wait")
_CLEARABLE = ("done", "cancelled")
# What the Extract audio dialog chooses, over the audio preferences.
EXTRACT_CHOICES = ("audio_format", "audio_quality", "cover", "lyrics", "lyrics_online", "embed_thumbnail",
                   "embed_metadata", "embed_chapters")
# Unfinished files a stopped download reported, kept in its scratch folder so Cancel and Remove can
# delete them after a pause or a restart, when no download is running to report them.
PARTIALS_FILE = "partials.json"
# All that the library and the notifications say of a video downloaded from an Incognito page.
PRIVATE_TITLE = "Private download"
# What the notifications call a download for a gfgLock vault: only the list names it, once the vault is unlocked.
VAULT_TITLE = "Vault download"


# How strongly each reason stops a running download: a later, weaker one (Pause all or the app quitting
# after Remove) doesn't replace it.
_STOP_RANK = {"restart": 0, "shutdown": 1, "pause_all": 2, "pause": 2, "remove": 3, "remove_files": 4}


@dataclass
class _Running:
    """A job on the pool: its executor once built, why it is being stopped, and its saved files."""

    job_id: int
    archive: str
    site: str  # "" for an audio extraction, which no site limits
    live: bool
    root: str = ""  # the download folder it saves into
    executor: JobExecutor | LanesExecutor | AudioExtractor | GalleryExecutor | SpotifyExecutor | None = None
    stop_reason: str = ""
    files: list[tuple[dict[str, Any], str]] = field(default_factory=list)
    # What the download told of its videos and the library doesn't have yet.
    updates: list[Any] = field(default_factory=list)
    # The sign-in and options the download runs with, for reading the details of the videos its list
    # names by link only (core.describe): the ones asked for, the ones found and not stored yet, and
    # the event that stops the reading when the download ends.
    auth: Auth | None = None
    options: DownloadOptions | None = None
    described_ids: set[str] = field(default_factory=set)
    described: list[Details] = field(default_factory=list)
    describe_stop: threading.Event = field(default_factory=threading.Event)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def recorded(self, count: int) -> None:
        """The library has the first `count` files."""
        with self.lock:
            del self.files[:count]

    def stop(self, reason: str) -> None:
        if _STOP_RANK.get(reason, 0) >= _STOP_RANK.get(self.stop_reason, -1):
            self.stop_reason = reason
        if self.executor is not None:
            self.executor.stop()


def _split_links(text: str) -> list[str]:
    """The links in text: one per word, line, or comma, each with https:// in front when typed bare."""
    return [as_link(word) for word in text.replace(",", "\n").split() if word.strip()]


def _auto_kind(link: str) -> str:
    """What "Save as: Auto" saves from a link; a link that can't be read goes with the videos, whose
    queueing reports why."""
    try:
        return kind_for(source_from_url(link), link)
    except ValueError:
        return "video"


def base_options(settings: dict[str, Any], kind: str = "video") -> DownloadOptions:
    """Preferences' Video or Audio defaults as download options: what Smart Mode downloads with, and
    what Download options start from. Audio has its own "Save in the file" choices."""
    formats = settings.get("formats", {})
    downloads = settings.get("downloads", {})
    audio = kind == "audio"
    container = formats.get("container", "mp4")
    langs = [code for code in formats.get("audio_langs", []) if isinstance(code, str)]
    # Extra audio tracks need languages and an MP4 or MKV file; otherwise the original track alone.
    tracks = formats.get("audio_tracks", "original")
    if tracks != "original" and (not langs or container not in ("mp4", "mkv")):
        tracks, langs = "original", []
    return DownloadOptions.from_dict({
        "kind": "audio" if audio else "video",
        "max_height": formats.get("max_height", 0),
        "container": container,
        "codec_profile": formats.get("codec_profile", "balanced"),
        "audio_tracks": tracks,
        "audio_langs": langs,
        "audio_format": formats.get("audio_format", "mp3"),
        "audio_quality": formats.get("audio_quality", FormatDefaults.DEFAULT_AUDIO_QUALITY),
        "cover": formats.get("cover", "square"),
        "subtitles": formats.get("subtitles", "none"),
        "subtitle_format": formats.get("subtitle_format", "srt"),
        "lyrics": formats.get("lyrics", True),
        "lyrics_online": formats.get("lyrics_online", True),
        "subtitle_langs": formats.get("subtitle_langs", "en.*"),
        "auto_subtitles": formats.get("auto_subtitles", False),
        "embed_thumbnail": formats.get("audio_embed_cover" if audio else "embed_thumbnail", True),
        "embed_metadata": formats.get("audio_embed_metadata" if audio else "embed_metadata", True),
        "embed_chapters": formats.get("audio_embed_chapters" if audio else "embed_chapters", True),
        "split_chapters": formats.get("audio_split_chapters" if audio else "split_chapters", False),
        "exact_cut": formats.get("exact_cut", False),
        "save_photos": downloads.get("save_photos", True),
        "sponsorblock": formats.get("sponsorblock", "off"),
        "sponsorblock_categories": formats.get("sponsorblock_categories", ["sponsor"]),
        "filename_style": downloads.get("filename_style", "title-quality"),
        "vault": downloads.get("vault", ""),
        "vault_pin": downloads.get("vault_pin", ""),
    })


def with_network(options: DownloadOptions, settings: dict[str, Any]) -> DownloadOptions:
    """These options with the proxy, DNS, and IPv4 choices of Preferences > Network, which reading a link
    and checking a subscription use as downloads do."""
    network = settings.get("network", {})
    return options.with_changes(proxy=proxy_for(network), force_ipv4=bool(network.get("force_ipv4", False)))


def saved_extras(path: Path, kind: str, info: dict[str, Any]) -> tuple[bool, bool]:
    """Whether a saved file came with subtitles (a video: yt-dlp fetched some, kept beside it or put
    inside) and with lyrics (a song: the lyrics step found some, or a .lrc file is beside it)."""
    if kind == "video":
        beside = any(entry.suffix.lower() != ".lrc" for entry in sidecars(path))
        return bool(info.get("requested_subtitles")) or beside, False
    if kind == "audio":
        return False, bool(info.get("_lyrics")) or path.with_suffix(".lrc").is_file()
    return False, False


def short_side(height: Any, width: Any) -> int:
    """A video's quality as people name it: its shorter side, so a portrait Short is 1080p, not 1920p."""
    sides = [side for side in (height, width) if isinstance(side, int) and not isinstance(side, bool) and side > 0]
    return min(sides) if sides else 0


def is_private(job: dict[str, Any]) -> bool:
    """True for a download from an Incognito page, which leaves no title, link, or session behind."""
    return job["origin"] == PRIVATE_ORIGIN


def vault_of(job: dict[str, Any]) -> str:
    """The vault a job's files are sealed into ("" for a download kept in the download folders)."""
    try:
        return str(json.loads(job["options_json"]).get("vault") or "")
    except (ValueError, TypeError, AttributeError):
        return ""


def is_unnamed(job: dict[str, Any]) -> bool:
    """True for a download the notifications and the log don't name: a private one, or one for a vault."""
    return is_private(job) or bool(vault_of(job))


def _wipe_folder(folder: Path) -> None:
    """Overwrite a folder's files, then remove it (cookies and private downloads' notes); raises OSError."""
    for item in folder.rglob("*"):
        if item.is_file() and not item.is_symlink():
            wipe(item)
    shutil.rmtree(folder)


def source_of(job: dict[str, Any]) -> Source:
    """The Source a stored job was classified as."""
    return Source(job["source_kind"], job["source_id"], job["site"], job["tab"])


class QueueController(QObject):
    """The download queue for QML."""

    changed = Signal()
    # The queue finished with Quit chosen for when it is done; the app quits (see app.py).
    quitRequested = Signal()
    busyChanged = Signal()
    notice = Signal(str)
    # A finished file, for the library (history id, path).
    fileSaved = Signal(int, str)
    # Library records went with files moved to the Recycle Bin.
    filesRemoved = Signal()
    # The queue finished with an action chosen: QML shows a countdown before it happens.
    whenDoneCountdown = Signal(str)
    # A job needs the user to sign in to a site (site key).
    signInNeeded = Signal(str)
    # Links to a video inside a playlist wait for "this video or the whole playlist?" (how many wait);
    # QML asks and answers with answerPlaylist.
    playlistQuestion = Signal(int)
    # How many links were downloaded before with the same choices, and wait for answerRepeats.
    repeatQuestion = Signal(int)
    # Smart Mode is off and links came from outside the link box: QML shows them in Download options
    # (the links, and "video" or "audio").
    optionsRequested = Signal(list, str)
    # A setting was saved here (the remembered "video or playlist" answer), for Preferences to show.
    settingsSaved = Signal()
    # A vault locked, so its downloads left the list: what was kept for showing them goes.
    vaultsHidden = Signal()
    # The question's video or playlist details arrived (heldVideo, heldPlaylist).
    heldChanged = Signal()
    # From the vault sealer's thread to the GUI thread: a message, its batch, and whether all of it went in.
    _vaultReport = Signal(str, object, bool)
    # From whichever thread met it to the GUI thread: why the library couldn't be read or written.
    _libraryTrouble = Signal(str)

    def __init__(self, context: AppContext, tools: ToolManager, notifier: Notifier,
                 parent: QObject | None = None, runner: Runner = run_to_completion,
                 lyrics_fetch: Fetch | None = None, stall_seconds: float = STALL_SECONDS,
                 release_player: Callable[[list[str]], None] | None = None,
                 quick_fetch: QuickFetch | None = None, pages: Pages | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._tools = tools
        self._notifier = notifier
        self._program_runner = runner
        # The built-in players' release (PlayerController.release_files); see release_files.
        self._release_player = release_player or (lambda _paths: None)
        # The app reads YouTube's oEmbed page for the question's titles and thumbnails; tests leave
        # it out, so they never reach YouTube.
        self._quick_fetch = quick_fetch
        # The pages some sites serve to everyone, where yt-dlp needs an account (tests pass a stand-in).
        self._pages = pages
        self._quick_runner = TaskRunner(2, self)
        # The details of waiting videos a list names by link only, one download's at a time.
        self._describe_runner = TaskRunner(1, self)
        # The title and thumbnail of the first waiting link's video and of its playlist.
        self._held_video: dict[str, str] = {}
        self._held_playlist: dict[str, str] = {}
        # The app passes lyrics.fetch_json; tests leave it out, so they never reach LRCLIB.
        self._lyrics_fetch = lyrics_fetch
        # How long a video may download without moving before it is set aside (see JobExecutor).
        self._stall_seconds = stall_seconds
        self._model = DictListModel(ROLES, "rowKey", self)
        self._runner = TaskRunner(DownloadDefaults.MAX_CONCURRENT + 2, self)
        self._running: dict[int, _Running] = {}
        # The download tools are on their way (wait_for_tools), so nothing starts yet.
        self._tools_coming = False
        self._snapshots: dict[int, Snapshot] = {}
        # Each download's newest saved file (for its Play button), read from the library once per job.
        self._last_files: dict[int, str] = {}
        # The finished downloads left out of the list, as the Library's Trash has their files.
        self._trashed: set[int] = set()
        # Downloads bound for a gfgLock vault are sealed on a worker thread; its messages arrive here.
        self._vault_sealer = VaultSealer(self._vaultReport.emit)
        # Library files on their way into a vault: their record's id, by path.
        self._moving: dict[str, int] = {}
        self._vaultReport.connect(self._sealed)
        self._trouble_told: dict[str, float] = {}
        self._libraryTrouble.connect(self._tell_trouble)
        context.store.on_trouble = lambda error: self._libraryTrouble.emit(trouble_text(error))
        # Each such download's batches still being sealed, and the downloads with files that couldn't be.
        self._sealing: Counter[int] = Counter()
        self._unsealed: set[int] = set()
        # The vaults' names and which are unlocked here, as VaultController has them (set_vaults); the list's
        # downloads for each vault, how many of a vault's are in it already, and how far each download got.
        self._vault_names: dict[str, str] = {}
        self._open_vaults: frozenset[str] = frozenset()
        self._in_vaults: dict[str, list[dict[str, Any]]] = {}
        self._vault_saved: Counter[str] = Counter()
        self._furthest: dict[int, float] = {}
        self._shown_jobs = 0
        # Those files' library records, for a finished download's facts: (path, record or None).
        self._last_records: dict[int, tuple[str, dict[str, Any] | None]] = {}
        # The details of videos found on the Browser page, by download: in memory only, as they hold the
        # page's session. A private one's title is here too.
        self._page_videos: dict[int, dict[str, Any]] = {}
        # Whether each playlist's videos show under it (this session), and which videos each running
        # playlist is on (several with Videos at once).
        self._expanded: dict[int, bool] = {}
        self._current: dict[int, tuple[str, ...]] = {}
        # Each running playlist's current videos' places in the list, by video ID.
        self._numbers: dict[int, dict[str, int]] = {}
        # What was asked of single videos of each list (see firstEntry, retryEntry), read by its runs on
        # their threads: the videos to download first (latest asked first), those to try again (handed
        # over once), and every video asked for, which a list that ends without it is queued again for.
        self._asked_lock = threading.Lock()
        self._first: dict[int, list[str]] = {}
        self._retried: dict[int, set[str]] = {}
        self._asked: dict[int, set[str]] = {}
        # How many links the latest add queued (not counting ones already in the list).
        self._added_last = 0
        # Links to a video inside a playlist, with their choices, waiting for answerPlaylist.
        self._held: list[tuple[str, DownloadOptions]] = []
        # The links whose file is there already, with what they need to be downloaded again, and that file.
        self._repeats: list[tuple[str, Source, DownloadOptions, dict[str, Any]]] = []
        self._paused = False
        self._hold_until = 0.0
        self._applied_limit = 0
        self._when_done = "nothing"
        self._worked = False
        self._speed = 0.0
        self._summary = ""
        # While an action runs on several downloads, the list refreshes once at the end and the
        # Recycle Bin notice counts them all (see _batch).
        self._batching = False
        self._batch_changed = False
        self._batch_recycled = 0
        self._taskbar = TaskbarProgress()
        self._awake = False
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._refresh_running)
        self._tick = QTimer(self)
        self._tick.setInterval(TICK_MS)
        self._tick.timeout.connect(self._on_tick)
        self._drop_private_left()
        self._drop_sealed_left()
        self._finish_moves()
        recovered = context.store.recover()
        if recovered:
            write_log(f"Resuming {len(recovered)} download(s) interrupted last time", "general")
        self._clear_run_folder()
        # Also here, not only on closing: a crash or a power cut skips the clean-up there.
        self._clear_last_session()
        self._apply_schedule_settings()
        self._sync_model()
        self._tick.start()
        # Downloads stopped when the app last closed go on as soon as the window is up, not at the first tick.
        QTimer.singleShot(0, self, self._on_tick)

    # ── Properties ────────────────────────────────────────────────────────

    @Property(QObject, constant=True)
    def model(self) -> DictListModel:
        return self._model

    @Property(list, constant=True)
    def videosAtOnceChoices(self) -> list[dict[str, Any]]:
        """Videos at once for a list, as Download options and a download's menu offer it."""
        return [{"label": "One at a time" if count == 1 else f"{count} at once", "code": count}
                for count in range(1, DownloadDefaults.MAX_VIDEOS_AT_ONCE + 1)]

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        """True while downloads run (the updater waits for them)."""
        return bool(self._running)

    @Property(int, notify=changed)
    def runningCount(self) -> int:
        return len(self._running)

    @Property(int, notify=changed)
    def jobCount(self) -> int:
        """How many downloads the list shows (not counting a playlist's videos under it, nor a locked vault's)."""
        return self._shown_jobs

    @Property(int, notify=changed)
    def waitingCount(self) -> int:
        """Downloads waiting for their turn or their start time."""
        return len(self._context.store.jobs(_WAITING))

    @Property(int, notify=changed)
    def finishedCount(self) -> int:
        """Downloads Clear finished would remove."""
        return len(self._context.store.jobs(_CLEARABLE))

    @Property(bool, notify=changed)
    def paused(self) -> bool:
        return self._paused

    @Property(str, notify=changed)
    def speedText(self) -> str:
        return f"{format_bytes(int(self._speed))}/s" if self._speed > 0 else ""

    @Property(str, notify=changed)
    def holdText(self) -> str:
        """When the queue starts, while a start time holds it back."""
        if self._hold_until > time.time():
            return datetime.fromtimestamp(self._hold_until).strftime("%H:%M")
        return ""

    @Property(str, notify=changed)
    def summary(self) -> str:
        """The latest finished download's one-line result."""
        return self._summary

    @Property(str, notify=changed)
    def whenDone(self) -> str:
        return self._when_done

    @Property(str, notify=changed)
    def lastFolder(self) -> str:
        """The download root, for Open folder."""
        return str(self._context.download_root())

    # ── Adding ────────────────────────────────────────────────────────────

    @Slot(str, str, result=int)
    @Slot(str, str, str, result=int)
    def addLinks(self, text: str, kind: str, scope: str = "") -> int:
        """Queue every link in text (one per line) with the Video or Audio defaults from Preferences;
        returns how many are now in the list or waiting for the "video or playlist" question.

        `scope` answers that question for links to a video inside a playlist ("video" or "playlist");
        without it the remembered answer applies, or the links wait while QML asks (playlistQuestion).
        `kind` is "Save as": "auto" picks each link's kind (kind_for), "photo" saves a post's pictures.
        """
        if kind == "auto":
            by_kind: dict[str, list[str]] = {}
            for link in _split_links(text):
                by_kind.setdefault(_auto_kind(link), []).append(link)
            return sum(self.addLinks("\n".join(links), chosen, scope) for chosen, links in by_kind.items())
        try:
            options = base_options(load_settings(), kind)
            if kind == "photo":
                options = options.with_changes(kind="photo")
        except ValueError as error:
            write_log(f"The {kind} defaults can't be used: {error}", "critical")
            self.notice.emit("A choice in Preferences can't be used any more. Open Preferences and choose again.")
            return 0
        return self._queue_links(text, options, scope)

    @Slot(str, str, result=int)
    def receiveLinks(self, text: str, kind: str) -> int:
        """Links from outside the link box (the browser extension, the tray, drag and drop, the copied-link
        offer, a second launch): with Smart Mode on they download at once; off, QML opens Download
        options for them (optionsRequested) and nothing is queued yet."""
        if load_settings().get("downloads", {}).get("smart_mode", True):
            return self.addLinks(text, kind)
        links = [as_link(word) for word in text.replace(",", "\n").split() if word.strip()]
        if links:
            self.optionsRequested.emit(links, "audio" if kind == "audio" else "video")
        return len(links)

    @Slot(str, bool)
    def answerPlaylist(self, scope: str, remember: bool) -> None:
        """The answer to "video or playlist" for the links waiting on it: "video", "playlist", or "" to drop them.
        Remembering it saves the answer, so later such links don't ask (Preferences > Downloads changes it)."""
        held, self._held = self._held, []
        self._held_video, self._held_playlist = {}, {}
        self.heldChanged.emit()
        if scope not in ("video", "playlist"):
            return
        if remember:
            settings = load_settings()
            settings.setdefault("downloads", {})["playlist_links"] = scope
            if save_settings(settings):
                self.settingsSaved.emit()
            else:
                write_log("The answer for links to a video in a playlist couldn't be saved", "critical")
        for link, options in held:
            self._queue_links(link, options, scope)

    @Property(dict, notify=heldChanged)
    def heldVideo(self) -> dict[str, str]:
        """The first waiting link's video ({title, uploader, thumbnail}; empty until YouTube answers)."""
        return dict(self._held_video)

    @Property(dict, notify=heldChanged)
    def heldPlaylist(self) -> dict[str, str]:
        """The playlist that video was opened in ({title, uploader, thumbnail}; empty until known)."""
        return dict(self._held_playlist)

    def _read_held(self, link: str) -> None:
        """Fetch the titles and thumbnails the question shows for a waiting link (YouTube only)."""
        self._held_video, self._held_playlist = {}, {}
        self.heldChanged.emit()
        if self._quick_fetch is None:
            return
        try:
            source = source_from_url(link)
            video = (single_video(source), video_link(source, link))
            playlist = (Source("playlist", source.source_id), playlist_link(source))
        except ValueError:
            return
        for target, (item, url) in (("video", video), ("playlist", playlist)):
            self._quick_runner.start(quick_info, item, url, self._quick_fetch,
                                     on_done=lambda info, t=target, l=link: self._held_read(t, l, info),
                                     on_error=lambda _message: None)

    def _held_read(self, target: str, link: str, info: QuickInfo | None) -> None:
        # A detail for a link no longer waiting (answered, or another question since) is dropped.
        if info is None or not self._held or self._held[0][0] != link:
            return
        details = {"title": info.title, "uploader": info.uploader, "thumbnail": info.thumbnail}
        if target == "video":
            self._held_video = details
        else:
            self._held_playlist = details
        self.heldChanged.emit()

    def _playlist_answer(self) -> str:
        """The remembered answer for a video inside a playlist, "" when the app asks each time."""
        answer = load_settings().get("downloads", {}).get("playlist_links", "ask")
        return answer if answer in ("video", "playlist") else ""

    def _queue_links(self, text: str, options: DownloadOptions, scope: str = "") -> int:
        """Queue every link in text with these choices; returns how many are now in the list or wait
        for the "video or playlist" answer (see addLinks)."""
        links = _split_links(text)
        scope = scope or self._playlist_answer()
        asking = bool(self._held)  # a question is already open; new links join it
        added, listed, held, problems = 0, 0, 0, []
        repeats, other = [], ""
        for link in links:
            try:
                source = source_from_url(link)
            except ValueError as error:
                problems.append(str(error))
                continue
            if source.video_id and scope != "playlist":
                if scope != "video":
                    self._held.append((link, options))
                    held += 1
                    continue
                source, link = single_video(source), video_link(source, link)
            url = canonical_url(source, link)
            if self._listed(url, options):
                listed += 1
                continue
            copy = {} if options.ignore_archive else self.saved_copy(url, source, options)
            if copy.get("same"):
                repeats.append((url, source, options, copy))
                continue
            other = copy.get("text", "")
            self._add(url, source, options)
            added += 1
        if problems and len(problems) == len(links) and not any("://" in link for link in links):
            self.notice.emit("The copied text isn't a link. Copy the link from your browser's address bar.")
        elif problems:
            self.notice.emit(f"This link couldn't be added. {problems[0]}" if len(problems) == 1
                             else f"{len(problems)} links couldn't be added. {problems[0]}")
        elif listed:
            self.notice.emit("Already in the list with the same choices." if listed == 1
                             else f"{listed} links are already in the list with the same choices.")
        elif other and len(links) == 1:
            self.notice.emit(f"{other}. Downloading it again with the new choices.")
        self._added_last = added
        if added:
            self._after_change()
        if held:
            if not asking:
                self._read_held(self._held[0][0])
            self.playlistQuestion.emit(len(self._held))
        if repeats:
            self._repeats += repeats
            self.heldChanged.emit()
            self.repeatQuestion.emit(len(self._repeats))
        return added + listed + held + len(repeats)

    def saved_copy(self, url: str, source: Source, options: DownloadOptions,
                   offered: Iterable[int] = ()) -> dict[str, Any]:
        """The file one video or song was saved as before and is still there, {} when there is none.

        "same" tells whether these choices would give that file again (see core/repeats.py); `offered` are
        the qualities the link has, when they are known.
        """
        if source.is_collection and source.kind != "generic" or options.kind == "photo":
            return {}
        records = self._context.store.history_of_video(source.site, [source.source_id], url)
        if source.is_collection and len({record["video_id"] for record in records}) > 1:
            return {}  # a page with several videos, not one
        found: dict[str, Any] = {}
        for record in records:
            if record["kind"] == "photo" or not os.path.isfile(record["filepath"]):
                continue
            job = self._context.store.job(record["job_id"]) if record["job_id"] else None
            made_with = DownloadOptions.from_dict(json.loads(job["options_json"])) if job else None
            same = same_file(record, options, made_with, offered)
            if same or not found:
                found = {"same": same, "text": "Already downloaded" + ("" if same else f" {saved_as(record)}"),
                         "path": record["filepath"], "title": record["title"], "kind": record["kind"],
                         "thumbnail": record["thumbnail"] or saved_picture(record),
                         "facts": DOT.join(fact["text"] for fact in record_facts(record))}
            if same:
                break
        return found

    @Property(dict, notify=heldChanged)
    def repeated(self) -> dict[str, Any]:
        """The file of the first link that waits for answerRepeats (see saved_copy)."""
        return dict(self._repeats[0][3]) if self._repeats else {}

    @Slot(bool)
    def answerRepeats(self, again: bool) -> None:
        """Download the links whose files are there already once more, or leave them."""
        repeats, self._repeats = self._repeats, []
        self.heldChanged.emit()
        if again and repeats:
            for url, source, options, _copy in repeats:
                self._add(url, source, options.with_changes(ignore_archive=True))
            self._after_change()

    def _listed(self, url: str, options: DownloadOptions) -> bool:
        """True when this link waits or downloads already with the same choices."""
        for job in self._context.store.jobs(ACTIVE_STATES):
            # A subscription's uploads carry its link but are not that whole channel or playlist.
            if job["url"] == url and not job["input_path"] and not job["batch"]:
                if options.same_choices(DownloadOptions.from_dict(json.loads(job["options_json"]))):
                    return True
        return False

    @Slot(str, "QVariantMap", result=int)
    def addLinksWith(self, text: str, options: dict[str, Any]) -> int:
        """Queue several links with the choices Download options made for all of them (Smart Mode off);
        returns how many are now in the list or wait for the "video or playlist" answer."""
        try:
            chosen = DownloadOptions.from_dict({**base_options(load_settings(), str(options.get("kind"))).to_dict(),
                                                **options})
        except ValueError as error:
            self.notice.emit(str(error))
            return 0
        return self._queue_links(text, chosen)

    @Slot(str, "QVariantMap", "QVariantList", str, str, float, result=bool)
    def addJob(self, url: str, options: dict[str, Any], items: list[dict[str, Any]], title: str, thumbnail: str,
               not_before: float) -> bool:
        """Queue one analyzed link with its chosen options and items (from Download options)."""
        try:
            source = source_from_url(url)
            download_options = DownloadOptions.from_dict(
                {**base_options(load_settings(), str(options.get("kind"))).to_dict(), **options})
        except ValueError as error:
            self.notice.emit(str(error))
            return False
        link = canonical_url(source, url)
        if not items and self._listed(link, download_options):
            self.notice.emit("Already in the list with the same choices.")
            return True
        batch = bool(items) and is_mix(source) and all(VIDEO_ID.fullmatch(str(item.get("id") or "")) for item in items)
        if batch:
            # YouTube makes a mix up anew at each read, so the videos picked go by their links, not their places.
            items = [{**item, "index": number, "url": watch_link(str(item["id"]), url)}
                     for number, item in enumerate(items, start=1)]
            download_options = download_options.with_changes(items="")
        self._add(link, source, download_options, items, title, thumbnail, not_before,
                  folder=folder_name(title or "Mix") if batch else "", batch=batch)
        self._after_change()
        return True

    def add_page_video(self, info: dict[str, Any], page: str, options: dict[str, Any], private: bool = False) -> bool:
        """Queue a video found on the Browser page, to download from its details there; `page` is the
        page's link. An earlier download of it that needs the page again goes on instead."""
        try:
            chosen = DownloadOptions.from_dict(
                {**base_options(load_settings(), str(options.get("kind"))).to_dict(), **options})
        except ValueError as error:
            self.notice.emit(str(error))
            return False
        if private:
            chosen = replace(chosen, lyrics_online=False)  # the search would send the title to LRCLIB
        source = page_source(str(info["id"]), page, private)
        known = None if private else self._same_page_video(source, chosen)
        if known is not None and (known["id"] in self._running or known["id"] in self._page_videos
                                  and known["state"] in ACTIVE_STATES):
            self.notice.emit("Already in the list with the same choices.")
            return True
        if known is not None:
            self._page_videos[known["id"]] = info
            self.retry(known["id"])
            return True
        title, thumbnail = str(info.get("title") or ""), str(info.get("thumbnail") or "")
        job_id = self._add("" if private else page, source, chosen, title=PRIVATE_TITLE if private else title,
                           thumbnail="" if private else thumbnail,
                           origin=PRIVATE_ORIGIN if private else PAGE_ORIGIN)
        self._page_videos[job_id] = info
        self._after_change()
        return True

    def _same_page_video(self, source: Source, options: DownloadOptions) -> dict[str, Any] | None:
        """The unfinished download of this page's video with the same choices."""
        for job in self._context.store.jobs():
            if job["origin"] == PAGE_ORIGIN and job["source_id"] == source.source_id and job["state"] != "done":
                if options.same_choices(DownloadOptions.from_dict(json.loads(job["options_json"]))):
                    return job
        return None

    def add_subscription_items(self, entries: list[dict[str, Any]], source: Source, options: DownloadOptions,
                               subscription_id: int, account_id: int | None, not_before: float = 0.0,
                               title: str = "", url: str = "", folder: str = "") -> int:
        """Queue new uploads found by a subscription check (archived and filed under the subscription).

        `entries` hold each upload's id, title, url, and thumbnail. Several regular uploads become one
        download, titled `title`, whose videos list under it; one upload, or a premiere waiting for its
        start time (`not_before`), is a download of its own. `folder` names the folder outright (a
        playlist's uploads, one link each, carry no playlist name).
        """
        entries = [entry for entry in entries if str(entry.get("url") or "").startswith("https://")]
        if not entries:
            return 0
        state = "waiting_live" if not_before else ""
        if len(entries) == 1 or not_before:
            for entry in entries:
                # Filed under the subscription's link, so its archive and folders are the channel's.
                self._add(str(entry["url"]), source, options, title=str(entry.get("title") or ""),
                          thumbnail=str(entry.get("thumbnail") or ""), not_before=not_before,
                          subscription_id=subscription_id, account_id=account_id, state=state, folder=folder)
        else:
            items = [{"id": str(entry.get("id") or ""), "title": str(entry.get("title") or ""), "index": number,
                      "duration": entry.get("duration") or 0, "url": str(entry["url"]),
                      "thumbnail": str(entry.get("thumbnail") or "")} for number, entry in enumerate(entries, start=1)]
            name = f"{title or 'New uploads'}: {count_media(len(items), options.kind)}"
            self._add(url or str(entries[0]["url"]), source, options, items, name, items[0]["thumbnail"],
                      subscription_id=subscription_id, account_id=account_id, folder=folder, batch=True)
        self._after_change()
        return len(entries)

    def _add(self, url: str, source: Source, options: DownloadOptions, items: list[dict[str, Any]] | None = None,
             title: str = "", thumbnail: str = "", not_before: float = 0.0, subscription_id: int | None = None,
             account_id: int | None = None, state: str = "", input_path: str = "", folder: str = "",
             batch: bool = False, origin: str = "") -> int:
        if origin:
            pass  # a page's video is the video itself, whatever its site's links hold
        elif options.kind != "photo" and photos_only(source, url):
            options = options.with_changes(kind="photo")  # a picture site's link saves pictures, whatever was chosen
        elif source.site == "spotify" and options.kind != "audio":
            # Spotify's links are songs: the Audio defaults, whatever was chosen (the network choices kept).
            settings = load_settings()
            options = with_network(base_options(settings, "audio"), settings).with_changes(items=options.items)
        # A vault-bound download is saved in the private staging folder, never in Videos or Music.
        root = str(staging_root(options.kind) if options.vault else self._context.download_root(options.kind))
        job_id = self._context.store.add_job(
            url, source.kind, source.source_id, source.site, options.to_dict(), root, source.tab, title, thumbnail,
            items, account_id, subscription_id, state or ("scheduled" if not_before > time.time() else "queued"),
            not_before, input_path, folder, batch, origin)
        # A removed job's id can be given out again: nothing of the old job may carry over.
        self._clear_scratch(job_id)
        if options.vault:  # Download options showed them; the vault's card keeps its own in memory
            self._forget_pictures(job_id, thumbnail)
        return job_id

    @Slot(int, "QVariantMap")
    def extractJobAudio(self, job_id: int, choices: dict[str, Any]) -> None:
        """Extract the audio of every video a download saved, with the Extract audio dialog's choices."""
        videos = [record for record in self._records_of([job_id]) if record["kind"] == "video"]
        self._extract(videos, choices)

    @Slot("QVariantList", result="QVariantList")
    def savedIds(self, job_ids: list[int]) -> list[int]:
        """The library records of everything these downloads saved."""
        return [int(record["id"]) for record in self._records_of(job_ids)]

    def _records_of(self, job_ids: list[int]) -> list[dict[str, Any]]:
        """The library records of what these downloads saved; for one that found its video downloaded before, that file's."""
        found: dict[int, dict[str, Any]] = {}
        for job_id in map(int, job_ids):
            records = self._context.store.history_for_job(job_id)
            job = self._context.store.job(job_id) if not records else None
            if job is not None and job["state"] == "done" and not job["files_done"]:
                # The file its row plays, as found when it was asked for.
                existing = self._last_record(job_id, self._last_files.get(job_id, "")) or self._existing_file(job, [])
                records = [existing] if existing is not None else []
            found.update({int(record["id"]): record for record in records})
        return list(found.values())

    @Slot("QVariantList", "QVariantMap")
    def extractAudio(self, history_ids: list[int], choices: dict[str, Any]) -> None:
        """Extract the audio of library videos (songs among them are left out), with the dialog's choices."""
        records = [self._context.store.history_record(int(history_id)) for history_id in history_ids]
        videos = [record for record in records if record is not None and record["kind"] == "video"]
        if records and not videos:
            self.notice.emit("Only videos have audio to extract; these are songs already.")
            return
        self._extract(videos, choices)

    def _extract(self, records: list[dict[str, Any]], choices: dict[str, Any]) -> None:
        """Queue an audio extraction for each video file still there (one at a time per file).

        `choices` (format, bitrate, cover, tags, chapters, lyrics) go over the audio preferences;
        anything else in it is ignored.
        """
        present = [record for record in records if os.path.isfile(record["filepath"])]
        if not present:
            self.notice.emit("The video file is no longer there, so its audio can't be extracted.")
            return
        busy = {job["input_path"] for job in self._context.store.jobs(ACTIVE_STATES) if job["input_path"]}
        fresh = [record for record in present if record["filepath"] not in busy]
        if not fresh:
            self.notice.emit("Its audio is already being extracted.")
            return
        picked = {key: value for key, value in choices.items() if key in EXTRACT_CHOICES}
        try:
            options = DownloadOptions.from_dict({**base_options(load_settings()).to_dict(), **picked, "kind": "audio"})
        except ValueError as error:
            write_log(f"Audio choices can't be used: {error}", "critical")
            self.notice.emit("One of these audio choices isn't available. Pick another and try again.")
            return
        for record in fresh:
            path = record["filepath"]
            item_id = record["video_id"] or hashlib.sha256(path.encode("utf-8")).hexdigest()[:16]
            self._add(record["url"], Source("video", item_id, record["site"] or "generic"), options,
                      title=record["title"] or Path(path).stem, thumbnail=record["thumbnail"], input_path=path)
        songs = "The song appears" if len(fresh) == 1 else "The songs appear"
        self.notice.emit(f"Extracting the audio of {count_media(len(fresh), 'video')}. {songs} in Downloads and "
                         "the Library.")
        self._after_change()

    # ── Per-job actions ───────────────────────────────────────────────────

    @Slot(int)
    def pause(self, job_id: int) -> None:
        """Stop a download and keep its partial files for later."""
        if job_id in self._running:
            self._running[job_id].stop("pause")
        else:
            self._set_state(job_id, "paused", "")

    @Slot(int)
    def resume(self, job_id: int) -> None:
        """Put a paused, failed, or cancelled download back in the queue."""
        job = self._context.store.job(job_id)
        if job is None or job_id in self._running:
            return
        state = "scheduled" if job["not_before"] > time.time() else "queued"
        self._context.store.update_job(job_id, state=state, message="", error_key="", action="", attempts=0)
        # Videos that failed or stalled get their chance again; those that can't download stay skipped.
        self._context.store.reset_items(job_id, ("failed", "deferred"))
        self._after_change()

    @Slot(int, int)
    def setVideosAtOnce(self, job_id: int, count: int) -> None:
        """How many of this list's videos download side by side, for this download only (it goes with
        the download when removed). A running list starts again at once with the new number, going on
        from its partial files; Downloads at once still counts it as one download."""
        job = self._context.store.job(job_id)
        if job is None or not 1 <= count <= DownloadDefaults.MAX_VIDEOS_AT_ONCE:
            return
        options = json.loads(job["options_json"])
        if int(options.get("videos_at_once") or 1) == count:
            return
        options["videos_at_once"] = count
        self._context.store.update_job(job_id, options_json=json.dumps(options))
        running = self._running.get(job_id)
        if running is not None:
            running.stop("restart")
        self._after_change()

    @Slot(int, str)
    def moveToFolder(self, job_id: int, folder: str) -> None:
        """Save a download somewhere else (after a full disk or a refused folder) and resume it."""
        if job_id in self._running or not folder:
            return
        self._context.store.update_job(job_id, output_root=folder)
        self.resume(job_id)

    @Slot(int)
    def retry(self, job_id: int) -> None:
        """Try a failed download again (items skipped for good are tried again too).

        Videos downloaded before stay skipped: an earlier Download again doesn't carry over.
        """
        job = self._context.store.job(job_id)
        if job is None:
            return
        options = json.loads(job["options_json"])
        options["ignore_archive"] = False
        self._context.store.update_job(job_id, skip_ids_json="[]", options_json=json.dumps(options))
        self._context.store.reset_items(job_id, ("skipped",))
        self.resume(job_id)

    @Slot(int, bool)
    def remove(self, job_id: int, delete_saved: bool) -> None:
        """Take a download off the list, stopping it and deleting its unfinished files.

        Its saved files stay (they are in the Library) unless `delete_saved` is set; then they go to
        the Recycle Bin with their captions, lyrics, and covers.
        """
        if job_id in self._running:
            self._running[job_id].stop("remove_files" if delete_saved else "remove")
            return
        job = self._context.store.job(job_id)
        if job is not None:
            self._remove_partials(job, set())
            if delete_saved and not self._recycle_saved(job):
                return
        self._forget_jobs([job_id])
        self._after_change()

    @Slot("QVariantList", result="QVariantMap")
    def removal(self, job_ids: list[int]) -> dict[str, Any]:
        """What removing these downloads would lose, so the page asks only when needed.

        `inProgress`: how many are downloading or still to (stopping them loses that work);
        `savedFiles`: the complete files they saved that are still there (offered for the Recycle Bin,
        never deleted unasked).
        """
        in_progress = saved = count = 0
        for job_id in (int(item) for item in job_ids):
            job = self._context.store.job(job_id)
            if job is None:
                continue
            count += 1
            in_progress += job_id in self._running or job["state"] in ACTIVE_STATES
            saved += sum(os.path.isfile(record["filepath"]) for record in self._context.store.history_for_job(job_id))
        return {"count": count, "inProgress": in_progress, "savedFiles": saved}

    @Slot(str, "QVariantList")
    def applyToJobs(self, action: str, job_ids: list[int]) -> None:
        """Pause, resume, try again, or remove several downloads ("remove_saved" also recycles saved files)."""
        handlers = {"pause": self.pause, "resume": self.resume, "retry": self.retry,
                    "remove": lambda job_id: self.remove(job_id, False),
                    "remove_saved": lambda job_id: self.remove(job_id, True)}
        handler = handlers.get(action)
        if handler is None:
            return
        with self._batch():
            for job_id in job_ids:
                handler(int(job_id))

    @contextmanager
    def _batch(self) -> Iterator[None]:
        """Refresh the list once, and say once what went to the Recycle Bin, for an action on many."""
        self._batching, self._batch_changed, self._batch_recycled = True, False, 0
        try:
            yield
        finally:
            self._batching = False
            if self._batch_recycled:
                self.notice.emit(f"Moved {_files(self._batch_recycled)} to the {TRASH}.")
            if self._batch_changed:
                self._after_change()

    @Slot(int, int)
    def move(self, job_id: int, steps: int) -> None:
        """Move a download up or down among the downloads of its group (see JOB_GROUPS) in its vault, or outside the
        vaults: past its neighbour there, which is where it shows, whatever sits between them in the queue."""
        jobs = self._context.store.jobs()
        state = next((job["state"] for job in jobs if job["id"] == job_id), None)
        if state is None:
            return
        vaults = {job["id"]: vault_of(job) for job in jobs}
        group = [job["id"] for job in jobs if job_group(job["state"]) == job_group(state) and vaults[job["id"]] == vaults[job_id]]
        place = group.index(job_id)
        target = max(0, min(len(group) - 1, place + steps))
        if target == place:
            return
        self._context.store.place_job(job_id, group[target], after=steps > 0)
        self._after_change()

    @Slot(int)
    def downloadFirst(self, job_id: int) -> None:
        """Put a waiting download at the top of the waiting ones: it starts next (at once while there
        is room)."""
        self._to_top(job_id)
        self._after_change()

    def _to_top(self, job_id: int) -> None:
        """Put a download first among the downloads of its group."""
        jobs = self._context.store.jobs()
        state = next((job["state"] for job in jobs if job["id"] == job_id), None)
        group = [job["id"] for job in jobs if state is not None and job_group(job["state"]) == job_group(state)]
        if group and group[0] != job_id:
            self._context.store.place_job(job_id, group[0])

    # ── One video of a list ───────────────────────────────────────────────

    @Slot(int, str)
    def pauseEntry(self, job_id: int, item_id: str) -> None:
        """Pause one video of a list while the rest goes on: a run downloading it starts again without
        it, and its partial file waits for Resume."""
        item = self._entry(job_id, item_id, ("pending",))
        if item is None:
            return
        self._context.store.set_item_state(job_id, item_id, "held")
        self._replan(job_id, item, restart=True, requeue=False)
        self._after_change()

    @Slot(int, str)
    def resumeEntry(self, job_id: int, item_id: str) -> None:
        """Let a paused video of a list download again: after what its list is downloading now, or in
        a run of its own when the list has ended."""
        item = self._entry(job_id, item_id, ("held",))
        if item is None:
            return
        self._context.store.set_item_state(job_id, item_id, "pending")
        self._asked_for(job_id, item_id)
        self._replan(job_id, item, restart=False, requeue=True)
        self._after_change()

    @Slot(int, str)
    def firstEntry(self, job_id: int, item_id: str) -> None:
        """Download one video of a list before its others: a running list starts again with it, a waiting
        one goes to the top of the waiting downloads and starts with it, and an ended one is queued again."""
        item = self._entry(job_id, item_id, ("pending",), first=True)
        if item is None:
            return
        with self._asked_lock:
            first = [other for other in self._first.get(job_id, []) if other != item_id]
            self._first[job_id] = [item_id, *first][:MAX_FIRST]
        self._asked_for(job_id, item_id)
        job = self._context.store.job(job_id)
        if job is not None and job_id not in self._running and job_group(job["state"]) == WAITING_GROUP:
            self._to_top(job_id)
        self._replan(job_id, item, restart=True, requeue=True)
        self._after_change()

    @Slot(int, str)
    def retryEntry(self, job_id: int, item_id: str) -> None:
        """Try one video of a list again that couldn't download, was skipped, or waits for its server:
        after what its list is downloading now, or in a run of its own when the list has ended."""
        item = self._entry(job_id, item_id, ("failed", "skipped", "deferred"))
        job = self._context.store.job(job_id)
        if item is None or job is None:
            return
        self._context.store.set_item_state(job_id, item_id, "pending")
        skipped = [video for video in json.loads(job["skip_ids_json"] or "[]") if video != item_id]
        self._context.store.update_job(job_id, skip_ids_json=json.dumps(skipped))
        with self._asked_lock:
            self._retried.setdefault(job_id, set()).add(item_id)
        self._asked_for(job_id, item_id)
        self._replan(job_id, item, restart=False, requeue=True)
        self._after_change()

    def _entry(self, job_id: int, item_id: str, states: tuple[str, ...], first: bool = False) -> dict[str, Any] | None:
        """A video of a list whose videos take these actions (see item_controls), when in one of `states`."""
        job = self._context.store.job(job_id)
        if job is None:
            return None
        controllable, firstable = item_controls(job)
        if not (firstable if first else controllable):
            return None
        item = next((item for item in self._context.store.job_items(job_id) if item["item_id"] == item_id), None)
        return item if item is not None and item["state"] in states else None

    def _asked_for(self, job_id: int, item_id: str) -> None:
        with self._asked_lock:
            self._asked.setdefault(job_id, set()).add(item_id)

    def _replan(self, job_id: int, item: dict[str, Any], restart: bool, requeue: bool) -> None:
        """Tell a running list what was asked of one of its videos (at once with `restart`, else after its
        current run); an ended list is queued again when `requeue`; a waiting one reads it as it starts."""
        running = self._running.get(job_id)
        executor = running.executor if running is not None else None
        if isinstance(executor, (JobExecutor, LanesExecutor)):
            executor.replan(restart, int(item["idx"]), str(item["url"]))
        elif running is None and requeue:
            self._requeue(job_id)

    def _requeue(self, job_id: int) -> None:
        """Queue an ended list again as it stands, for videos asked of it (failed ones stay as they are)."""
        job = self._context.store.job(job_id)
        if job is None or job_id in self._running or job["state"] not in ("done", "failed", "cancelled"):
            return
        state = "scheduled" if job["not_before"] > time.time() else "queued"
        self._context.store.update_job(job_id, state=state, message="", error_key="", action="", attempts=0)

    def _controls(self, job_id: int) -> ItemControls:
        """What was asked of a list's videos (see ItemControls), read by its runs as each starts, on their
        threads; the videos to try again are handed over once."""
        items = self._context.store.job_items(job_id)
        with self._asked_lock:
            first_ids = list(self._first.get(job_id, ()))
            retry = tuple(self._retried.pop(job_id, ()))
        waiting = {item["item_id"]: item for item in items if item["state"] == "pending"}
        first = [waiting[item_id] for item_id in first_ids if item_id in waiting]
        return ItemControls(held=tuple(item["item_id"] for item in items if item["state"] == "held"),
                            first=tuple(int(item["idx"]) for item in first),
                            first_urls=tuple(str(item["url"]) for item in first if item["url"]), retry=retry)

    def _requeue_asked(self, job_id: int) -> None:
        """A list that ended without a video asked of it meanwhile (resumed, tried again, or put first as
        its run was ending) is queued again for it."""
        with self._asked_lock:
            asked = self._asked.pop(job_id, set())
        job = self._context.store.job(job_id)
        if not asked or job is None or job["state"] != "done":
            return
        if any(item["state"] == "pending" for item in self._context.store.job_items(job_id) if item["item_id"] in asked):
            self._requeue(job_id)

    def _forget_session_archive(self, job_id: int) -> None:
        """A Download again starts over: the videos an earlier one saved are fetched again too (with
        Videos at once, each run's list of them is in its own folder)."""
        job_dir = self._context.job_dir(job_id)
        try:
            for archive in (job_dir / SESSION_ARCHIVE, *job_dir.glob(f"lane-*/{SESSION_ARCHIVE}")):
                archive.unlink(missing_ok=True)
        except OSError as error:
            write_log(f"The earlier Download again list of download {job_id} couldn't be removed: {error}", "critical")

    def _clear_run_folder(self) -> None:
        """Remove what runs left in the run folder when the app didn't end them itself (a crash, a
        power cut): sign-in cookie copies above all. Nothing runs yet, so all of it is stale."""
        root = self._context.run_root
        try:
            entries = list(root.iterdir()) if root.is_dir() else []
        except OSError as error:
            write_log(f"The run folder couldn't be read: {error}", "critical")
            return
        for entry in entries:
            try:
                if entry.is_dir() and not entry.is_symlink():
                    _wipe_folder(entry)
                else:
                    wipe(entry)
            except OSError as error:
                write_log(f"{entry.name} couldn't be removed from the run folder: {error}", "critical")

    def _drop_private_left(self) -> None:
        """Private downloads don't outlive the app: one it was still working on when it closed, or
        crashed, goes with its unfinished files."""
        self._forget_jobs([job["id"] for job in self._context.store.jobs() if is_private(job) and job["state"] != "done"])

    def _drop_sealed_left(self) -> None:
        """Take off the list what earlier versions left there after sealing it into a vault. One whose
        files are still in its folder stays, as that is the way to them."""
        self._forget_jobs([job["id"] for job in self._context.store.jobs(("done",))
                           if self._all_sealed(job) and not any(p.is_file() for p in Path(job["output_root"]).rglob("*"))])

    def _clear_last_session(self) -> None:
        """Take finished and cancelled downloads off the list as the app closes (Preferences can keep them)."""
        if load_settings().get("downloads", {}).get("clear_finished_on_exit", True):
            self._forget_jobs([job["id"] for job in self._context.store.jobs(_CLEARABLE)])

    @Slot()
    def clearFinished(self) -> None:
        """Remove done and cancelled downloads from the list (failed ones stay to be tried again)."""
        self._forget_jobs([job["id"] for job in self._context.store.jobs(_CLEARABLE)])
        self._summary = ""
        self._after_change()

    @Slot(int, bool)
    def setExpanded(self, job_id: int, expanded: bool) -> None:
        """Show or hide a playlist's videos under it (for this session)."""
        self._expanded[job_id] = expanded
        self._sync_model()

    @Slot(int, result=str)
    def siteOf(self, job_id: int) -> str:
        """The key of a download's site."""
        job = self._context.store.job(job_id)
        return job["site"] if job is not None else ""

    @Slot(int, result="QVariantList")
    def savedFiles(self, job_id: int) -> list[str]:
        """A playlist's saved (and earlier downloaded) files still on disk, in its order, for the players."""
        job = self._context.store.job(job_id)
        if job is None:
            return []
        items = self._context.store.job_items(job_id)
        saved = self._saved_records(job, items)
        ordered = [str(saved[item["item_id"]]["filepath"]) for item in items if item["item_id"] in saved]
        return [path for path in ordered if os.path.isfile(path)]

    @Slot("QVariantList", result="QVariantMap")
    def pickedFlags(self, job_ids: list[int]) -> dict[str, bool]:
        """Which actions apply to any of these downloads: canPause, canResume, canRetry, and, for what they
        saved, hasFiles and hasVideos."""
        flags = {"canPause": False, "canResume": False, "canRetry": False, "hasFiles": False, "hasVideos": False}
        for job_id in (int(item) for item in job_ids):
            row = self._model.row_of(job_key(job_id))
            values = self._model.get(row) if row >= 0 else {}
            for name in flags:
                flags[name] = flags[name] or values.get(name) is True
            saved = values.get("jobState") == "done" and bool(values.get("lastFile")) and not values.get("inVault")
            flags["hasFiles"] = flags["hasFiles"] or saved
            flags["hasVideos"] = flags["hasVideos"] or (saved and values.get("kind") not in ("audio", "photo"))
        return flags

    # ── Queue-wide actions ────────────────────────────────────────────────

    @Slot()
    def pauseAll(self) -> None:
        """Pause the queue: running downloads stop and keep their partial files."""
        self._paused = True
        for running in list(self._running.values()):
            running.stop("pause_all")
        self._after_change()

    @Slot()
    def resumeAll(self) -> None:
        """Resume the queue and every paused download."""
        self._paused = False
        for job in self._context.store.jobs(("paused",)):
            self._context.store.update_job(job["id"], state="queued", message="")
        self._after_change()

    @Slot()
    def startNow(self) -> None:
        """Ignore the scheduled start time and start the queue now."""
        self._hold_until = 0.0
        settings = load_settings()
        if settings.get("schedule", {}).get("queue_start"):
            settings["schedule"]["queue_start"] = ""
            save_settings(settings)
        self._after_change()

    @Slot(str)
    def setWhenDone(self, action: str) -> None:
        """What to do once the queue is finished (this session)."""
        self._when_done = action
        self.changed.emit()

    @Slot()
    def performWhenDone(self) -> None:
        """Carry out the when-done action after its countdown."""
        action, self._when_done = self._when_done, "nothing"
        self.changed.emit()
        if action == "quit":
            self.quitRequested.emit()
        elif action in ("sleep", "hibernate", "shutdown") and not power.perform(action):
            what = {"sleep": "put the PC to sleep", "hibernate": "hibernate the PC", "shutdown": "shut down the PC"}
            self.notice.emit(f"{SYSTEM_NAME} didn't let the app {what[action]}.")

    @Slot()
    def cancelWhenDone(self) -> None:
        """Keep the PC on: the countdown was cancelled."""
        self._when_done = "nothing"
        self.changed.emit()

    def wait_for_tools(self, coming: bool) -> None:
        """Whether the missing download tools are being fetched, as on a first start: downloads wait for them."""
        if coming != self._tools_coming:
            self._tools_coming = coming
            self._after_change()

    def retry_after_tools(self) -> None:
        """The download tools were installed or updated: downloads that failed for them try again."""
        waiting = [job for job in self._context.store.jobs(("failed",))
                   if job["action"] in ("update_tools", "repair_tools")]
        for job in waiting:
            self._context.store.update_job(job["id"], state="queued", message="", action="", error_key="")
        if waiting:
            self.notice.emit("The download tools are up to date. Downloads that needed them are trying again.")
            self._after_change()

    @Slot(str)
    def retrySignIn(self, site: str) -> None:
        """Queue again the downloads that stopped for a sign-in to this site."""
        for job in self._context.store.jobs(("needs_auth",)):
            if job["site"] == site:
                self._context.store.update_job(job["id"], state="queued", message="", action="", error_key="")
        self._after_change()

    def refresh_settings(self) -> None:
        """Preferences changed: re-read the start time and speed limits."""
        self._apply_schedule_settings()
        self._on_tick()

    # ── Running ───────────────────────────────────────────────────────────

    def _apply_schedule_settings(self) -> None:
        start = str(load_settings().get("schedule", {}).get("queue_start", ""))
        self._hold_until = next_queue_start(datetime.now(), start).timestamp() if start else 0.0

    def _concurrency(self) -> int:
        configured = int(load_settings().get("downloads", {}).get("concurrent", 0))
        return configured or DownloadDefaults.AUTO_CONCURRENT

    def _total_limit(self) -> int:
        network = load_settings().get("network", {})
        return limit_at(datetime.now(), int(network.get("limit_kib", 0)), network.get("limit_windows", []))

    def _job_archive(self, job: dict[str, Any]) -> str:
        if job["input_path"]:
            return f"extract:{job['input_path']}"  # one extraction of a file at a time; no archive
        options = DownloadOptions.from_dict(json.loads(job["options_json"]))
        if options.vault or is_private(job):
            # A vault or private download's archive stays with the job and goes when the job does, so
            # no lasting list of such downloads is kept.
            return str(self._job_dir(job) / VAULT_ARCHIVE)
        return str(archive_path(Path(job["output_root"]), source_of(job), options.profile))

    def _job_dir(self, job: dict[str, Any]) -> Path:
        """A download's scratch folder; a private one's is in the run folder, which every start empties."""
        return self._context.run_root / f"{PRIVATE_ORIGIN}-{job['id']}" if is_private(job) \
            else self._context.job_dir(job["id"])

    def _pump(self) -> None:
        """Start queued jobs while there is room."""
        if self._paused or self._tools_coming or self._hold_until > time.time():
            return
        now = time.time()
        limit = self._concurrency()
        for job in self._context.store.jobs(_WAITING):
            if len(self._running) >= limit:
                break
            if job["not_before"] > now:
                continue
            site = self._context.site(job["site"])
            if not job["input_path"] and sum(1 for r in self._running.values() if r.site == job["site"]) >= site.max_concurrent:
                continue
            archive = self._job_archive(job)
            if any(r.archive == archive for r in self._running.values()):
                continue
            self._start(job, archive)

    def _start(self, job: dict[str, Any], archive: str) -> None:
        options = DownloadOptions.from_dict(json.loads(job["options_json"]))
        settings = load_settings()
        downloads = settings.get("downloads", {})
        total = self._total_limit()
        self._applied_limit = total
        live = options.live_from_start or options.wait_for_video or job["state"] == "waiting_live"
        fragments = int(downloads.get("fragments", 0)) or DownloadDefaults.AUTO_FRAGMENTS
        rate = 0 if live else per_job_limit(total, len(self._running) + 1)
        options = with_network(options, settings).with_changes(limit_rate=rate, fragments=1 if rate else fragments)
        running = _Running(job["id"], archive, "" if job["input_path"] else job["site"], live, job["output_root"])
        self._context.store.update_job(job["id"], state="running", message="", error_key="", action="")
        self._running[job["id"]] = running
        self._worked = True
        skip = tuple(json.loads(job["skip_ids_json"] or "[]"))
        spec_args = (job, options, skip, int(downloads.get("max_attempts", 0)),
                     int(downloads.get("retry_delay", DownloadDefaults.RETRY_DELAY)))
        self._runner.start(unnamed_errors(self._work) if is_unnamed(job) else self._work, running, spec_args,
                           on_done=lambda result, r=running: self._record_end(r, partial(self._finished, r, result)),
                           on_error=lambda message, r=running: self._record_end(r, partial(self._crashed, r, message)))
        if not self._poll.isActive():
            self._poll.start()
        self.busyChanged.emit()

    def _work(self, running: _Running, spec_args: tuple[Any, ...]) -> JobResult:
        """On the pool: hand out the sign-in, run the download, take the sign-in back."""
        job, options, skip, max_attempts, retry_delay = spec_args
        if job["input_path"]:
            return self._extract_audio(running, job, options)
        context = self._context
        source = source_of(job)
        # A page's video goes with the page's own session, never with the app's sign-in to the site.
        account = None if job["origin"] else context.account_for(job["site"], job["account_id"])
        auth: Auth | None = context.browser_auth(account)
        checkout: Checkout | None = None
        if account is not None and account["method"] in VAULT_METHODS and context.vault.exists(account["id"]):
            try:
                checkout = context.vault.checkout(account["id"], context.site(job["site"]),
                                                  context.run_root / f"{job['id']}-{int(time.time())}")
                auth = Auth(cookies_file=str(checkout.path))
            except (SecretError, OSError, TimeoutError) as error:
                write_log(f"Sign-in for {job['site']} couldn't be used: {error}", "critical")
                context.store.update_account(account["id"], status="expired")
        running.auth, running.options = auth, options

        def saved(info: dict[str, Any], path: Path) -> None:
            with running.lock:
                running.files.append((info, str(path)))

        def noted(event: Event) -> None:
            if event.kind == "error":  # yt-dlp's own words, for the log; the row shows the plain one
                text = classify(event.text).category.key if is_unnamed(job) else event.text
                write_log(f"Download {job['id']}: {text}", "critical")

        try:
            if options.kind == "photo":
                return self._save_pictures(running, job, source, auth, options, saved, images_only=False)
            root = Path(job["output_root"])
            scratch = self._job_dir(job)
            paths = RunPaths(root, Path(running.archive), scratch, context.cache_dir,
                             scratch.name if is_private(job) else "")
            urls = tuple(str(item["url"]) for item in context.store.job_items(job["id"]) if item["url"]) \
                if job["batch"] else ()
            spec = JobSpec(job["url"], source, options, paths, auth, max_attempts, retry_delay, skip, urls,
                           job["folder"], from_page=bool(job["origin"]))
            executor: JobExecutor | LanesExecutor | SpotifyExecutor
            run_options: dict[str, Any] = {"on_file": saved, "on_event": noted, "update_tools": self._tools.update_ytdlp,
                                           "runner": self._program_runner, "lyrics_fetch": self._lyrics_fetch,
                                           "stall_seconds": self._stall_seconds}
            if source.site == "spotify":
                # The songs come from YouTube; the ones Download options picked are in the options' items.
                executor = SpotifyExecutor(spec, context.tools, context.cache_dir / "spotdl", **run_options)
            elif options.videos_at_once > 1 and source.is_collection:
                executor = LanesExecutor(spec, context.tools, options.videos_at_once, **run_options,
                                         controls=partial(self._controls, job["id"]))
            else:
                key = (job["url"], int(account["id"]) if account else 0)
                executor = JobExecutor(spec, context.tools, **run_options, controls=partial(self._controls, job["id"]),
                                       details=partial(self._page_videos.get, job["id"]) if job["origin"]
                                       else partial(self._known_details, key, source, auth))
            running.executor = executor
            if running.stop_reason:
                return JobResult("stopped")
            result = executor.run()
            if result.state != "done" and not running.stop_reason:
                context.details.forget((job["url"], int(account["id"]) if account else 0))
            if has_photos_pass(source, options) and pictures_follow(result) and not running.stop_reason:
                # The post's pictures, after its videos (yt-dlp saves no pictures).
                pictures = self._save_pictures(running, job, source, auth, options, saved, images_only=True)
                result = merge_results(result, pictures)
            return result
        finally:
            running.describe_stop.set()  # before the sign-in it reads with is taken back
            if checkout is not None and account is not None:
                try:
                    context.vault.checkin(account["id"], checkout)
                except (SecretError, OSError, TimeoutError) as error:
                    write_log(f"Sign-in cookies couldn't be stored back: {error}", "critical")

    def _known_details(self, key: tuple[str, int], source: Source, auth: Auth | None) -> dict[str, Any] | None:
        """On the pool: the link's details from Download options, else from what its site serves to
        everyone; None leaves the link to yt-dlp."""
        info = self._context.details.get(key)
        if info is None and auth is None and self._pages is not None:
            info = read_public(source, key[0], self._pages)
        return info

    def _save_pictures(self, running: _Running, job: dict[str, Any], source: Source, auth: Auth | None,
                       options: DownloadOptions, saved: Callable[[dict[str, Any], Path], None],
                       images_only: bool) -> JobResult:
        """On the pool: save a picture link's pictures, or (images_only) a post's after its videos."""
        pictures = staging_root("photo") if options.vault else self._context.download_root("photo")
        spec = GallerySpec(job["url"], source, pictures,
                           self._context.job_dir(job["id"]) / "pictures", auth, options, images_only, job["title"])
        gallery = GalleryExecutor(spec, self._context.tools, on_file=saved, runner=self._program_runner)
        running.executor = gallery  # stop and progress reach the pictures now
        if running.stop_reason:
            return JobResult("stopped", kind="photo")
        return gallery.run()

    def _extract_audio(self, running: _Running, job: dict[str, Any], options: DownloadOptions) -> JobResult:
        """On the pool: write a downloaded video's audio into the audio folder."""
        context = self._context
        video = Path(job["input_path"])
        record = context.store.history_for_path(job["input_path"]) or {}
        cover = cache_file(context.thumbnails_dir, job["thumbnail"]) if job["thumbnail"].startswith("https://") else None
        spec = ExtractSpec(video, options, Path(job["output_root"]), self._mirror_folder(video, record),
                           context.job_dir(job["id"]), item_id=job["source_id"], title=job["title"],
                           uploader=str(record.get("uploader") or ""), url=job["url"], thumbnail=job["thumbnail"],
                           cover_hint=cover)

        def saved(info: dict[str, Any], path: Path) -> None:
            with running.lock:
                running.files.append((info, str(path)))

        extractor = AudioExtractor(spec, context.tools, on_file=saved, runner=self._program_runner,
                                   lyrics_fetch=self._lyrics_fetch)
        running.executor = extractor
        if running.stop_reason:
            return JobResult("stopped")
        return extractor.run()

    def _mirror_folder(self, video: Path, record: dict[str, Any]) -> str:
        """The video's folder below its download root (a playlist's, or "" for the root), which the audio mirrors."""
        root = self._context.roots_of([{**record, "filepath": str(video)}])[0]
        if root is None:
            return ""  # a video saved elsewhere: its audio goes straight into the audio folder
        folder = video.parent.relative_to(root)
        return "" if folder == Path(".") else folder.as_posix()

    def _take_updates(self, running: _Running) -> bool:
        """Store what the download learned about its videos (its list, skips, stalls); True when any changed."""
        executor = running.executor
        if not isinstance(executor, (JobExecutor, LanesExecutor, SpotifyExecutor)):
            return False
        running.updates += executor.take_updates()
        job = self._context.store.job(running.job_id)
        if job is None or not source_of(job).is_collection:
            running.updates.clear()
            return False  # one video: its row says how it went
        store = self._context.store
        changed = False
        states: list[tuple[str, str, str]] = []
        for kind, value in running.updates:
            if kind == "listed":
                store.add_items(running.job_id, value)
                if not job["thumbnail"] and value and value[0].get("thumbnail"):
                    # A playlist without its own picture shows its first video's.
                    store.update_job(running.job_id, thumbnail=str(value[0]["thumbnail"]))
                    job = store.job(running.job_id) or job
                self._describe(running)
                changed = True
            elif kind == "dropped":
                store.drop_item(running.job_id, str(value))
                changed = True
            elif kind == "titled":
                # A list that named no titles: the video's own, as it starts (only fills a blank or a guess).
                item_id, title = value
                store.retitle_item(running.job_id, str(item_id), str(title))
                changed = True
            elif kind == "list_title" and not job["title"]:
                store.update_job(running.job_id, title=str(value))
                changed = True
            elif kind == "state":
                states.append(value)
        if states:
            store.set_item_states(running.job_id, states)
            changed = True
        running.updates.clear()  # only now: what the library couldn't take is told again
        return self._store_details(running, job) or changed

    def _describe(self, running: _Running) -> None:
        """Read the details of the waiting videos the list named by link only (no title), each video
        once per run; the rows fill in as they arrive (see core.describe)."""
        items = [item for item in self._context.store.job_items(running.job_id)
                 if not item["title"] and item["url"] and item["state"] == "pending"
                 and item["item_id"] not in running.described_ids]
        if not items or running.describe_stop.is_set():
            return
        try:
            tools = self._context.tools()
        except RuntimeError:
            return
        running.described_ids.update(item["item_id"] for item in items)

        def found(details: Details) -> None:
            with running.lock:
                running.described.append(details)

        def failed(message: str) -> None:
            write_log(f"Reading the videos' details failed: {message}", "critical")

        self._describe_runner.start(describe, [(item["item_id"], item["url"]) for item in items], tools,
                                    self._context.cache_dir, found, running.auth, running.options,
                                    running.describe_stop, self._program_runner, on_error=failed)

    def _store_details(self, running: _Running, job: dict[str, Any]) -> bool:
        """Store the videos' details read since the last look (on the GUI thread); True when any."""
        with running.lock:
            found = list(running.described)
        if not found:
            return False
        store = self._context.store
        store.describe_items(running.job_id, [(item.id, item.title, item.duration, item.thumbnail) for item in found])
        with running.lock:
            del running.described[:len(found)]
        if not job["thumbnail"]:
            # A playlist without its own picture shows its first video's.
            first = next((item["thumbnail"] for item in store.job_items(running.job_id) if item["thumbnail"]), "")
            if first:
                store.update_job(running.job_id, thumbnail=first)
        return True

    def _drain_files(self, running: _Running) -> bool:
        """Record finished files in the library (on the GUI thread); True when there were any. Each leaves
        the list once it is recorded, so one the library couldn't take is recorded later."""
        with running.lock:
            files = list(running.files)
        job = self._context.store.job(running.job_id)
        if job is not None and files and not job["title"]:
            # A quick download can finish before the progress poll saw its title.
            info = files[0][0]
            collection = source_of(job).is_collection
            title = str((info.get("playlist_title") if collection else "") or info.get("title") or "")
            thumbnail = job["thumbnail"] or str(info.get("thumbnail") or "")
            if title:
                self._context.store.update_job(running.job_id, title=title, thumbnail=thumbnail)
                job = self._context.store.job(running.job_id)
        if job is not None and files and self._seal_into_vault(job, files):
            running.recorded(len(files))
            return True
        if job is not None and is_private(job):
            # The Library shows the file by its name, with nothing of where it came from.
            files = [({key: info[key] for key in ("height", "width", "duration") if key in info}, path)
                     for info, path in files]
        for info, path in files:
            try:
                size = Path(path).stat().st_size
            except OSError:
                size = 0
            extension = Path(path).suffix[1:].lower()
            height, duration = info.get("height"), info.get("duration")
            # A post's pictures go under the pictures folder, whatever folder its videos went to.
            root = str(info.get("_root") or (job["output_root"] if job else ""))
            group_key, group_title = group_of(Path(path), Path(root) if root else None)
            kind = "photo" if extension in IMAGE_EXTENSIONS else "audio" if extension in AUDIO_EXTENSIONS else "video"
            position = info.get("playlist_index")
            subtitles, lyrics = saved_extras(Path(path), kind, info)
            replaced = self._context.store.drop_replaced(path, str(info.get("webpage_url") or ""), kind)
            history_id = self._context.store.add_history(
                path, job_id=running.job_id, video_id=str(info.get("id") or ""),
                site=job["site"] if job and not is_private(job) else "", kind=kind,
                title=str(info.get("title") or Path(path).stem),
                uploader=str(info.get("uploader") or info.get("channel") or ""),
                url=str(info.get("webpage_url") or ""),
                height=short_side(height, info.get("width")),
                duration=float(duration) if isinstance(duration, (int, float)) else 0.0,
                size=size, thumbnail=str(info.get("thumbnail") or (job or {}).get("thumbnail", "")),
                group_key=group_key, group_title=group_title,
                position=position if isinstance(position, int) else 0,
                output_root=root, subtitles=int(subtitles), lyrics=int(lyrics))
            if replaced:
                self.trash_changed()
            if job is not None and info.get("id") and source_of(job).is_collection:
                # A video the list didn't name (a site without a playlist file) is added as it is saved.
                self._context.store.add_items(running.job_id, [{
                    "id": str(info["id"]), "title": str(info.get("title") or ""),
                    "url": str(info.get("webpage_url") or ""), "thumbnail": str(info.get("thumbnail") or "")}])
                self._context.store.set_item_state(running.job_id, str(info["id"]), "done")
            running.recorded(1)
            self._last_files[running.job_id] = path
            self.fileSaved.emit(history_id, path)
        return bool(files)

    def _seal_into_vault(self, job: dict[str, Any], files: list[tuple[dict[str, Any], str]]) -> bool:
        """A download bound for a vault: hand its files to gfgLock instead of the Library. True when it was."""
        if not vault_of(job):
            return False
        options = DownloadOptions.from_dict(json.loads(job["options_json"]))
        settings = load_settings().get("downloads", {})
        name = str(settings.get("vault_name") or "") if settings.get("vault") == options.vault else ""
        batches: dict[str, SealBatch] = {}
        for info, path in files:
            saved = Path(path)
            root = str(info.get("_root") or job["output_root"] or "")
            _key, group_title = group_of(saved, Path(root) if root else None)
            into = _vault_folder(saved, group_title)
            batch = batches.setdefault(into, SealBatch(options.vault, options.vault_pin, name or "chosen", into,
                                                          job_id=job["id"]))
            batch.put(saved, staged_beside(saved))
            if info.get("id") and source_of(job).is_collection:
                self._context.store.add_items(job["id"], [{
                    "id": str(info["id"]), "title": str(info.get("title") or ""),
                    "url": str(info.get("webpage_url") or ""), "thumbnail": str(info.get("thumbnail") or "")}])
                self._context.store.set_item_state(job["id"], str(info["id"]), "done")
        self._sealing[job["id"]] += len(batches)
        for batch in batches.values():
            self._vault_sealer.seal(batch)
        return True

    # ── Moving saved files into a vault ───────────────────────────────────

    @Slot("QVariantList", str, str)
    def moveToVault(self, history_ids: list[int], vault: str, name: str) -> None:
        """Move Library files into a gfgLock vault; this app forgets each one once it is in."""
        found = (self._context.store.history_record(int(history_id)) for history_id in history_ids)
        self._move_to_vault([record for record in found if record is not None], vault, name)

    @Slot("QVariantList", str, str)
    def moveJobsToVault(self, job_ids: list[int], vault: str, name: str) -> None:
        """Move what these downloads saved into a gfgLock vault."""
        self._move_to_vault(self._records_of(job_ids), vault, name)

    @Slot(str, str, str)
    def moveFileToVault(self, path: str, vault: str, name: str) -> None:
        """Move one video of a list's download into a gfgLock vault."""
        record = self._context.store.history_for_path(path)
        self._move_to_vault([record] if record is not None else [], vault, name)

    def _move_to_vault(self, records: list[dict[str, Any]], vault: str, name: str) -> None:
        present = [record for record in records if os.path.isfile(record["filepath"])]
        if not present:
            self.notice.emit("There are no saved files to move.")
            return
        self.release_files([str(record["filepath"]) for record in present])
        settings = load_settings().get("downloads", {})
        pin = str(settings.get("vault_pin") or "") if settings.get("vault") == vault else ""
        batches: dict[str, SealBatch] = {}
        for record in present:
            saved = Path(record["filepath"])
            into = _vault_folder(saved, str(record["group_title"] or ""))
            batch = batches.setdefault(into, SealBatch(vault, pin, name, into))
            if saved not in batch.files:
                batch.put(saved, companion_files(saved))
                batch.records.append(record)
        self._moving.update({str(record["filepath"]): int(record["id"]) for record in present})
        self._keep_moving()
        self.notice.emit(f"Moving {_files(len(present))} into the vault {name}...")
        for batch in batches.values():
            self._vault_sealer.seal(batch)

    def _keep_moving(self) -> None:
        """Note on disk which files are on their way into a vault, for when the app ends before it hears of them."""
        note = moving_note()
        try:
            if self._moving:
                replace_text(note, json.dumps(self._moving))
            else:
                note.unlink(missing_ok=True)
        except OSError as error:
            write_log(f"The files on their way into a vault couldn't be noted: {error}", "critical")

    def _finish_moves(self) -> None:
        """Forget the files that went into a vault after the app was closed: gfgLock deletes only what the vault has."""
        note = moving_note()
        if not note.is_file():
            return
        try:
            left = {str(path): int(record_id) for path, record_id in json.loads(note.read_text(encoding="utf-8")).items()}
        except (OSError, ValueError, AttributeError, TypeError) as error:
            write_log(f"The note of files on their way into a vault couldn't be read: {error}", "critical")
            left = {}
        records = (self._context.store.history_record(record_id) for path, record_id in left.items()
                   if not os.path.exists(path) and os.path.isdir(os.path.dirname(path)))
        self._forget_moved([record for record in records if record is not None and record["filepath"] in left])
        self._keep_moving()

    def _forget_moved(self, moved: list[dict[str, Any]]) -> None:
        """Forget the files that went into a vault: their records, thumbnails, and places in Downloads."""
        store = self._context.store
        for record, root in zip(moved, self._context.roots_of(moved)):
            if root is not None:
                remove_empty_folders([Path(record["filepath"]).parent], root)
            store.clear_position(record["filepath"])
        store.delete_history(int(record["id"]) for record in moved)
        self._last_files.clear()
        self._last_records.clear()
        self._forget_thumbnails({str(record["thumbnail"] or "") for record in moved})
        done: list[int] = []
        for job_id in {int(record["job_id"]) for record in moved if record["job_id"]}:
            job = store.job(job_id)
            if job is None:
                continue
            if job["state"] == "done" and not store.history_for_job(job_id):
                self._forget_pictures(job_id, job["thumbnail"])
                done.append(job_id)
                continue
            for record in moved:
                if record["job_id"] == job_id and record["video_id"]:
                    store.forget_item(job_id, record["video_id"])
        self._forget_jobs(done)

    def _sealed(self, message: str, batch: SealBatch, everything: bool) -> None:
        """A batch was handed to gfgLock: say how it went, and forget what is in the vault now. A vault download
        leaves the list once all of it is in."""
        self.notice.emit(message)
        if batch.records:
            for record in batch.records:
                self._moving.pop(str(record["filepath"]), None)
            self._keep_moving()
            moved = [record for record in batch.records if Path(record["filepath"]) in batch.gone]
            if moved:
                self._forget_moved(moved)
                self.filesRemoved.emit()
                self._after_change()
            return
        job_id = batch.job_id
        self._sealing[job_id] -= 1
        if not everything:
            self._unsealed.add(job_id)
        if self._drop_sealed(job_id):
            self._after_change()

    def _drop_sealed(self, job_id: int) -> bool:
        """Forget a vault download that is done with all its files sealed; True when it was."""
        job = self._context.store.job(job_id)
        if job is None:  # removed by the user while its files were being sealed
            self._sealing.pop(job_id, None)
            self._unsealed.discard(job_id)
            return False
        if self._sealing[job_id] > 0 or job_id in self._unsealed or not self._all_sealed(job):
            return False
        self._vault_saved[vault_of(job)] += 1
        self._forget_jobs([job_id])
        return True

    @staticmethod
    def _all_sealed(job: dict[str, Any]) -> bool:
        """Whether a finished download was for a vault, with nothing in it skipped (which can be tried again)."""
        return job["state"] == "done" and bool(vault_of(job)) and job["files_done"] > 0 and job["skip_ids_json"] in ("", "[]")

    @Slot(str)
    def _tell_trouble(self, why: str) -> None:
        """Say why the library can't be used, once in a while: everything the queue does asks for it."""
        now = time.monotonic()
        if now - self._trouble_told.get(why, -TROUBLE_AGAIN_S) >= TROUBLE_AGAIN_S:
            self._trouble_told[why] = now
            write_log(f"The library couldn't be used: {why}", "critical")
            self.notice.emit(why)

    def _record_end(self, running: _Running, record: Callable[[], None]) -> None:
        """Record how a download ended. While the library can't be written (a full drive), the download keeps
        its place in the list and this tries again, so its files still reach the Library."""
        try:
            record()
        except sqlite3.Error:  # told by _tell_trouble
            self._running[running.job_id] = running
            QTimer.singleShot(RECORD_AGAIN_MS, self, partial(self._record_end, running, record))

    def _finished(self, running: _Running, result: JobResult) -> None:
        self._drain_files(running)
        self._take_updates(running)
        self._current.pop(running.job_id, None)
        self._numbers.pop(running.job_id, None)
        self._running.pop(running.job_id, None)
        self._snapshots.pop(running.job_id, None)
        self._settle(running, result)
        self._requeue_asked(running.job_id)
        self.busyChanged.emit()
        self._after_change()
        self._check_finished_queue()

    def _settle(self, running: _Running, result: JobResult | None) -> None:
        """Put a download that ended in the state its stop reason asks for, or record its result.
        `result` is None for a download the app leaves running as it quits."""
        job = self._context.store.job(running.job_id)
        reason = running.stop_reason
        partials = running.executor.partial_files() if running.executor is not None else set()
        if job is None:
            self._forget_jobs([running.job_id])
        elif reason in ("remove", "remove_files"):
            self._remove_partials(job, partials)
            if reason == "remove" or self._recycle_saved(job):
                self._forget_jobs([running.job_id])
            else:
                self._set_state(running.job_id, "cancelled", "", refresh=False)
        else:
            self._keep_partials(running.job_id, partials)
            if reason in ("pause", "pause_all"):
                self._set_state(running.job_id, "paused", "", refresh=False)
            elif reason in ("restart", "shutdown") or result is None:
                self._set_state(running.job_id, "queued", "", refresh=False)
            else:
                self._record_result(job, result)
                if result.state == "done":
                    self._tidy_partials(job)
                    self._tidy_scratch(job["output_root"])
        self._end_page_video(running.job_id)
        self._drop_sealed(running.job_id)

    def _end_page_video(self, job_id: int) -> None:
        """Forget a page's video once its download is done, and a private one however it ended."""
        job = self._context.store.job(job_id)
        if job is not None and is_private(job) and job["state"] not in ACTIVE_STATES:
            self._remove_partials(job, set())
        elif job is not None and job["state"] != "done":
            return  # Try again and Resume go on from its details
        self._page_videos.pop(job_id, None)

    def _record_result(self, job: dict[str, Any], result: JobResult) -> None:
        job_id = job["id"]
        failure = result.failure
        self._mark_downloaded_before(job)
        if result.state == "done" and not result.files and result.archived == 1 and not result.skipped \
                and not job["batch"]:
            self._record_archived(job, result)
            return
        skip_ids = sorted({f.item_id for f in result.skipped if f.item_id} | set(json.loads(job["skip_ids_json"])))
        for skipped in result.skipped:
            self._context.store.set_item_state(job_id, skipped.item_id, "skipped", skipped.category.final)
        title = job["title"] or (result.files[0].stem if result.files else "")
        state = {"done": "done", "needs_auth": "needs_auth", "disk_full": "paused"}.get(result.state, "failed")
        message = result.message
        if result.rename_errors:
            if not is_unnamed(job):
                write_log("File names left as they were: " + "; ".join(result.rename_errors), "general")
            message += f" ({_files(len(result.rename_errors))} kept the names the site gave)"
        self._context.store.update_job(
            job_id, state=state, message=message, error_key=failure.category.key if failure else "",
            action=_fix_for(failure, job) if failure and state != "done" else "", files_done=len(result.files),
            skip_ids_json=json.dumps(skip_ids), attempts=result.attempts, title=title,
            finished=time.time() if state in ("done", "failed") else None)
        name = VAULT_TITLE if vault_of(job) else title or job["url"]
        self._summary = f"{name}: {message}"
        settings = load_settings()
        notify = bool(settings.get("notifications", {}).get("enabled", True))
        if state == "done" and notify:
            # Windows keeps its notifications, so a private one doesn't name its file, and a vault's is deleted once sealed.
            shown = str(result.files[-1]) if result.files and not is_unnamed(job) else ""
            self._notifier.notify("Audio extracted" if job["input_path"] else "Download finished", f"{name}\n{message}",
                                  shown)
        elif state == "needs_auth":
            self.signInNeeded.emit(job["site"])
            if notify:
                self._notifier.notify("Sign-in needed", f"{name}\n{message}")
        elif result.state == "disk_full":
            self._paused = True
            self.notice.emit("The drive is full, so downloads are paused. Free up space or choose another folder, "
                             "then click Resume all.")
            if notify:
                self._notifier.notify("Downloads paused", "The drive is full. Free up space, then resume.")
        elif state == "failed" and notify:
            self._notifier.notify("Download failed", f"{name}\n{message}")

    def _keep_partials(self, job_id: int, partials: set[str]) -> None:
        """Remember a stopped download's unfinished files, with any kept from its earlier runs (a private
        one's have a folder of their own)."""
        job = self._context.store.job(job_id)
        if job is None or is_private(job):
            return
        known = self._saved_partials(job_id)
        if partials and not partials <= known:
            self._note_partials(job_id, known | partials)

    def _note_partials(self, job_id: int, partials: set[str]) -> None:
        """Write which unfinished files a download keeps for later; with none, the note goes."""
        target = self._context.job_dir(job_id) / PARTIALS_FILE
        try:
            if partials:
                target.parent.mkdir(parents=True, exist_ok=True)
                replace_text(target, json.dumps(sorted(partials)))
            else:
                target.unlink(missing_ok=True)
        except OSError as error:
            write_log(f"Unfinished files of download {job_id} couldn't be noted: {error}", "general")

    def _tidy_partials(self, job: dict[str, Any]) -> None:
        """A finished download keeps only the unfinished files of the videos it couldn't download, which
        Try again continues; the rest, such as a saved video's leftover from an attempt that picked
        another stream, are deleted."""
        noted = self._saved_partials(job["id"])
        if not noted or self._shares_archive(job):
            return
        open_tags = [f"[{item['item_id']}]" for item in self._context.store.job_items(job["id"])
                     if item["state"] in ("skipped", "failed")]
        kept = {path for path in noted if any(tag in Path(path).name for tag in open_tags)}
        self._note_partials(job["id"], kept)
        remove_partials(noted - kept, Path(job["output_root"]) / INCOMPLETE)

    def _shares_archive(self, job: dict[str, Any]) -> bool:
        """True while another download of the same videos runs (it may be continuing the same files)."""
        archive = self._job_archive(job)
        return any(r.archive == archive and r.job_id != job["id"] for r in self._running.values())

    def _saved_partials(self, job_id: int) -> set[str]:
        try:
            saved = json.loads((self._context.job_dir(job_id) / PARTIALS_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        return {item for item in saved if isinstance(item, str)} if isinstance(saved, list) else set()

    def _remove_partials(self, job: dict[str, Any], partials: set[str]) -> None:
        """Delete a download's unfinished files: those reported now and those noted when it stopped before,
        or a private one's folders."""
        if is_private(job):
            scratch = self._job_dir(job)
            for folder in (scratch, Path(job["output_root"]) / INCOMPLETE / scratch.name):
                try:
                    if folder.is_dir():
                        _wipe_folder(folder)
                except OSError as error:
                    write_log(f"A folder of download {job['id']} couldn't be removed: {error.strerror}", "critical")
            self._tidy_scratch(job["output_root"])
            return
        saved = self._saved_partials(job["id"])
        if saved and self._shares_archive(job):
            saved = set()
        else:
            self._note_partials(job["id"], set())
        remove_partials(partials | saved, Path(job["output_root"]) / INCOMPLETE)
        self._tidy_scratch(job["output_root"])

    def _tidy_scratch(self, root: str) -> None:
        """Remove the empty folders yt-dlp left in a download folder's unfinished-file folder.

        Not while another download into that folder runs: it may have made its folder there and not
        yet written into it.
        """
        if any(os.path.normcase(running.root) == os.path.normcase(root) for running in self._running.values()):
            return
        try:
            remove_empty_scratch(Path(root) / INCOMPLETE)
        except OSError as error:
            write_log(f"Empty folders in {root} couldn't be removed: {error}", "general")

    def release_files(self, paths: list[str], wait_seconds: float = 3.0) -> None:
        """Make the app let go of files about to be deleted: stop audio extractions reading them, then
        the built-in players (see PlayerController.release_files).

        A stopped extraction's FFmpeg holds the video until its process ends, so this waits for those
        jobs to settle, for at most `wait_seconds`; only queued events run meanwhile, never a click.
        """
        wanted = {os.path.normcase(os.path.abspath(path)) for path in paths}
        stopping = [running.job_id for running in self._running.values()
                    if (job := self._context.store.job(running.job_id)) is not None and job["input_path"]
                    and os.path.normcase(os.path.abspath(job["input_path"])) in wanted]
        for job_id in stopping:
            self.remove(job_id, False)
        deadline = time.monotonic() + wait_seconds
        while any(job_id in self._running for job_id in stopping) and time.monotonic() < deadline:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 50)
        self._release_player(paths)

    def _recycle_saved(self, job: dict[str, Any]) -> bool:
        """Move a download's saved files to the Recycle Bin and take them out of the Library; its
        playlist's or channel's folder goes too once it is empty.

        False when Windows couldn't move some of them (a file open in another program): those stay in
        the Library, the notice names them, and the download stays listed.
        """
        records = self._context.store.history_for_job(job["id"])
        paths = [str(record["filepath"]) for record in records]
        saved = [path for path in paths if os.path.isfile(path)]
        self.release_files(saved)
        failed = set(recycle_saved(list(zip(paths, self._context.roots_of(records)))))
        self._context.store.drop_recycled(record for record in records if record["filepath"] not in failed)
        if len(failed) < len(records):
            self.filesRemoved.emit()
        moved = len(saved) - len(failed)
        if moved and self._batching:
            self._batch_recycled += moved
        elif moved and not failed:
            self.notice.emit(f"Moved {_files(moved)} to the {TRASH}.")
        if failed:
            self.notice.emit(failure_notice(sorted(failed)))
        return not failed

    def _forget_jobs(self, job_ids: list[int]) -> None:
        """Delete jobs with their scratch folders and the unfinished files they kept."""
        for job_id in job_ids:
            job = self._context.store.job(job_id)
            if job is not None:
                self._remove_partials(job, set())
                if vault_of(job):
                    self._forget_pictures(job["id"], job["thumbnail"])
        self._context.store.delete_jobs(job_ids)
        for job_id in job_ids:
            self._clear_scratch(job_id)
        with self._asked_lock:
            for job_id in job_ids:
                for asked in (self._first, self._retried, self._asked):
                    asked.pop(job_id, None)
        for job_id in job_ids:
            self._sealing.pop(job_id, None)
            self._unsealed.discard(job_id)

    def _forget_pictures(self, job_id: int, thumbnail: str) -> None:
        """Delete the thumbnails kept of a vault download, its own and its videos': they show what the vault hides."""
        self._forget_thumbnails({thumbnail, *(item["thumbnail"] for item in self._context.store.job_items(job_id))})

    def _forget_thumbnails(self, urls: set[str]) -> None:
        for url in urls - {""}:
            try:
                cache_file(self._context.thumbnails_dir, url).unlink(missing_ok=True)
            except OSError as error:
                write_log(f"A thumbnail couldn't be deleted: {error.strerror}", "critical")

    def _clear_scratch(self, job_id: int) -> None:
        """Forget what this app kept about a job id: its scratch folder (journal, unfinished files) and Play file."""
        self._furthest.pop(job_id, None)
        self._last_files.pop(job_id, None)
        self._last_records.pop(job_id, None)
        self._page_videos.pop(job_id, None)
        shutil.rmtree(self._context.job_dir(job_id), ignore_errors=True)

    def _mark_downloaded_before(self, job: dict[str, Any]) -> None:
        """A list's videos still waiting as its download ends, which its archive records (saved by an
        earlier run, or listed before the site changed the list), show as downloaded before."""
        if job["input_path"] or not job["items_total"]:
            return
        archived = read_archive_ids(Path(self._job_archive(job)))
        waiting = [(str(item["item_id"]), "archived", "") for item in self._context.store.job_items(job["id"])
                   if item["state"] == "pending" and item["item_id"] in archived]
        if waiting:
            self._context.store.set_item_states(job["id"], waiting)

    def _record_archived(self, job: dict[str, Any], result: JobResult) -> None:
        """One video the archive skipped and nothing else.

        While its file is still on disk, the job shows it as downloaded and Play opens that file. When
        the file is gone (deleted, or never in this library), asking for the video again means wanting
        it again, so the job downloads it once more past the archive.
        """
        existing = self._existing_file(job, result.archived_ids)
        options = DownloadOptions.from_dict(json.loads(job["options_json"]))
        if existing is None and not options.ignore_archive:
            self._forget_session_archive(job["id"])
            self._context.store.update_job(
                job["id"], options_json=json.dumps(options.with_changes(ignore_archive=True).to_dict()),
                state="queued", message="", error_key="", action="", attempts=0)
            return
        message = "Already downloaded"
        fields: dict[str, Any] = {"state": "done", "message": message, "error_key": "", "action": "",
                                  "files_done": 0, "attempts": result.attempts, "finished": time.time()}
        if existing:
            self._last_files[job["id"]] = existing["filepath"]
            fields["title"] = job["title"] or existing["title"]
            fields["thumbnail"] = job["thumbnail"] or existing["thumbnail"]
        self._context.store.update_job(job["id"], **fields)
        self._summary = f"{VAULT_TITLE if vault_of(job) else fields.get('title') or job['title'] or job['url']}: {message}"

    def _existing_file(self, job: dict[str, Any], ids: list[str], there: bool = True) -> dict[str, Any] | None:
        """The library's newest file of this job's video, of the same type, that is still on disk (or, unless it
        has to be `there`, was).

        One in the file type asked for (an MKV, not the MP4 of the same video) comes first, after those that are there.
        """
        options = DownloadOptions.from_dict(json.loads(job["options_json"]))
        present = [record for record in self._context.store.history_of_video(job["site"], [*ids, job["source_id"]],
                                                                             job["url"])
                   if record["kind"] == options.kind and (not there or os.path.isfile(record["filepath"]))]
        wanted = f".{options.extension}" if options.extension else ""
        present.sort(key=lambda record: (bool(record["missing"]),
                                         bool(wanted) and not record["filepath"].lower().endswith(wanted)))
        return present[0] if present else None

    def _crashed(self, running: _Running, message: str) -> None:
        """The worker raised (a bug): record it instead of leaving the job running forever."""
        self._drain_files(running)
        self._take_updates(running)
        self._current.pop(running.job_id, None)
        self._numbers.pop(running.job_id, None)
        self._running.pop(running.job_id, None)
        self._snapshots.pop(running.job_id, None)
        job = self._context.store.job(running.job_id)
        # An error can name the download's file.
        write_log(f"Download {running.job_id} stopped unexpectedly"
                  + ("" if job is not None and is_unnamed(job) else f": {message}"), "critical")
        self._set_state(running.job_id, "failed", "Something went wrong inside the app. Try again; if it happens "
                        "again, turn on logs in Preferences and report it.", refresh=False)
        self._end_page_video(running.job_id)
        self.busyChanged.emit()
        self._after_change()

    def _set_state(self, job_id: int, state: str, message: str, refresh: bool = True) -> None:
        if self._context.store.job(job_id) is None:
            return
        self._context.store.update_job(job_id, state=state, message=message)
        if refresh:
            self._after_change()

    def _check_finished_queue(self) -> None:
        """Run the when-done action once nothing is left to do: not while the queue or a download is
        paused (Pause all, a full drive), only when every download has finished."""
        if self._running or not self._worked or self._paused:
            return
        if self._context.store.jobs(_WAITING + ("retry_wait", "paused")):
            return
        self._worked = False
        if self._when_done != "nothing":
            self.whenDoneCountdown.emit(self._when_done)

    # ── Timers ────────────────────────────────────────────────────────────

    def _on_tick(self) -> None:
        """Every few seconds: start scheduled jobs and follow speed-limit windows."""
        if self._hold_until and self._hold_until <= time.time():
            self.startNow()
            return
        now = time.time()
        for job in self._context.store.jobs(("scheduled",)):
            if job["not_before"] <= now:
                self._context.store.update_job(job["id"], state="queued")
        total = self._total_limit()
        if total != self._applied_limit and any(not r.live for r in self._running.values()):
            # A speed-limit window began or ended: restart downloads so they take the new limit
            # (they continue from their partial files).
            for running in self._running.values():
                if not running.live:
                    running.stop("restart")
        self._applied_limit = total
        self._after_change()

    def _refresh_running(self) -> None:
        """Copy running jobs' progress into the list, totals, and taskbar."""
        if not self._running:
            self._poll.stop()
            self._speed = 0.0
            waiting = self._paused and bool(self._context.store.jobs(_WAITING))
            self._taskbar.update(0.0 if waiting else None, PAUSED)
            self._keep_awake(False)
            self.changed.emit()
            return
        speeds, fractions = 0.0, []
        relist = False
        for job_id, running in list(self._running.items()):
            relist |= self._drain_files(running)
            if running.executor is None:
                continue
            relist |= self._take_updates(running)
            snap = running.executor.snapshot()
            self._snapshots[job_id] = snap
            speeds += snap.speed
            job = self._context.store.job(job_id)
            if job is None:
                continue
            # A playlist is named after itself, never after the video it is on.
            title = snap.playlist_title if source_of(job).is_collection else snap.title
            if not job["title"] and title:
                self._context.store.update_job(job_id, title=title, thumbnail=job["thumbnail"] or snap.thumbnail)
                job = self._context.store.job(job_id) or job
                relist = True
            active = active_items(snap)
            if self._current.get(job_id) != tuple(active):
                # The list moved on to another video: the one before shows how it ended.
                self._current[job_id] = tuple(active)
                relist = True
            total = int(job["items_total"] or 0) if job["items_total"] > 1 else 0
            counts = self._context.store.item_counts(job_id) if total else {}
            values = self._live_values(job, snap, counts, self._item_numbers(job_id, active) if total else [])
            fractions.append(max(values["progress"], 0.0))
            # A vault's total never goes back, as when a download starts over.
            self._furthest[job_id] = max(self._furthest.get(job_id, 0.0), fractions[-1])
            if relist:
                continue  # the whole list is rebuilt below
            self._model.update(job_key(job_id), values)
            for item_id, lane in active.items() if total else ():
                if self._model.row_of(entry_key(job_id, item_id)) >= 0:
                    self._model.update(entry_key(job_id, item_id), running_values(lane))
        if relist:
            self._sync_model()
        else:
            for vault, jobs in self._in_vaults.items():
                if any(job["id"] in self._running for job in jobs):
                    self._model.update(vault_key(vault), self._vault_row(vault))
        self._speed = speeds
        progress = sum(fractions) / len(fractions) if fractions else 0.0
        self._taskbar.update(progress, NORMAL if fractions else INDETERMINATE)
        self._keep_awake(True)
        self.changed.emit()

    def _keep_awake(self, on: bool) -> None:
        wanted = on and bool(load_settings().get("downloads", {}).get("keep_awake", True))
        if wanted != self._awake:
            power.keep_awake(wanted)
            self._awake = wanted

    def _after_change(self) -> None:
        if self._batching:
            self._batch_changed = True
            return
        self._pump()
        self._sync_model()
        self.changed.emit()

    def _sync_model(self) -> None:
        jobs = jobs_by_group(self._context.store.jobs())
        vaults = {job["id"]: vault_of(job) for job in jobs}
        waiting = next((job["id"] for job in jobs if job_group(job["state"]) == WAITING_GROUP), 0)
        self._in_vaults = {vault: [job for job in jobs if vaults[job["id"]] == vault] for vault in vaults.values() if vault}
        for vault in set(self._vault_saved) - set(self._in_vaults):
            del self._vault_saved[vault]
        loose = iter(self._blocks([job for job in jobs if not vaults[job["id"]]], waiting))
        rows: list[dict[str, Any]] = []
        shown: set[str] = set()
        for job in jobs:
            vault = vaults[job["id"]]
            if not vault:
                rows += next(loose)
            elif vault not in shown:
                # Where the first of its downloads would be. A locked vault's aren't in the list at all.
                shown.add(vault)
                rows.append(self._vault_row(vault))
                if vault in self._open_vaults:
                    for block in self._blocks(self._in_vaults[vault], waiting):
                        # Its files wait in a private folder for the vault only.
                        rows += [{**row, "inVault": True, "lastFile": "", "canRedownload": False} for row in block]
        self._shown_jobs = sum(row["rowType"] == "job" for row in rows)
        self._model.sync(rows)

    def _blocks(self, jobs: list[dict[str, Any]], waiting: int) -> list[list[dict[str, Any]]]:
        """The rows of each of these downloads, which are together in the list; `waiting` is the one that starts next."""
        groups = [job_group(job["state"]) for job in jobs]
        blocks: list[list[dict[str, Any]]] = []
        for place, job in enumerate(jobs):
            block = self._rows_of(job)
            blocks.append(block)
            if not block:
                continue
            # Move up and Move down stay inside the download's group (see move()).
            block[0]["canMoveUp"] = place > 0 and groups[place - 1] == groups[place]
            block[0]["canMoveDown"] = place + 1 < len(jobs) and groups[place + 1] == groups[place]
            # Download first: a waiting download not already next.
            block[0]["canFirst"] = groups[place] == WAITING_GROUP and job["id"] != waiting
        return blocks

    # ── Vaults ────────────────────────────────────────────────────────────

    def set_vaults(self, names: dict[str, str], unlocked: set[str]) -> None:
        """What gfgLock's vaults are called, and which are unlocked here: only those show their downloads."""
        if names == self._vault_names and unlocked == self._open_vaults:
            return
        hidden = self._open_vaults - unlocked
        self._vault_names, self._open_vaults = dict(names), frozenset(unlocked)
        self._sync_model()
        self.changed.emit()
        if hidden:
            self.vaultsHidden.emit()

    def _vault_name(self, vault: str) -> str:
        downloads = load_settings().get("downloads", {})
        chosen = str(downloads.get("vault_name") or "") if downloads.get("vault") == vault else ""
        return self._vault_names.get(vault) or chosen or "Vault"

    def _vault_row(self, vault: str) -> dict[str, Any]:
        jobs = self._in_vaults[vault]
        left_behind = sum(job["state"] == "done" and self._sealing[job["id"]] <= 0 for job in jobs)
        speed = sum(self._snapshots[job["id"]].speed for job in jobs
                    if job["id"] in self._running and job["id"] in self._snapshots)
        return vault_row(vault, self._vault_name(vault), jobs, self._vault_saved[vault],
                         {job["id"]: self._fraction(job) for job in jobs}, left_behind, speed, vault in self._open_vaults)

    def _fraction(self, job: dict[str, Any]) -> float:
        """How far a download got, also while it is paused."""
        if job["state"] == "done":
            return 1.0
        total = int(job["items_total"] or 0)
        counts = self._context.store.item_counts(job["id"]) if total > 1 else {}
        finished = sum(counts.get(state, 0) for state in FINISHED_ITEMS) / total if total > 1 else 0.0
        return max(self._furthest.get(job["id"], 0.0), finished)

    @Slot(str, result="QVariantList")
    def vaultJobs(self, vault: str) -> list[int]:
        """A vault's downloads in the list, by id only."""
        return [job["id"] for job in self._in_vaults.get(vault, [])]

    @Slot(str, str)
    def applyToVault(self, action: str, vault: str) -> None:
        """Pause, resume, or try again the vault's downloads that can be."""
        states = {"pause": PAUSABLE, "resume": RESUMABLE, "retry": TROUBLED}.get(action, ())
        self.applyToJobs(action, [job["id"] for job in self._in_vaults.get(vault, []) if job["state"] in states])

    def _rows_of(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        """A download's row, with its live progress, and its videos' rows when it is a playlist shown open. None
        for one whose files are all in the Trash."""
        store = self._context.store
        job_id = job["id"]
        if is_private(job) and job_id in self._page_videos:
            job = {**job, "title": str(self._page_videos[job_id].get("title") or job["title"])}
        if job["state"] == "done" and job_id not in self._last_files:
            last = store.last_file(job_id)
            if not last and not job["files_done"]:
                # "Already downloaded": its Play button plays the file the library has.
                existing = self._existing_file(job, [], there=False)
                last = existing["filepath"] if existing else ""
            self._last_files[job_id] = last
        options = json.loads(job["options_json"])
        kind = kind_of(options)
        # A list of one is shown as that one video.
        total = int(job["items_total"] or 0) if job["items_total"] > 1 else 0
        counts = store.item_counts(job_id) if total else {}
        expanded = self._expanded.get(job_id, total <= OPEN_UP_TO)
        last_file = self._last_files.get(job_id, "")
        record = self._last_record(job_id, last_file)
        if job["state"] == "done" and record is not None and record["missing"] and (
                not total or all(saved["missing"] for saved in store.history_for_job(job_id))):
            self._trashed.add(job_id)
            return []
        self._trashed.discard(job_id)
        row = job_row(job, self._context.site(job["site"]).label, last_file, counts, expanded,
                      options.get("kind", "video"), record if not total else None)
        if self._tools_coming and job["state"] == "queued":
            row["statusText"] = "Waiting for the download tools"
        snap = self._snapshots.get(job_id) if job_id in self._running else None
        active = active_items(snap) if snap is not None else {}
        items = store.job_items(job_id) if total and row["expanded"] else []
        if snap is not None:
            self._numbers.pop(job_id, None)  # the list may have changed: count again
            row.update(self._live_values(job, snap, counts, self._item_numbers(job_id, active) if total else []))
        row.update(videos_at_once_values(job, options, total))
        rows = [row]
        if row["expanded"]:
            saved = self._saved_records(job, items)
            noun_kind = "audio" if kind == "audio" else "video"
            rows += entries_by_group([entry_row(job, item, number, noun_kind, saved.get(item["item_id"]),
                                                active.get(item["item_id"]))
                                      for number, item in enumerate(items, start=1)])
        return rows

    def files_changed(self) -> None:
        """Saved files went from the disk, or came back: their downloads leave the list, or return to it."""
        self._last_files.clear()
        self._last_records.clear()
        self._sync_model()

    def trash_changed(self) -> None:
        """Files left the Trash for good: a download that was only there goes with its last one."""
        self._last_files.clear()
        self._last_records.clear()
        store = self._context.store
        over = [job["id"] for job in store.jobs(("done",)) if job["id"] in self._trashed and not store.last_file(job["id"])]
        self._forget_jobs(over)
        self._trashed.difference_update(over)
        self._sync_model()

    def _last_record(self, job_id: int, path: str) -> dict[str, Any] | None:
        """The library record of a download's last saved file, looked up once per file."""
        if not path:
            return None
        cached = self._last_records.get(job_id)
        if cached is None or cached[0] != path:
            cached = (path, self._context.store.history_for_path(path))
            self._last_records[job_id] = cached
        return cached[1]

    def _item_numbers(self, job_id: int, active: dict[str, Snapshot]) -> list[int]:
        """Where the videos now downloading are in their playlist, each asked of the store once."""
        known = self._numbers.setdefault(job_id, {})
        for item_id in active:
            if item_id not in known:
                known[item_id] = self._context.store.item_number(job_id, item_id)
        return [known[item_id] for item_id in active if known[item_id]]

    def _live_values(self, job: dict[str, Any], snap: Snapshot, counts: dict[str, int],
                     numbers: list[int]) -> dict[str, Any]:
        """A running download's row values: one video's progress, or a playlist's steady overall progress
        (`numbers` are the current videos' places in the list)."""
        total = int(job["items_total"] or 0)
        if total <= 1:
            values = running_values(snap)
            values["itemText"] = ""
            if not job["title"] and snap.phase in (PHASE_DOWNLOAD, PHASE_POST):
                values["title"] = untitled(job["url"], reading=False)
            return values
        kind = json.loads(job["options_json"]).get("kind", "video")
        return collection_values(snap, counts, total, kind, numbers)

    def _saved_records(self, job: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """The library record of each saved (or earlier downloaded) video of a playlist, by video ID: its
        file for Play, and its facts for its row."""
        store = self._context.store
        saved = {str(record["video_id"]): record for record in store.history_for_job(job["id"]) if record["video_id"]}
        earlier = [item["item_id"] for item in items if item["state"] == "archived" and item["item_id"] not in saved]
        if earlier:
            kind = DownloadOptions.from_dict(json.loads(job["options_json"])).kind
            for record in store.history_of_video(job["site"], earlier, ""):
                if record["kind"] == kind and str(record["video_id"]) not in saved:
                    saved[str(record["video_id"])] = record
        return saved

    # ── Lifetime ──────────────────────────────────────────────────────────

    def attach_window(self, hwnd: int) -> None:
        """Show overall progress on this window's taskbar button."""
        self._taskbar.attach(hwnd)

    def shutdown(self) -> None:
        """Stop running downloads; they resume next time the app starts (private ones go)."""
        self._poll.stop()
        self._tick.stop()
        for running in list(self._running.values()):
            running.stop("shutdown")
        self._runner.shutdown(10_000)
        self._quick_runner.shutdown(2000)
        self._describe_runner.shutdown(2000)
        for running in list(self._running.values()):
            try:
                self._drain_files(running)
                self._take_updates(running)
                self._settle(running, None)  # paused stays paused, removed ones go; the rest resumes
            except sqlite3.Error as error:  # the next start queues it again
                write_log(f"Download {running.job_id} couldn't be recorded on closing: {error}", "critical")
        self._running.clear()
        # What gfgLock doesn't finish in this time is settled at the next start (_finish_moves).
        self._vault_sealer.close(5.0)
        self._batching = True  # its last answers start and redraw nothing
        QCoreApplication.sendPostedEvents(self, QEvent.Type.MetaCall.value)
        try:
            self._drop_private_left()
            self._clear_last_session()
        except sqlite3.Error as error:  # the next start does it
            write_log(f"The list couldn't be tidied on closing: {error}", "critical")
        self._keep_awake(False)
        self._taskbar.close()


def _fix_for(failure: Failure, job: dict[str, Any]) -> str:
    """The button a failed download's row offers. The browser can't help with pictures, nor with a page
    that a private download doesn't name."""
    action = failure.category.action
    no_page = not job["url"] or json.loads(job["options_json"]).get("kind") == "photo"
    return "" if action == "open_browser" and no_page else action


def moving_note() -> Path:
    """Where the files on their way into a vault are noted."""
    return Path(paths.local_dir()) / "vault-moves.json"


def _vault_folder(saved: Path, group_title: str) -> str:
    """The vault folder a file goes into: its type's, and in it its playlist's or channel's."""
    extension = saved.suffix[1:].lower()
    base = "Pictures" if extension in IMAGE_EXTENSIONS else "Music" if extension in AUDIO_EXTENSIONS else "Videos"
    return f"{base}/{group_title.replace(' · ', '/')}" if group_title else base


def _files(count: int) -> str:
    """A count of files: "1 file", "3 files"."""
    return f"{count} file{'s' if count != 1 else ''}"
