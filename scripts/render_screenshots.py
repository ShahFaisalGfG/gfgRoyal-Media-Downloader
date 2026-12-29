"""Render the app's window offscreen in each of its main states, as PNG files.

Used to check the layout at small and large sizes in both themes, and to refresh the README's
screenshots. Nothing touches your settings, library, or downloads, and nothing contacts a site: the
app runs on temporary folders filled with made-up downloads and drawn thumbnails.

    python scripts/render_screenshots.py --readme
    python scripts/render_screenshots.py --out build/renders --size 820x560 --theme light --theme dark
    python scripts/render_screenshots.py --only library --only about

--readme renders the screenshots README.md shows into screenshots/, under the names it uses: a name
ending in _dark is the dark theme, any other the light one.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

os.environ["QT_QPA_PLATFORM"] = "offscreen"
# The offscreen platform finds no fonts unless it is told where Windows keeps them.
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPolygonF  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression  # noqa: E402
from PySide6.QtQuick import QQuickWindow  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gfgmd.core.blockers import BlockerSource, Update  # noqa: E402
from gfgmd.services.gfglock import Overview  # noqa: E402
from gfgmd.services.web_page import WebViewError  # noqa: E402
from gfgmd.utils import paths  # noqa: E402
from gfgmd.utils.paths import file_url  # noqa: E402

SETTLE_S = 0.4
# Preferences' sections, as file-name parts, in the window's order.
PREFERENCES = ("general", "downloads", "video", "audio", "speed", "network", "subscriptions", "tools", "updates")
# Every state rendered, in order; each is saved as <state><suffix>.png.
STATES = ("downloads_empty", "downloads", "search", "options", "options_playlist", "browser", "library",
          "subscriptions", "signins", "vaults", "vault_files", "about", *(f"preferences_{name}" for name in PREFERENCES))
README = ROOT / "README.md"
README_SHOTS = ROOT / "screenshots"
README_SIZE = (1100, 720)
MB = 1024 * 1024
# Thumbnails: the two colors each is drawn with.
ART = {"lake": ("#0ea5e9", "#1e3a8a"), "dunes": ("#f59e0b", "#9d174d"), "forest": ("#34d399", "#14532d"),
       "night": ("#8b5cf6", "#1e1b4b"), "coast": ("#f472b6", "#312e81"), "snow": ("#cbd5e1", "#475569"),
       "ember": ("#fb7185", "#7f1d1d"), "reef": ("#2dd4bf", "#134e4a")}


def _art_url(name: str) -> str:
    return f"https://example.com/{name}.jpg"


def _draw_art(name: str, path: Path, size: tuple[int, int] = (640, 360)) -> None:
    """A made-up landscape in the colors of ART[name]."""
    top, bottom = (QColor(color) for color in ART[name])
    width, height = size
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    sky = QLinearGradient(0, 0, 0, height)
    sky.setColorAt(0, top)
    sky.setColorAt(1, bottom)
    painter.fillRect(0, 0, width, height, sky)
    painter.setPen(QColor(0, 0, 0, 0))
    painter.setBrush(QColor(255, 255, 255, 200))
    painter.drawEllipse(QPointF(width * 0.72, height * 0.3), height * 0.11, height * 0.11)
    for base, peak, shade in ((0.62, 0.34, 70), (0.8, 0.5, 120)):
        ridge = [QPointF(0, height), QPointF(0, height * base)]
        ridge += [QPointF(width * x, height * (peak if i % 2 else base)) for i, x in enumerate((0.15, 0.3, 0.5, 0.68, 0.85))]
        ridge += [QPointF(width, height * peak), QPointF(width, height)]
        painter.setBrush(QColor(0, 0, 0, shade))
        painter.drawPolygon(QPolygonF(ridge))
    painter.end()
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(str(path), "JPG")  # type: ignore[call-overload]


def _settle(seconds: float = SETTLE_S) -> None:
    """Let Qt deliver queued signals, run timers, and lay out for a moment."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def _no_blockers(_root: Path, _cancel: Any = None) -> Update:
    """In place of downloading the ad blockers, which a drawn window has no use for."""
    return Update()


