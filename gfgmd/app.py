# app.py - application entry point: QApplication + QQmlApplicationEngine, tray, and launch hand-off

from __future__ import annotations

import os
import sqlite3
import sys
import traceback
from pathlib import Path
from types import TracebackType
from typing import Any, Optional, cast

from PySide6.QtCore import QMetaObject, QSize
from PySide6.QtGui import QAction, QGuiApplication, QIcon, QWindow
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from gfgmd.config.defaults import AppInfo
from gfgmd.core import web
from gfgmd.core.locks import FileLock
from gfgmd.core.lyrics import fetch_json
from gfgmd.core.platform import set_responsive
from gfgmd.core.public_pages import WebPages
from gfgmd.core.quick_info import fetch_json as oembed_fetch
from gfgmd.core.secure_dns import proxy_for
from gfgmd.core.sources import likely_media
from gfgmd.core.store import LibraryError, trouble_text
from gfgmd.core.youtube import fetch as youtube_fetch
from gfgmd.services import autostart
from gfgmd.services.companion import cookies_from_extension
from gfgmd.system import ON_WINDOWS, hold_app_marks, release_app_marks, restore_environment
from gfgmd.system.desktop import QuitSignals, dialog_arguments, prepare_app
from gfgmd.ui.boot_thread import BootThread
from gfgmd.ui.splash_screen import SplashScreen
from gfgmd.ui.window_chrome import WindowChrome, mica_available
from gfgmd.utils.helpers import resource_path
from gfgmd.utils.install_choices import apply_install_choices
from gfgmd.utils.logging import write_log
from gfgmd.utils.paths import local_dir
from gfgmd.utils.self_test import run_self_test
from gfgmd.utils.settings import load_settings
from gfgmd.utils.single_instance import LaunchRequest, SingleInstance

_SELF_TEST_FLAG = "--self-test"
_LINKS_MODE = "links"
_SIGNIN_MODE = "signin"
# What the start-up failure dialog says; the details go to the log.
_START_FAILED = ("Some of the app's files are missing or damaged. Install the newest version of the app, "
                 "then try again.")
_ALREADY_OPEN = f"{AppInfo.APP_NAME} is already open but can't be reached. Close it, then try again."
_LIBRARY_S = 15.0  # a copy that is closing lets go of the library within this time
# Images loaded outside QML; the self-test checks they are bundled.
SPLASH_LOGO = "gfgmd/assets/icons/Square310x310Logo.scale-100.png"
WINDOW_ICONS = {size: f"gfgmd/assets/icons/Square44x44Logo.targetsize-{size}.png" for size in (16, 32, 48, 256)}


def _links_in(arguments: list[str]) -> list[str]:
    """Web links given on the command line (a browser or a shortcut can pass them)."""
    return [arg for arg in arguments if arg.startswith(("https://", "http://"))]


def _switch_kind(settings: dict[str, Any]) -> str:
    """The Video | Audio switch's choice, which links from outside the link box download as."""
    return "audio" if settings.get("downloads", {}).get("kind") == "audio" else "video"


