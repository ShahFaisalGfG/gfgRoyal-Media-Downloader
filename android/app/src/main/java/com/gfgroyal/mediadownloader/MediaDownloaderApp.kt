package com.gfgroyal.mediadownloader

import android.app.Activity
import android.app.Application
import android.app.UiModeManager
import android.content.Context
import android.os.Build
import android.os.Bundle
import android.util.Log
import com.gfgroyal.mediadownloader.browser.BrowserProfiles
import coil.ImageLoader
import coil.annotation.ExperimentalCoilApi
import coil.imageLoader
import coil.ImageLoaderFactory
import com.gfgroyal.mediadownloader.browser.SpeedDials
import com.gfgroyal.mediadownloader.browser.WebRoute
import com.gfgroyal.mediadownloader.browser.webViewVersion
import com.gfgroyal.mediadownloader.core.browserAgent
import com.gfgroyal.mediadownloader.core.chosenDns
import com.gfgroyal.mediadownloader.data.AppDatabase
import com.gfgroyal.mediadownloader.data.Settings
import com.gfgroyal.mediadownloader.data.KeystoreSeal
import com.gfgroyal.mediadownloader.data.SignIns
import com.gfgroyal.mediadownloader.download.AudioExtractor
import com.gfgroyal.mediadownloader.download.DownloadQueue
import com.gfgroyal.mediadownloader.download.JobRunner
import com.gfgroyal.mediadownloader.download.MediaSaver
import com.gfgroyal.mediadownloader.download.SavedPlaces
import com.gfgroyal.mediadownloader.download.VaultMove
import com.gfgroyal.mediadownloader.download.Notifications
import com.gfgroyal.mediadownloader.download.PageVideos
import com.gfgroyal.mediadownloader.player.AudioPlayer
import com.gfgroyal.mediadownloader.engine.Analyzer
import com.gfgroyal.mediadownloader.engine.AppUpdates
import com.gfgroyal.mediadownloader.engine.Blocker
import com.gfgroyal.mediadownloader.engine.GfgLockInbox
import com.gfgroyal.mediadownloader.engine.JsSolver
import com.gfgroyal.mediadownloader.engine.LyricsStep
import com.gfgroyal.mediadownloader.engine.SecureDns
import com.gfgroyal.mediadownloader.engine.ToolUpdater
import com.gfgroyal.mediadownloader.engine.UpdateInstaller
import com.gfgroyal.mediadownloader.engine.YtDlp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import okhttp3.Authenticator
import okhttp3.OkHttpClient
import java.io.File

/** The app's shared parts, made once per process. */
class MediaDownloaderApp : Application(), ImageLoaderFactory {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    val db by lazy { AppDatabase.open(this) }
    val settings by lazy { Settings(this) }
    val secureDns by lazy { SecureDns(USER_AGENT) { settings.current.let { chosenDns(it.dns, it.dnsCustom) } } }
    val webRoute by lazy { WebRoute(secureDns) }
    val ytdlp by lazy { YtDlp(this, JsSolver(this), secureDns::proxy) }
    val saver by lazy { MediaSaver(this, settings) }
    val savedPlaces by lazy { SavedPlaces(db.library(), saver, queue) }
    val toolUpdater by lazy { ToolUpdater(ytdlp, USER_AGENT) }
    val signIns by lazy { SignIns(this) }
    val analyzer by lazy { Analyzer(ytdlp, signIns, File(cacheDir, "reads")) }
    val appUpdates by lazy { AppUpdates(USER_AGENT) }
    val updateInstaller by lazy { UpdateInstaller(this, USER_AGENT) }
    val audioPlayer by lazy { AudioPlayer(this) { db.library().everything() } }
    val queue by lazy { DownloadQueue(this, db, PageVideos(File(noBackupFilesDir, "page_videos"), KeystoreSeal("gfgmd-page-videos"))) }
    val browserProfiles by lazy { BrowserProfiles(this) }
    val blocker by lazy { Blocker(this, settings, scope, USER_AGENT) }
    val speedDials by lazy { SpeedDials(this, db.dials(), USER_AGENT) }
    private val lyrics by lazy { LyricsStep(ytdlp, USER_AGENT) }
    val inbox by lazy { GfgLockInbox(this) }
    val vaultMove by lazy { VaultMove(contentResolver, saver, savedPlaces, inbox, queue, ::forgetPicture) }
    val runner by lazy {
        JobRunner(this, db, ytdlp, saver, toolUpdater, settings, signIns, analyzer, lyrics, AudioExtractor(this, ytdlp, saver, lyrics), inbox, queue)
    }