def _no_browser(*_args: Any, **_options: Any) -> Any:
    """In place of the Browser's engine: no drawn window opens a page."""
    raise WebViewError("no browser in a drawn window")


class Renderer:
    """Builds the app's controllers and window the way app.py does, on temporary folders."""

    def __init__(self, folder: Path, theme: str) -> None:
        paths._data_dir, paths._local_dir = str(folder / "data"), str(folder / "local")
        for name in ("data", "local", "Videos", "Music", "Pictures"):
            (folder / name).mkdir(parents=True, exist_ok=True)
        self.folder = folder
        from gfgmd import app as app_module
        from gfgmd.controllers import queue_ctrl as queue_module
        from gfgmd.controllers.analyze_ctrl import AnalyzeController
        from gfgmd.controllers.app_ctrl import AppController
        from gfgmd.controllers.blockers_ctrl import BlockersController
        from gfgmd.controllers.browser_ctrl import BrowserController
        from gfgmd.controllers.extension_ctrl import ExtensionController
        from gfgmd.controllers.library_ctrl import LibraryController
        from gfgmd.controllers.player_ctrl import PlayerController
        from gfgmd.controllers.prefs_ctrl import PrefsController
        from gfgmd.controllers.search_ctrl import SearchController
        from gfgmd.controllers.signins_ctrl import SignInsController
        from gfgmd.controllers.history_ctrl import HistoryController
        from gfgmd.controllers.speed_dial_ctrl import SpeedDialController
        from gfgmd.controllers.subscriptions_ctrl import SubscriptionsController
        from gfgmd.controllers.tools_ctrl import ToolsController
        from gfgmd.controllers.update_ctrl import UpdateController
        from gfgmd.controllers.vault_ctrl import VaultController
        from gfgmd.controllers.vault_files_ctrl import VaultFilesController
        from gfgmd.services.context import AppContext
        from gfgmd.services.notifier import Notifier
        from gfgmd.services.thumbnails import ThumbnailCache, cache_file
        from gfgmd.services.tool_manager import ToolManager
        from gfgmd.ui.window_chrome import WindowChrome
        from gfgmd.utils import settings

        settings._cache = None  # an earlier theme's settings
        self.context = AppContext()
        for name in ART:
            _draw_art(name, cache_file(Path(self.context.thumbnails_dir), _art_url(name)))
        manager = ToolManager(self.context)
        # No download starts: the made-up ones only show.
        queue_module.QueueController._on_tick = lambda _self: None  # type: ignore[method-assign]
        self.queue = queue_module.QueueController(self.context, manager, Notifier(lambda: None, lambda _path: None))
        self.prefs = PrefsController(self.context)
        self.prefs.saveSettings({"theme": theme, "downloads.folder": str(folder / "Videos"),
                                 "downloads.audio_folder": str(folder / "Music"),
                                 "downloads.photo_folder": str(folder / "Pictures")})
        self.app_ctrl = AppController()
        self.analyze = AnalyzeController(self.context, self.queue)
        self.search = SearchController(self.context)
        self.library = LibraryController(self.context)
        self.subscriptions = SubscriptionsController(self.context, self.queue, Notifier(lambda: None, lambda _path: None))
        self.sign_ins = SignInsController(self.context)
        self.blockers = BlockersController(self.context, lambda: True, source=BlockerSource(2, lambda _root: [], _no_blockers))
        self.browser = BrowserController(self.context, self.analyze, self.sign_ins, self.blockers, make_browser=_no_browser)
        self.tools = ToolsController(manager)
        self.extension = ExtensionController()
        self.vault = VaultController()
        self.vault.refresh = lambda: None  # type: ignore[method-assign]  # never asks this PC's gfgLock
        self.vault_files = VaultFilesController(self.context, self.vault)
        controllers: dict[str, QObject] = {
            "appController": self.app_ctrl, "prefsController": self.prefs, "queueController": self.queue,
            "analyzeController": self.analyze, "browserController": self.browser,
            "historyController": HistoryController(self.context),
            "speedDialController": SpeedDialController(self.context, fetch=lambda _address, _target: False),
            "searchController": self.search, "libraryController": self.library, "extensionController": self.extension,
            "subscriptionsController": self.subscriptions, "signInsController": self.sign_ins,
            "blockersController": self.blockers, "toolsController": self.tools, "updateController": UpdateController(app_module._update_config()),
            "thumbnails": ThumbnailCache(Path(self.context.thumbnails_dir)),
            "playerController": PlayerController(self.context), "vaultController": self.vault,
            "vaultFiles": self.vault_files,
            "notifier": Notifier(lambda: None, lambda _path: None), "windowChrome": WindowChrome(),
        }
        self._controllers = controllers  # QML's context properties hold only weak references
        self._show_tools()
        self.engine = QQmlApplicationEngine()
        for name, controller in controllers.items():
            self.engine.rootContext().setContextProperty(name, controller)
        qml = ROOT / "gfgmd" / "qml"
        self.engine.addImportPath(str(qml))
        self.engine.load(str(qml / "main.qml"))
        if not self.engine.rootObjects():
            raise RuntimeError("main.qml failed to load")
        self.window: QQuickWindow = self.engine.rootObjects()[0]  # type: ignore[assignment]
        self.window.show()
        self.app_ctrl.previewTheme(theme)
        # The pages and Preferences that main.qml builds after the window shows, all at once here.
        for loader in self.window.findChildren(QObject):
            if loader.metaObject().className().startswith("LaterLoader"):
                loader.setProperty("needed", True)
                if loader.property("item") is None:
                    raise RuntimeError(f"{loader.property('source').toString()} failed to load")
        _settle()

    # ── Made-up contents ──────────────────────────────────────────────────

    def _show_tools(self) -> None:
        """Every download tool installed and up to date."""
        versions = {"yt-dlp": "2026.12.02", "ffmpeg": "8.0.1", "ffprobe": "8.0.1", "deno": "2.6.0",
                    "gallery-dl": "1.31.1", "spotdl": "4.4.3"}
        self.tools._read_state = lambda: None  # type: ignore[method-assign]
        self.tools._missing, self.tools._missing_extras = [], []
        self.tools._set_rows([{"name": name, "version": version, "origin": "managed", "path": f"C:\\Tools\\{name}.exe",
                               "canRollBack": name == "yt-dlp"} for name, version in versions.items()])
        self.tools.refresh = lambda: None  # type: ignore[method-assign]

    def _file(self, kind: str, name: str) -> str:
        """An empty file standing in for a download."""
        path = self.folder / {"audio": "Music", "photo": "Pictures"}.get(kind, "Videos") / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        return str(path)

    def _saved(self, kind: str, name: str, art: str, **fields: Any) -> str:
        path = self._file(kind, name)
        self.context.store.add_history(path, kind=kind, title=fields.pop("title", Path(name).stem), site="youtube",
                                       thumbnail=_art_url(art), **fields)
        return path

    def fill_library(self) -> None:
        """A few videos, songs, pictures, and a playlist."""
        now = time.time()
        self._saved("video", "Crossing the Blue Lake (1080p).mp4", "lake", title="Crossing the Blue Lake",
                    uploader="Slow Trails", height=1080, duration=742, size=212 * MB, finished=now - 60, subtitles=1)
        self._saved("audio", "Night Drive.mp3", "night", title="Night Drive", uploader="Violet Hour", duration=221,
                    size=8 * MB, finished=now - 120, lyrics=1)
        for position, (title, art) in enumerate((("Dunes at dawn", "dunes"), ("The old forest", "forest"),
                                                 ("A coast in winter", "snow")), start=1):
            self._saved("video", f"Places worth seeing/{title}.mp4", art, title=title, uploader="Slow Trails", height=1080,
                        duration=480 + 97 * position, size=(140 + 23 * position) * MB, finished=now - 3600 - position,
                        group_key="playlist:places", group_title="Places worth seeing", position=position)
        self._saved("video", "Cooking over a campfire (2160p).mp4", "forest", title="Cooking over a campfire",
                    uploader="Field Kitchen", height=2160, duration=1264, size=1430 * MB, finished=now - 90_000)
        self._saved("audio", "Tidal.m4a", "reef", title="Tidal", uploader="Marlow", duration=187, size=6 * MB,
                    finished=now - 180_000)
        self.library.reload()

    def fill_downloads(self) -> None:
        """Downloads in each state: downloading, part of a playlist, waiting, failed, and finished."""
        from gfgmd.core.options import DownloadOptions
        from gfgmd.core.progress import PHASE_DOWNLOAD, Snapshot

        store, queue = self.context.store, self.queue

        def add(title: str, art: str, state: str, kind: str = "video", source: str = "video",
                items: list[dict[str, Any]] | None = None, message: str = "") -> int:
            options = DownloadOptions(kind=kind).to_dict()  # type: ignore[arg-type]
            job_id = store.add_job(f"https://www.youtube.com/watch?v={art}", source, art, "youtube", options,
                                   str(self.folder / "Videos"), title=title, thumbnail=_art_url(art), items=items)
            store.update_job(job_id, state=state, message=message)
            return job_id

        def run(job_id: int, snapshot: Snapshot) -> None:
            from gfgmd.controllers.queue_ctrl import _Running
            queue._running[job_id] = _Running(job_id, "", "youtube", False)
            queue._snapshots[job_id] = snapshot

        run(add("Mountain railways of the north", "snow", "running"),
            Snapshot(stage="Downloading video", phase=PHASE_DOWNLOAD, downloaded=164 * MB, total=268 * MB, speed=11.4 * MB,
                     eta=9, item_fraction=0.61, overall=0.61))
        songs = [{"id": f"song{i}", "index": i, "title": title, "duration": 180 + 9 * i, "thumbnail": _art_url(art)}
                 for i, (title, art) in enumerate((("Night Drive", "night"), ("Tidal", "reef"), ("Glasshouse", "coast"),
                                                   ("Ember Road", "ember")), start=1)]
        album = add("Violet Hour - Afterglow", "night", "running", kind="audio", source="playlist", items=songs)
        store.set_item_state(album, "song1", "done")
        run(album, Snapshot(stage="Downloading audio", phase=PHASE_DOWNLOAD, item_id="song2", item_index=2, item_count=4,
                            items_done=1, downloaded=3 * MB, total=5 * MB, speed=4.2 * MB, eta=1, item_fraction=0.58,
                            overall=0.4))
        add("How glass is made", "coast", "queued")
        add("A members-only talk", "forest", "failed", message="This video is private. Sign in with an account that can watch it.")
        done = add("Street food at night", "ember", "done")
        path = self._saved("video", "Street food at night (1080p).mp4", "ember", title="Street food at night",
                           uploader="Field Kitchen", height=1080, duration=918, size=264 * MB, job_id=done)
        queue._last_files[done] = path
        queue._sync_model()
        queue.changed.emit()

    def fill_search(self) -> None:
        """A finished search."""
        from gfgmd.core.search import SearchResult

        self.search._shown, self.search._query = True, "mountain railways"
        for i, (title, channel, art) in enumerate((("Mountain railways of the north", "Slow Trails", "snow"),
                                                   ("The steepest railway in the world", "Rail Days", "forest"),
                                                   ("Riding the coast line", "Rail Days", "coast"),
                                                   ("Sleeper train across the desert", "Slow Trails", "dunes"))):
            self.search._add(self.search._number, SearchResult(f"r{i}", title, f"https://www.youtube.com/watch?v=r{i}",
                                                               _art_url(art), channel, 640.0 + 91 * i, 48_200 * (i + 2)))
        self.search.changed.emit()

    def show_options(self, playlist: bool) -> None:
        """Download options for a video, or for a playlist."""
        from gfgmd.controllers.analyze_ctrl import _Read
        from gfgmd.core.analyze import Analysis, Chapter, Entry
        from gfgmd.core.sources import source_from_url

        link = "https://www.youtube.com/playlist?list=PLmade0up0list00" if playlist else "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        source = source_from_url(link)
        if playlist:
            entries = [Entry(f"v{i}", title, i, 480 + 97 * i, f"https://www.youtube.com/watch?v=v{i}", thumbnail=_art_url(art))
                       for i, (title, art) in enumerate((("Dunes at dawn", "dunes"), ("The old forest", "forest"),
                                                         ("A coast in winter", "snow"), ("Reef at low tide", "reef")), start=1)]
            result = Analysis("playlist", "Places worth seeing", "Youtube", link, "Slow Trails", _art_url("dunes"), entries=entries)
        else:
            result = Analysis("video", "Mountain railways of the north", "Youtube", link, "Slow Trails", _art_url("snow"),
                              duration=1284, heights=[2160, 1440, 1080, 720, 480, 360], subtitle_langs=["en", "fr"],
                              language="en", size_estimate=268 * MB,
                              height_sizes={2160: 1430 * MB, 1440: 720 * MB, 1080: 268 * MB, 720: 141 * MB,
                                            480: 80 * MB, 360: 46 * MB},
                              chapters=[Chapter("The climb", 0, 400), Chapter("The summit", 400, 1284)])
        read = _Read(link, source, (link, 0), playlist, finished_at=time.monotonic(), result=result,
                     entries=list(result.entries))
        self.analyze._reads[read.key] = read
        self.analyze._link = link
        self.analyze._show(read)
        self.run_js("downloads.optionsOpen = true")

    def fill_accounts(self) -> None:
        """Two subscriptions, two sign-ins, and three vaults."""
        store = self.context.store
        for title, count in (("Slow Trails", 2), ("Field Kitchen", 0)):
            sub = store.add_subscription(f"https://www.youtube.com/@{title.replace(' ', '')}", title, "youtube",
                                         {"kind": "video"}, str(self.folder / "Videos"), 6, True, None, time.time() + 9000)
            store.update_subscription(sub, last_check=time.time() - 3000, new_count=count)
        store.save_account("youtube", "YouTube", "browser", ["youtube.com"], "chrome", time.time() + 86_400 * 90)
        store.save_account("vimeo", "Vimeo", "file", ["vimeo.com"])
        for controller in (self.subscriptions, self.sign_ins):
            controller._sync()
        self.vault._state = "ready"
        self.vault._read_at = time.monotonic()
        vault_dir = self._vault_folder()
        self.vault._overview = Overview([
            {"vault_id": "1", "name": "Trips", "folder": "C:\\Vaults\\Trips", "open": True, "found": True,
             "takes_locked_files": True, "mode": "folder", "path": str(vault_dir), "files": 8, "size": 912 * MB,
             "minutes": 60, "seconds_left": 3600},
            {"vault_id": "2", "name": "Downloads", "folder": "C:\\Vaults\\Downloads", "open": False, "found": True,
             "takes_locked_files": True, "waiting_files": 3},
            {"vault_id": "3", "name": "Documents", "folder": "C:\\Vaults\\Documents", "open": False, "found": True,
             "takes_locked_files": False}])
        self.vault._tell()

    def _vault_folder(self) -> Path:
        """What the open vault holds: folders, videos, a song, a picture, and a document."""
        folder = self.folder / "Vault"
        for name in ("Alps", "Coast"):
            (folder / name).mkdir(parents=True, exist_ok=True)
        for name, size in (("Sunrise above the lake.mp4", 184), ("Night drive.mp4", 312), ("Waves.mp3", 6), ("Packing list.pdf", 1)):
            with open(folder / name, "wb") as file:
                file.truncate(size * MB)
        _draw_art("coast", folder / "Harbour.jpg")
        return folder

    def open_vault(self) -> None:
        """The open vault's files, with a picture for each video."""
        self.vault_files.open("1")
        _settle()
        for name, art in (("Sunrise above the lake.mp4", "lake"), ("Night drive.mp4", "night")):
            path = str(self.folder / "Vault" / name)
            self.vault_files._pictures[path] = ""
            _draw_art(art, self.folder / f"{art}.jpg")
            self.vault_files._picture_found(path, file_url(str(self.folder / f"{art}.jpg")))
        _settle()

    # ── The window ────────────────────────────────────────────────────────

    def run_js(self, script: str, scope: QObject | None = None) -> Any:
        """Run JavaScript where an object's QML was written (main.qml's when none is given), which reaches its ids."""
        target = scope or self.window
        expression = QQmlExpression(QQmlEngine.contextForObject(target), target, script)
        value, _undefined = expression.evaluate()  # type: ignore[misc]
        if expression.hasError():
            raise RuntimeError(expression.error().toString())
        _settle()
        return value

    def resize(self, width: int, height: int) -> None:
        """Give the window a size; a large one stands in for maximized."""
        self.window.setWidth(width)
        self.window.setHeight(height)
        _settle()

    def save(self, path: Path, window: QQuickWindow | None = None) -> None:
        """Render a window (the main one unless told otherwise) and save it."""
        _settle()
        path.parent.mkdir(parents=True, exist_ok=True)
        if not (window or self.window).grabWindow().save(str(path)):
            raise OSError(f"couldn't save {path}")
        print(path)

    def preferences(self) -> QQuickWindow:
        """The Preferences window, opened."""
        self.run_js("mainWin.openPreferences()")
        for window in QApplication.topLevelWindows():
            if isinstance(window, QQuickWindow) and window.title().endswith("Preferences") and window.isVisible():
                return window
        raise RuntimeError("Preferences didn't open")

    def close(self) -> None:
        """Let go of the window, the controllers, and the library's file."""
        self.window.close()
        self.engine.deleteLater()
        for controller in self._controllers.values():
            shutdown = getattr(controller, "shutdown", None)
            if shutdown is not None and controller is not self.queue:
                shutdown()
        self.queue._running.clear()
        self.queue.shutdown()
        self._controllers.clear()
        # Only the engine: other objects waiting to be deleted, as other tests leave, are not this one's to delete.
        QCoreApplication.sendPostedEvents(self.engine, QEvent.Type.DeferredDelete)
        _settle()
        self.context.close()