class _Startup:
    """Owns the splash and boot thread, then builds the window, tray, and controllers."""

    def __init__(self, app: QApplication, instance: SingleInstance, background: bool, links: list[str]) -> None:
        self._app = app
        self._instance = instance
        self._background = background
        self._links = links
        self._engine: Optional[QQmlApplicationEngine] = None
        self._controllers: dict[str, Any] = {}
        self._context: Any = None
        self._saved_files: Any = None
        self._tray: Optional[QSystemTrayIcon] = None
        self._tray_menu: Optional[QMenu] = None
        self._root: Optional[QWindow] = None
        self._applied: dict[str, Any] = {}
        self._last_clipboard = ""

        self._splash = SplashScreen(resource_path(SPLASH_LOGO))
        if not background:
            self._splash.show()
        self._boot = BootThread()
        self._boot.stage_changed.connect(self._splash.set_stage)
        self._boot.boot_ready.connect(self._on_ready)
        self._boot.boot_failed.connect(self._on_failed)
        self._boot.start()

    def _on_ready(self) -> None:
        """Build the controllers, window, and tray once boot has finished."""
        try:
            from gfgmd.controllers.analyze_ctrl import AnalyzeController
            from gfgmd.controllers.app_ctrl import AppController
            from gfgmd.controllers.blockers_ctrl import BlockersController
            from gfgmd.controllers.browser_ctrl import BrowserController
            from gfgmd.controllers.extension_ctrl import ExtensionController
            from gfgmd.controllers.history_ctrl import HistoryController
            from gfgmd.controllers.library_ctrl import LibraryController
            from gfgmd.controllers.player_ctrl import PlayerController
            from gfgmd.controllers.prefs_ctrl import PrefsController
            from gfgmd.controllers.queue_ctrl import QueueController
            from gfgmd.controllers.search_ctrl import SearchController
            from gfgmd.controllers.signins_ctrl import SignInsController
            from gfgmd.controllers.speed_dial_ctrl import SpeedDialController
            from gfgmd.controllers.subscriptions_ctrl import SubscriptionsController
            from gfgmd.controllers.tools_ctrl import ToolsController
            from gfgmd.controllers.update_ctrl import UpdateController
            from gfgmd.controllers.vault_ctrl import VaultController
            from gfgmd.controllers.vault_files_ctrl import VaultFilesController
            from gfgmd.services.context import AppContext
            from gfgmd.services.notifier import Notifier
            from gfgmd.services.saved_files import SavedFiles
            from gfgmd.services.thumbnails import ThumbnailCache
            from gfgmd.services.tool_manager import ToolManager

            self._app.setWindowIcon(_load_icon())
            context = AppContext()
            manager = ToolManager(context)
            app_ctrl = AppController()
            notifier = Notifier(self._show_window, app_ctrl.revealFile)
            prefs_ctrl = PrefsController(context)
            tools_ctrl = ToolsController(manager)
            player_ctrl = PlayerController(context)
            queue_ctrl = QueueController(context, manager, notifier, lyrics_fetch=fetch_json,
                                         release_player=player_ctrl.release_files, quick_fetch=oembed_fetch,
                                         pages=WebPages())
            analyze_ctrl = AnalyzeController(context, queue_ctrl, quick_fetch=oembed_fetch, youtube_fetch=youtube_fetch,
                                             pages=WebPages())
            signins_ctrl = SignInsController(context)
            blockers_ctrl = BlockersController(context, manager.hold_updates)
            browser_ctrl = BrowserController(context, analyze_ctrl, signins_ctrl, blockers_ctrl)
            speed_dial_ctrl = SpeedDialController(context)
            history_ctrl = HistoryController(context)
            history_ctrl.cleared.connect(browser_ctrl.forget_closed)
            search_ctrl = SearchController(context, quick_fetch=oembed_fetch)
            library_ctrl = LibraryController(context, release_files=queue_ctrl.release_files)
            subs_ctrl = SubscriptionsController(context, queue_ctrl, notifier)
            extension_ctrl = ExtensionController()
            vault_ctrl = VaultController()
            vault_files_ctrl = VaultFilesController(context, vault_ctrl, release_files=player_ctrl.release_matching)
            player_ctrl.is_private = vault_files_ctrl.holds
            player_ctrl.share_private = vault_files_ctrl.share
            update_ctrl = UpdateController(_update_config())
            update_ctrl.set_busy_sources([queue_ctrl])
            thumbnails = ThumbnailCache(context.thumbnails_dir, ffmpeg=lambda: context.tool_paths().get("ffmpeg", ""))

            prefs_ctrl.settingsChanged.connect(update_ctrl.preferencesChanged)
            prefs_ctrl.settingsChanged.connect(browser_ctrl.preferencesChanged)
            prefs_ctrl.settingsChanged.connect(blockers_ctrl.preferencesChanged)
            prefs_ctrl.settingsChanged.connect(self._apply_preferences)
            player_ctrl.videoRequested.connect(browser_ctrl.pausePlayers)  # one of them plays at a time
            player_ctrl.audioRequested.connect(browser_ctrl.pausePlayers)
            queue_ctrl.settingsSaved.connect(prefs_ctrl.reload)
            queue_ctrl.fileSaved.connect(library_ctrl.file_saved)
            vault_ctrl.changed.connect(lambda: queue_ctrl.set_vaults(vault_ctrl.names(), vault_ctrl.unlocked_here()))
            queue_ctrl.vaultsHidden.connect(thumbnails.forget_private)
            queue_ctrl.filesRemoved.connect(library_ctrl.reload)
            queue_ctrl.signInNeeded.connect(lambda site: app_ctrl.notice.emit(
                f"A download needs you to sign in to {context.site(site).label}. Open Sign-ins to sign in."))
            # A stale browser-window sign-in is re-read quietly first; it often still works.
            queue_ctrl.signInNeeded.connect(signins_ctrl.autoRefresh)
            queue_ctrl.signInNeeded.connect(browser_ctrl.renewSession)
            signins_ctrl.signedIn.connect(queue_ctrl.retrySignIn)
            signins_ctrl.signedIn.connect(analyze_ctrl.signedIn)
            signins_ctrl.signedOut.connect(browser_ctrl.forgetSite)
            library_ctrl.filesRemoved.connect(queue_ctrl.files_changed)
            library_ctrl.trashChanged.connect(queue_ctrl.trash_changed)
            self._saved_files = SavedFiles(context)
            self._saved_files.changed.connect(library_ctrl.refresh)
            self._saved_files.changed.connect(queue_ctrl.files_changed)
            queue_ctrl.quitRequested.connect(self._quit_now)
            tools_ctrl.changed.connect(lambda: queue_ctrl.wait_for_tools(tools_ctrl.coming()))
            tools_ctrl.toolsReady.connect(queue_ctrl.refresh_settings)
            tools_ctrl.toolsReady.connect(queue_ctrl.retry_after_tools)
            tools_ctrl.toolsReady.connect(blockers_ctrl.toolsReady)
            app_ctrl.closedToTray.connect(notifier.tell_once_in_tray)
            prefs_ctrl.settingsChanged.connect(vault_files_ctrl.viewChanged)
            vault_ctrl.choiceChanged.connect(prefs_ctrl.reload)  # the chosen vault is a Preferences > Downloads value
            for source in (queue_ctrl, analyze_ctrl, browser_ctrl, library_ctrl, subs_ctrl, signins_ctrl, tools_ctrl,
                           player_ctrl, vault_ctrl, vault_files_ctrl, speed_dial_ctrl, blockers_ctrl):
                source.notice.connect(app_ctrl.notice)
            tools_ctrl.start()

            # Windows' own frame and Mica for every AppWindow; Mica shows through a window whose
            # surface has an alpha channel, which Qt Quick sets up only when asked before any window.
            chrome = WindowChrome()
            if mica_available():
                QQuickWindow.setDefaultAlphaBuffer(True)
            engine = QQmlApplicationEngine()
            ctx = engine.rootContext()
            controllers = {
                "appController": app_ctrl, "prefsController": prefs_ctrl, "queueController": queue_ctrl,
                "analyzeController": analyze_ctrl, "browserController": browser_ctrl, "searchController": search_ctrl,
                "speedDialController": speed_dial_ctrl, "blockersController": blockers_ctrl,
                "historyController": history_ctrl,
                "libraryController": library_ctrl, "subscriptionsController": subs_ctrl,
                "signInsController": signins_ctrl, "toolsController": tools_ctrl, "updateController": update_ctrl,
                "thumbnails": thumbnails, "playerController": player_ctrl, "vaultController": vault_ctrl,
                "vaultFiles": vault_files_ctrl, "extensionController": extension_ctrl,
                "notifier": notifier, "windowChrome": chrome,
            }
            for name, controller in controllers.items():
                ctx.setContextProperty(name, controller)

            qml_dir = resource_path("gfgmd/qml")
            engine.addImportPath(qml_dir)
            engine.load(os.path.join(qml_dir, "main.qml"))
            if not engine.rootObjects():
                self._on_failed("main.qml didn't load; the QML engine reported errors.")
                return

            self._root = cast(QWindow, engine.rootObjects()[0])
            queue_ctrl.attach_window(int(self._root.winId()))
            browser_ctrl.attach_window(self._root)
            # Kept alive for the app's lifetime; QML's context properties hold only weak references.
            self._engine = engine
            self._controllers = controllers
            self._context = context

            self._instance.activationRequested.connect(self._show_window)
            self._instance.filesReceived.connect(self._on_launch_request)
            self._instance.noticeReceived.connect(app_ctrl.notice)
            self._root.visibilityChanged.connect(self._window_shown)
            self._build_tray()
            self._apply_preferences()
            QGuiApplication.clipboard().dataChanged.connect(self._on_clipboard)

            settings = load_settings()
            start_hidden = self._tray is not None and (
                self._background or bool(settings.get("tray", {}).get("start_minimized")))
            if not start_hidden:
                # The lookups that start programs (gfgLock's command line, and tools kept outside the app
                # for their versions) wait for the window: on a slow PC they took half of its start.
                self._root.buildRestChanged.connect(self._look_up)  # type: ignore[attr-defined]
                self._show_window()
            else:
                self._look_up()
            app_ctrl.show_notices(context.store.repaired)
            if context.store.repaired:
                write_log(context.store.repaired, "critical")
            if self._links:
                queue_ctrl.receiveLinks("\n".join(self._links), _switch_kind(settings))
            self._instance.attach()
            update_ctrl.start()
            extension_ctrl.refresh_files()
            self._splash.close()
        except (LibraryError, sqlite3.Error) as error:
            self._on_failed(traceback.format_exc().rstrip(),
                            str(error) if isinstance(error, LibraryError) else trouble_text(error))
        except Exception:  # the start-up boundary: anything here would leave no window
            self._on_failed(f"The window couldn't be built:\n{traceback.format_exc().rstrip()}")

    def _look_up(self) -> None:
        """Read the tools' versions and gfgLock's vaults, which start programs, off this thread."""
        self._controllers["toolsController"].refresh()
        self._controllers["vaultController"].refresh()

    def _window_shown(self, visibility: QWindow.Visibility) -> None:
        """Deleted files are looked for only while there is a window to show them in."""
        if self._saved_files is not None:
            self._saved_files.watch(visibility not in (QWindow.Visibility.Hidden, QWindow.Visibility.Minimized))

    def _build_tray(self) -> None:
        """Create the tray icon and its menu, when a tray is available."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        queue = self._controllers["queueController"]
        subs = self._controllers["subscriptionsController"]
        player = self._controllers["playerController"]
        tray = QSystemTrayIcon(_load_icon(), self._app)
        menu = QMenu()
        entries = [
            (f"Show {AppInfo.APP_NAME}", self._show_window),
            ("Download the copied link", self._download_clipboard),
            ("Play or pause the music", player.togglePlayRequested.emit),
            None,
            ("Pause all downloads", queue.pauseAll),
            ("Resume all downloads", queue.resumeAll),
            ("Check subscriptions now", subs.checkAll),
            None,
            ("Quit", self._quit_from_tray),
        ]
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            action = QAction(entry[0], menu)
            action.triggered.connect(entry[1])
            menu.addAction(action)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray
        self._tray_menu = menu
        self._update_tray_tip()
        queue.changed.connect(self._update_tray_tip)

    def _update_tray_tip(self) -> None:
        """The tray tooltip: the app's name, then what is downloading."""
        if self._tray is None:
            return
        queue = self._controllers["queueController"]
        tip = AppInfo.APP_NAME
        if queue.runningCount:
            tip += f"\n{queue.runningCount} downloading" + (f", {queue.speedText}" if queue.speedText else "")
        self._tray.setToolTip(tip)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_window()

    def _show_window(self) -> None:
        """Bring the main window to the front (from the tray, a notification, or a second launch)."""
        if self._root is None:
            return
        self._root.show()
        if self._root.visibility() == QWindow.Visibility.Minimized:
            self._root.showNormal()
        self._root.raise_()
        self._root.requestActivate()

    def _quit_now(self) -> None:
        """Quit, past the window's close-to-tray: Qt asks each window to close first, and the main
        window only hides when its own close button is used."""
        if self._root is not None:
            self._root.setProperty("_quitting", True)
        self._app.quit()

    def _quit_from_tray(self) -> None:
        """The tray's Quit: as Ctrl+Q in the window, asking first while downloading (the window comes
        forward for that question)."""
        if self._root is None:
            self._quit_now()
            return
        if self._controllers["queueController"].runningCount:
            self._show_window()
        QMetaObject.invokeMethod(self._root, "quitApp")

    def _download_clipboard(self) -> None:
        text = QGuiApplication.clipboard().text().strip()
        if not text:
            self._controllers["appController"].notice.emit(
                "There's no copied link. Copy a link to a video or song, then try again.")
            return
        # The queue says itself when a link in the text can't be added, so nothing more is said here.
        self._controllers["queueController"].receiveLinks(text, _switch_kind(load_settings()))

    def _on_launch_request(self, mode: str, values: list[str]) -> None:
        """A later launch, the command-line tool, or the companion extension handed something over."""
        if mode == _LINKS_MODE:
            links = _links_in(values)
            if links:
                self._controllers["queueController"].receiveLinks("\n".join(links), _switch_kind(load_settings()))
        elif mode == _SIGNIN_MODE and len(values) == 2:
            cookies = cookies_from_extension(values[1])
            self._controllers["signInsController"].receive_cookies(values[0], cookies)

    def _on_clipboard(self) -> None:
        """Offer to download a copied link (Preferences > General > Watch the clipboard)."""
        if not load_settings().get("clipboard", {}).get("watch", False):
            return
        if QGuiApplication.clipboard().ownsClipboard():
            return  # the app's own Copy link (or a copy from its link box) isn't offered back
        text = QGuiApplication.clipboard().text().strip()
        if not text or text == self._last_clipboard or "\n" in text or len(text) > 2048:
            return
        self._last_clipboard = text
        if likely_media(text):
            self._controllers["appController"].clipboardLink.emit(text)

    def _apply_preferences(self) -> None:
        """Apply the side effects of preferences that changed since the last call."""
        settings = load_settings()
        current = {
            "start_with_windows": bool(settings.get("startup", {}).get("start_with_windows", False)),
            "tools": dict(settings.get("tools", {})),
            "schedule": (str(settings.get("schedule", {}).get("queue_start", "")),
                         repr(settings.get("network", {}))),
        }
        previous = self._applied
        web.use_proxy(proxy_for(settings.get("network", {})))
        set_responsive(bool(settings.get("downloads", {}).get("keep_responsive", True)))
        app_ctrl = self._controllers.get("appController")
        if current["start_with_windows"] != previous.get("start_with_windows") and autostart.available():
            if current["start_with_windows"] != autostart.is_enabled():
                ok, message = autostart.enable() if current["start_with_windows"] else autostart.disable()
                if not ok and app_ctrl is not None:
                    app_ctrl.notice.emit(message)
        if previous and current["tools"] != previous.get("tools"):
            self._controllers["toolsController"].settings_changed()
        if previous and current["schedule"] != previous.get("schedule"):
            self._controllers["queueController"].refresh_settings()
        self._applied = current

    def _on_failed(self, detail: str, advice: str = _START_FAILED) -> None:
        """Log what went wrong, tell the user what to do, and quit instead of hanging silently."""
        write_log(f"Startup failed: {detail}", "critical", force=True)
        self._splash.close()
        QMessageBox.critical(None, AppInfo.APP_NAME, f"{AppInfo.APP_NAME} couldn't start.\n\n{advice}")
        self._app.exit(-1)

    def shutdown(self) -> None:
        """Stop downloads (they resume next time), background work, and the tray before exit."""
        for name in ("browserController", "blockersController", "speedDialController", "queueController",
                     "analyzeController", "searchController", "subscriptionsController", "signInsController",
                     "toolsController", "prefsController", "updateController", "thumbnails", "playerController",
                     "vaultFiles", "vaultController", "extensionController"):
            controller = self._controllers.get(name)
            if controller is not None:
                try:
                    controller.shutdown()
                except Exception:  # noqa: BLE001 - one that fails must not keep the others from closing
                    write_log(f"Closing {name} failed:\n{traceback.format_exc().rstrip()}", "critical")
        if self._saved_files is not None:
            self._saved_files.shutdown()
        if self._tray is not None:
            self._tray.hide()
        self._instance.close()
        self._engine = None
        if self._context is not None:
            self._context.close()

    def install_update(self) -> None:
        """Hand a downloaded update to its installer; the last step before the process exits."""
        update_ctrl = self._controllers.get("updateController")
        if update_ctrl is not None:
            update_ctrl.install_on_exit()


