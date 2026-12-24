package com.gfgroyal.mediadownloader.ui

import android.Manifest
import android.content.ClipboardManager
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.media.AudioManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import android.content.Intent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.unit.dp
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Download
import androidx.compose.material.icons.outlined.LibraryMusic
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import com.gfgroyal.kit.FloatingNavBar
import com.gfgroyal.kit.GfgMotion
import com.gfgroyal.kit.GfgSnackbarHost
import com.gfgroyal.kit.LargeTitleScaffold
import com.gfgroyal.kit.NavItem
import com.gfgroyal.kit.titleScrolledAway
import com.gfgroyal.mediadownloader.ui.theme.MediaDownloaderTheme

/** The app's one window: Downloads, Library, and Settings, switched from the bar at the bottom. */
class MainActivity : ComponentActivity() {
    companion object {
        /** Set by the audio player's notification: open the app on the full player. */
        const val EXTRA_OPEN_PLAYER = "open_player"
        /** With [EXTRA_OPEN_PLAYER], for a song another app opened: closing the player goes back to that app. */
        const val EXTRA_FROM_OUTSIDE = "from_outside"
        private const val SPLASH_FADE_MS = 220L
    }

    private val model: MainViewModel by viewModels()
    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    // The audio player's notification opens the app on the player.
    private var openPlayer by mutableStateOf(false)
    private var fromOutside = false

    override fun onCreate(savedInstanceState: Bundle?) {
        // The launch screen fades into the app's own background instead of cutting to it.
        installSplashScreen().setOnExitAnimationListener { splash ->
            splash.view.animate().alpha(0f).setDuration(SPLASH_FADE_MS).withEndAction(splash::remove)
        }
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        // The volume keys set the media volume while playback is paused too.
        volumeControlStream = AudioManager.STREAM_MUSIC
        askForNotifications()
        // A window made again (a rotation) keeps the player as it was; the intent is from before.
        if (savedInstanceState == null) {
            showPlayer(intent)
        } else {
            openPlayer = savedInstanceState.getBoolean(EXTRA_OPEN_PLAYER)
            fromOutside = savedInstanceState.getBoolean(EXTRA_FROM_OUTSIDE)
        }
        setContent { MediaDownloaderTheme { AppScreen(model, ::clipboardText, openPlayer, ::setPlayer) } }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean(EXTRA_OPEN_PLAYER, openPlayer)
        outState.putBoolean(EXTRA_FROM_OUTSIDE, fromOutside)
    }

    private fun showPlayer(intent: Intent?) {
        if (intent?.getBooleanExtra(EXTRA_OPEN_PLAYER, false) != true) return
        openPlayer = true
        fromOutside = intent.getBooleanExtra(EXTRA_FROM_OUTSIDE, false)
    }

    private fun setPlayer(open: Boolean) {
        openPlayer = open
        if (!open && fromOutside) moveTaskToBack(true)
        if (!open) fromOutside = false
    }

    /** The theme changed under the open app: the system bars' icons follow it. */
    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        enableEdgeToEdge()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        showPlayer(intent)
    }

    override fun onStart() {
        super.onStart()
        model.audio.attach()
    }

    /** The notification shows a running download's progress and its Pause and Cancel buttons. */
    private fun askForNotifications() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    /** The copied text, read only when Paste link is tapped: Android tells the user each time an app reads it. */
    private fun clipboardText(): String? {
        val clip = getSystemService(ClipboardManager::class.java).primaryClip ?: return null
        return (0 until clip.itemCount).joinToString("\n") { clip.getItemAt(it).coerceToText(this).toString() }
    }
}

private val TABS = listOf(
    NavItem("Downloads", Icons.Outlined.Download),
    NavItem("Library", Icons.Outlined.LibraryMusic),
    NavItem("Settings", Icons.Outlined.Settings),
)

@Composable
private fun AppScreen(model: MainViewModel, clipboard: () -> String?, playerOpen: Boolean, setPlayerOpen: (Boolean) -> Unit) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    var lyricsOpen by rememberSaveable { mutableStateOf(false) }
    val snackbar = remember { SnackbarHostState() }
    // Only while this screen is the one showing: the share sheet says its own.
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(model, lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) { model.messages.collect { snackbar.showSnackbar(it) } }
    }
    val linkState by model.linkState.collectAsStateWithLifecycle()
    val audio by model.audioState.collectAsStateWithLifecycle()
    val downloads = rememberLazyListState()
    val library = rememberLazyGridState()
    val settings = rememberScrollState()
    val collapsed = when (tab) {
        0 -> downloads.titleScrolledAway()
        1 -> library.titleScrolledAway()
        else -> settings.titleScrolledAway()
    }
    val playing = audio.itemId != null
    LargeTitleScaffold(
        collapsed = collapsed,
        bottomBar = {
            Column {
                AnimatedVisibility(playing, enter = fadeIn() + expandVertically(), exit = fadeOut() + shrinkVertically()) {
                    MiniPlayer(audio, model, onOpen = { setPlayerOpen(true) })
                }
                FloatingNavBar(TABS, tab, onSelect = { tab = it })
            }
        },
        snackbarHost = { GfgSnackbarHost(snackbar) },
        bottomInset = if (playing) MINI_PLAYER_HEIGHT else 0.dp,
    ) { padding ->
        AnimatedContent(
            targetState = tab,
            transitionSpec = { fadeIn(GfgMotion.fade()) togetherWith fadeOut(GfgMotion.fade()) },
            label = "tab",
        ) { shown ->
            when (shown) {
                0 -> DownloadsScreen(model, clipboard, onShowLibrary = { tab = 1 }, listState = downloads, contentPadding = padding)
                1 -> LibraryScreen(model, library, padding)
                else -> SettingsScreen(model, settings, padding)
            }
        }
    }
    if (linkState !is LinkState.Idle) LinkSheet(model, linkState)
    StoragePermission(model)
    // The full player grows up from the mini player; the lyrics open over it.
    AnimatedVisibility(
        playerOpen && playing,
        enter = slideInVertically(GfgMotion.fade(GfgMotion.LONG)) { it / 3 } + fadeIn(GfgMotion.fade()),
        exit = slideOutVertically(GfgMotion.fade(GfgMotion.LONG)) { it / 3 } + fadeOut(GfgMotion.fade()),
    ) {
        AudioPlayerScreen(model, onClose = { setPlayerOpen(false) }, onLyrics = { lyricsOpen = true })
    }
    AnimatedVisibility(lyricsOpen && playing, enter = fadeIn(GfgMotion.fade()), exit = fadeOut(GfgMotion.fade())) {
        LyricsScreen(model, onClose = { lyricsOpen = false })
    }
}