    private val said = MutableSharedFlow<String>(extraBufferCapacity = 4)
    /** Short messages for whichever of the app's screens is showing. */
    val messages: SharedFlow<String> = said.asSharedFlow()

    fun say(message: String) {
        said.tryEmit(message)
    }

    override fun onCreate() {
        super.onCreate()
        secureDns.install()
        registerActivityLifecycleCallbacks(OnScreen { ytdlp.keepWarm(it) })
        Notifications.createChannels(this)
        browserProfiles.removeLeftoversLater()
        scope.launch { settings.flow.map { it.theme }.distinctUntilChanged().collect(::applyTheme) }
        // Python and yt-dlp unpack on first use, which takes a few seconds: start it now.
        scope.launch { runCatching { ytdlp.prepare() }.onFailure { Log.e(TAG, "the download tools didn't unpack", it) } }
    }

    /** Pictures come from the sites too: as a browser asks for them, and through the chosen DNS server. */
    override fun newImageLoader(): ImageLoader = ImageLoader.Builder(this).okHttpClient {
        OkHttpClient.Builder().proxyAuthenticator(Authenticator.JAVA_NET_AUTHENTICATOR)
            .addInterceptor { chain -> chain.proceed(chain.request().newBuilder().header("User-Agent", USER_AGENT).build()) }.build()
    }
        // A thumbnail stays as it was, and a site may take it away long before its download leaves the list.
        .respectCacheHeaders(false).build()

    /** Forget the picture kept from [url]. */
    @OptIn(ExperimentalCoilApi::class)
    fun forgetPicture(url: String) {
        dropPicture(url)
        imageLoader.diskCache?.remove(url)
    }

    /** Take the picture from [url] out of memory: one of a download for a vault is nowhere else. */
    fun dropPicture(url: String) {
        imageLoader.memoryCache?.run { keys.filter { it.key == url }.forEach(::remove) }
    }

    /** Tell Android the theme picked in Settings, so the launch screen has it too (Android 12 and later keep it). */
    private fun applyTheme(theme: String) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return
        getSystemService(UiModeManager::class.java).setApplicationNightMode(when (theme) {
            "light" -> UiModeManager.MODE_NIGHT_NO
            "dark" -> UiModeManager.MODE_NIGHT_YES
            else -> UiModeManager.MODE_NIGHT_AUTO
        })
    }

    /** Update yt-dlp once a day when Settings allows it (sites change, and a stale yt-dlp stops working). */
    fun updateToolsIfDue() {
        val prefs = settings.current
        if (!prefs.toolsAutoUpdate || System.currentTimeMillis() - prefs.toolsCheckedAt < DAY_MILLIS) return
        scope.launch {
            // Once yt-dlp has been updated, the next check waits a little so it doesn't slow the first
            // link read; the very first update goes at once, as the bundled yt-dlp is months old.
            if (prefs.toolsTag.isNotEmpty()) delay(UPDATE_DELAY_MILLIS)
            runCatching { toolUpdater.update(prefs.toolsChannel, prefs.toolsTag) }
                .onSuccess { result -> settings.update { it.copy(toolsTag = result.version, toolsCheckedAt = System.currentTimeMillis()) } }
                .onFailure { Log.w(TAG, "yt-dlp update check failed", it) }
        }
    }

    companion object {
        private const val TAG = "MediaDownloaderApp"
        const val DAY_MILLIS = 24L * 60 * 60 * 1000
        private const val UPDATE_DELAY_MILLIS = 60_000L
        val USER_AGENT by lazy { browserAgent(webViewVersion()) }
    }
}

/** Says when the app comes on screen (its first activity starts) and leaves it (its last one stops). */
private class OnScreen(private val changed: (Boolean) -> Unit) : Application.ActivityLifecycleCallbacks {
    private var started = 0

    override fun onActivityStarted(activity: Activity) {
        if (started++ == 0) changed(true)
    }

    override fun onActivityStopped(activity: Activity) {
        if (--started == 0) changed(false)
    }

    override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) = Unit
    override fun onActivityResumed(activity: Activity) = Unit
    override fun onActivityPaused(activity: Activity) = Unit
    override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) = Unit
    override fun onActivityDestroyed(activity: Activity) = Unit
}

/** The app's shared parts from any context. */
val Context.app: MediaDownloaderApp get() = applicationContext as MediaDownloaderApp