def _update_config():
    """The updater's settings for this copy: its feed and keys, state file, preferences, and log.

    The update modules were imported by the boot thread. A local staging build (scripts\\bundle.ps1
    -UpdateFeed) adds gfgmd\\config\\update_staging.py, which points the feed at a test server
    with a test key; release builds never contain it.
    """
    from gfgmd.config.defaults import UpdateDefaults, UpdateInfo
    from gfgmd.controllers.update_ctrl import UpdaterConfig
    from gfgmd.services.update_feed import UpdateSource
    from gfgmd.services.update_install import STATE_FILE
    from gfgmd.utils.paths import updates_dir
    from gfgmd.utils.settings import get_settings_file

    try:
        from gfgmd.config import update_staging  # type: ignore[attr-defined]
    except ImportError:
        update_staging = None

    def read_prefs() -> tuple[bool, bool]:
        updates = load_settings().get("updates", {})
        return (bool(updates.get("auto_check", UpdateDefaults.AUTO_CHECK)),
                bool(updates.get("auto_install", UpdateDefaults.AUTO_INSTALL)))

    def allow_metered() -> bool:
        return bool(load_settings().get("updates", {}).get("allow_metered", UpdateDefaults.ALLOW_METERED))

    source = UpdateSource(
        app=AppInfo.APP_NAME,
        version=AppInfo.APP_VERSION,
        base_url=getattr(update_staging, "BASE_URL", UpdateInfo.REPO_URL),
        public_keys=tuple(getattr(update_staging, "PUBLIC_KEYS", UpdateInfo.PUBLIC_KEYS)),
        allow_local_http=update_staging is not None,
    )
    return UpdaterConfig(
        source=source,
        state_path=os.path.join(os.path.dirname(get_settings_file()), STATE_FILE),
        downloads_dir=updates_dir(),
        read_prefs=read_prefs,
        log=lambda message, error: write_log(message, "critical" if error else "general"),
        release_locks=release_app_marks,
        exit_word="quit",  # closing the window keeps the app running in the tray
        allow_metered=allow_metered,
    )