def render(out: Path, sizes: list[tuple[int, int]], themes: list[str], only: list[str]) -> None:
    """Render the states at every size and theme into out, as <state>_<theme>_<width>x<height>.png."""
    (ROOT / "build").mkdir(exist_ok=True)
    for theme in themes:
        for width, height in sizes:
            suffix = f"_{theme}_{width}x{height}"
            with tempfile.TemporaryDirectory(prefix="render-", dir=ROOT / "build", ignore_cleanup_errors=True) as temp:
                renderer = Renderer(Path(temp), theme)
                try:
                    renderer.resize(width, height)
                    _render_states(renderer, only or list(STATES), lambda state: out / f"{state}{suffix}.png")
                finally:
                    renderer.close()


def _render_states(renderer: Renderer, wanted: list[str], path: Callable[[str], Path]) -> None:
    """Render each wanted state, filling the window as the states go."""

    def shot(state: str) -> None:
        assert state in STATES, state
        if state in wanted:
            renderer.save(path(state))

    shot("downloads_empty")
    renderer.fill_downloads()
    shot("downloads")
    renderer.fill_search()
    shot("search")
    renderer.search.close()
    if "options" in wanted:
        renderer.show_options(playlist=False)
        shot("options")
    if "options_playlist" in wanted:
        renderer.show_options(playlist=True)
        shot("options_playlist")
    renderer.run_js("downloads.optionsOpen = false")
    renderer.analyze.clear()

    renderer.fill_library()
    renderer.fill_accounts()
    for page, state in enumerate(("browser", "library", "subscriptions", "signins", "vaults"), start=1):
        renderer.run_js(f"mainWin.page = {page}")
        shot(state)
    if "vault_files" in wanted:
        renderer.open_vault()
        shot("vault_files")
        renderer.vault_files.close()
    renderer.run_js("mainWin.page = 0")
    if "about" in wanted:
        renderer.run_js("aboutDialog.open()")
        shot("about")
        renderer.run_js("aboutDialog.close()")
    if any(state.startswith("preferences_") for state in wanted):
        window = renderer.preferences()
        nav = next(obj for obj in window.findChildren(QObject) if obj.metaObject().className().startswith("QQuickListView")
                   and obj.property("count") == len(PREFERENCES))
        for index, name in enumerate(PREFERENCES):
            if f"preferences_{name}" in wanted:
                nav.setProperty("currentIndex", index)
                renderer.save(path(f"preferences_{name}"), window)
        window.close()