def _load_icon() -> QIcon:
    """The app icon built from the bundled target-size PNGs."""
    icon = QIcon()
    for size, relative in WINDOW_ICONS.items():
        path = resource_path(relative)
        if os.path.isfile(path):
            icon.addFile(path, QSize(size, size))
    return icon


def _hold(library: FileLock) -> bool:
    """Take the library for this copy of the app; False when another copy keeps it. Two working on it would
    download everything twice."""
    try:
        return library.acquire()
    except OSError as error:  # opening the library says what is wrong with its folder
        write_log(f"The library couldn't be locked: {error}", "critical")
        return True


def _log_unexpected(kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
    """An error nothing handled, in a slot say: the packaged app has no console to show it in. Told by its
    kind and place, as its words can name a private page or file."""
    write_log(f"Unexpected {kind.__name__}:\n{''.join(traceback.format_tb(trace)).rstrip()}", "critical")
    sys.__excepthook__(kind, error, trace)


def main() -> None:
    """Start the app: hand a later launch (and its links) to the open window, or boot a new one."""
    restore_environment()
    # Material, with the app's own tooltip (gfgmd/qml/GfgmdStyle); found through the engine's import path.
    QQuickStyle.setStyle("GfgmdStyle")
    # The players use Qt's FFmpeg backend (hardware decoding where the GPU allows); the bundle ships
    # only that one, so it is named here rather than left to Qt's choice.
    os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")

    if _SELF_TEST_FLAG in sys.argv:
        index = sys.argv.index(_SELF_TEST_FLAG)
        sys.exit(run_self_test(sys.argv[index + 1] if index + 1 < len(sys.argv) else None))

    sys.excepthook = _log_unexpected
    if ON_WINDOWS:
        os.environ.setdefault("QT_QPA_PLATFORM", "windows")
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    # Qt's own 15000 moves a list less the faster the wheel turns: 34 pixels a notch, where a slow one gives 71.
    os.environ.setdefault("QT_QUICK_FLICKABLE_WHEEL_DECELERATION", "6000")
    prepare_app()

    app = QApplication(sys.argv + dialog_arguments())
    app.setStyle("Fusion")
    app.setApplicationName(AppInfo.APP_NAME)
    app.setApplicationVersion(AppInfo.APP_VERSION)
    app.setDesktopFileName(AppInfo.CLI_NAME)  # the menu entry the window belongs to on Linux

    links = _links_in(sys.argv[1:])
    background = autostart.BACKGROUND_FLAG in sys.argv
    instance = SingleInstance()
    request = LaunchRequest(_LINKS_MODE, tuple(links)) if links else LaunchRequest()
    if instance.try_forward(request):
        sys.exit(0)
    library = FileLock(Path(local_dir()) / "library.db", _LIBRARY_S)
    if not _hold(library):
        write_log("Another copy of the app has the library open and doesn't answer", "critical")
        if not background:
            QMessageBox.warning(None, AppInfo.APP_NAME, _ALREADY_OPEN)
        sys.exit(1)
    for problem in hold_app_marks():
        write_log(f"Could not hold the installers back: {problem}", "critical")
    # Before anything reads the settings: the connections the installer was told to turn off.
    apply_install_choices()

    # The tray keeps the app running with no window open, and the QML window closes to the tray,
    # so Qt must not quit when the last window closes.
    app.setQuitOnLastWindowClosed(False)

    startup = _Startup(app, instance, background, links)
    ending = QuitSignals(app.quit)
    code = app.exec()
    startup.shutdown()
    ending.close()
    library.release()
    startup.install_update()
    sys.exit(code)


if __name__ == "__main__":
    main()