def readme_shots(readme: Path = README) -> dict[str, tuple[str, str]]:
    """The screenshots readme shows, as {file name: (state, theme)}; a "_dark" name is the dark theme."""
    shots = {}
    for name in re.findall(r"\./screenshots/([\w-]+)\.png", readme.read_text(encoding="utf-8")):
        state = name.removesuffix("_dark")
        if state not in STATES:
            raise SystemExit(f"{readme.name} shows screenshots/{name}.png, but there is no state named {state} "
                             f"(the states: {', '.join(STATES)})")
        shots[f"{name}.png"] = (state, "dark" if name.endswith("_dark") else "light")
    return shots


def render_readme() -> None:
    """Render the screenshots README.md shows into screenshots/, under the names it uses."""
    shots = readme_shots()
    themes = [theme for theme in ("light", "dark") if any(shot[1] == theme for shot in shots.values())]
    width, height = README_SIZE
    (ROOT / "build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="readme-", dir=ROOT / "build") as temp:
        render(Path(temp), [README_SIZE], themes, sorted({state for state, _theme in shots.values()}))
        README_SHOTS.mkdir(exist_ok=True)
        for name, (state, theme) in shots.items():
            shutil.copyfile(Path(temp) / f"{state}_{theme}_{width}x{height}.png", README_SHOTS / name)
            print(README_SHOTS / name)


def _size(text: str) -> tuple[int, int]:
    width, _, height = text.lower().partition("x")
    return int(width), int(height)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--readme", action="store_true",
                        help=f"render the screenshots README.md shows into screenshots/ ({README_SIZE[0]}x{README_SIZE[1]})")
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "renders", help="folder for the PNG files")
    parser.add_argument("--size", type=_size, action="append", help="window size, such as 820x560 (repeatable)")
    parser.add_argument("--theme", choices=("light", "dark"), action="append", help="theme (repeatable)")
    parser.add_argument("--only", choices=STATES, action="append", metavar="STATE", help="a state to render (repeatable)")
    args = parser.parse_args()
    if args.readme and (args.size or args.theme or args.only or args.out != parser.get_default("out")):
        parser.error("--readme takes its size, themes, and states from README.md; leave out the other options")
    QQuickStyle.setStyle("GfgmdStyle")  # as app.py: Material with the app's own tooltip
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    # The offscreen platform's font list names Windows' variable Segoe UI differently; its static
    # sibling looks the same at these sizes.
    QFont.insertSubstitution("Segoe UI Variable Text", "Segoe UI")
    if args.readme:
        render_readme()
    else:
        render(args.out, args.size or [README_SIZE], args.theme or ["light"], args.only or [])
    sys.stdout.flush()
    # Worker threads of the controllers have nothing left to finish.
    if sys.platform == "win32":  # os._exit can hang there while Windows unloads the libraries
        ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), 0)
    os._exit(0)


if __name__ == "__main__":
    main()
