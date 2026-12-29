package com.gfgroyal.mediadownloader.ui

import android.Manifest
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.media.AudioManager
import android.os.Build
import android.os.Bundle
import android.view.View
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.ScrollableDefaults
import androidx.compose.foundation.gestures.scrollable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.PagerDefaults
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import com.gfgroyal.kit.FloatingNavBar
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgMotion
import com.gfgroyal.kit.GfgSnackbarHost
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.kit.HidingBar
import com.gfgroyal.kit.LargeTitleScaffold
import com.gfgroyal.kit.NAV_BAR_SPACE
import com.gfgroyal.kit.NavItem
import com.gfgroyal.kit.rememberHidingBars
import com.gfgroyal.kit.titleScrolledAway
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.core.siteByKey
import com.gfgroyal.mediadownloader.ui.theme.MediaDownloaderTheme
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlinx.coroutines.launch

/** The app's one window: Downloads, Browser, Library, and Settings, switched by a swipe or from the bar at the bottom. */
class MainActivity : ComponentActivity() {
    companion object {
        /** Set by the audio player's notification: open the app on the full player. */
        const val EXTRA_OPEN_PLAYER = "open_player"
        /** With [EXTRA_OPEN_PLAYER], for a song another app opened: closing the player goes back to that app. */
        const val EXTRA_FROM_OUTSIDE = "from_outside"
        /** An address to open in the Browser tab: a shared link's page. */
        const val EXTRA_BROWSE = "browse"
        /** The key of a site to sign in to, for a link shared from another app, which is gone back to afterwards. */
        const val EXTRA_SIGN_IN = "sign_in"
        private const val SPLASH_FADE_MS = 220L
    }

    private val model: MainViewModel by viewModels()
    private val browser: BrowserViewModel by viewModels()
    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    // The audio player's notification opens the app on the player.
    private var openPlayer by mutableStateOf(false)
    private var fromOutside = false
    // An address another screen of the app wants opened in the Browser tab.
    private var browse by mutableStateOf("")
    // A site a shared link needs signed in to.
    private var signIn by mutableStateOf<Site?>(null)
    private var signInFromOutside = false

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
            follow(intent)
        } else {
            openPlayer = savedInstanceState.getBoolean(EXTRA_OPEN_PLAYER)
            fromOutside = savedInstanceState.getBoolean(EXTRA_FROM_OUTSIDE)
        }
        browser.showIn(this)
        // Android 8 gives a new window's focus to its first control: the search box, whose keyboard covers the tabs.
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) findViewById<View>(android.R.id.content).isFocusableInTouchMode = true
        setContent {
            MediaDownloaderTheme { TypingArea { AppScreen(model, browser, ::clipboardText, openPlayer, ::setPlayer, browse, onBrowsed = { browse = "" },
                signIn, onSignInOpened = { signIn = null }, onSignedIn = ::leaveSignIn) } }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean(EXTRA_OPEN_PLAYER, openPlayer)
        outState.putBoolean(EXTRA_FROM_OUTSIDE, fromOutside)
    }

    override fun onDestroy() {
        super.onDestroy()
        // The page can outlive this window, which it must not hold on to.
        browser.showIn(applicationContext)
    }

    private fun follow(intent: Intent?) {
        // From the list of recent apps, the intent is one that was followed before.
        val again = intent != null && intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0
        if (!again) {
            intent?.getStringExtra(EXTRA_BROWSE)?.let { browse = it }
            signIn = intent?.getStringExtra(EXTRA_SIGN_IN)?.let(::siteByKey)
            signInFromOutside = signIn != null
        }
        if (intent?.getBooleanExtra(EXTRA_OPEN_PLAYER, false) != true) return
        openPlayer = true
        fromOutside = intent.getBooleanExtra(EXTRA_FROM_OUTSIDE, false)
    }

    /** A site is signed in: back to the app whose shared link needed it. False when it was this app that did. */
    private fun leaveSignIn(): Boolean = signInFromOutside.also {
        signInFromOutside = false
        if (it) moveTaskToBack(true)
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
        follow(intent)
    }

    override fun onStart() {
        super.onStart()
        model.audio.attach()
    }

    override fun onStop() {
        super.onStop()
        if (isChangingConfigurations) return
        browser.lockIncognito()
        model.hideVaults()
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
    NavItem("Downloads", GfgIcons.Download),
    NavItem("Browser", GlobeIcon),
    NavItem("Library", SongsIcon),
    NavItem("Settings", GfgIcons.Settings),
)
private const val DOWNLOADS = 0
private const val BROWSER = 1
private const val LIBRARY = 2
private const val SETTINGS = 3

@Composable
private fun AppScreen(
    model: MainViewModel,
    browser: BrowserViewModel,
    clipboard: () -> String?,
    playerOpen: Boolean,
    setPlayerOpen: (Boolean) -> Unit,
    browse: String,
    onBrowsed: () -> Unit,
    signIn: Site?,
    onSignInOpened: () -> Unit,
    onSignedIn: () -> Boolean,
) {
    val prefs by model.prefs.collectAsStateWithLifecycle()
    if (!prefs.toolsAsked) ToolConsentDialog(everyDay = true, onAnswer = model::answerToolUpdates)
    val pager = rememberPagerState { TABS.size }
    val tab = pager.currentPage
    val scope = rememberCoroutineScope()
    val moves = GfgTheme.effects.motion
    fun show(index: Int) {
        scope.launch { if (moves) pager.animateScrollToPage(index) else pager.scrollToPage(index) }
    }
    fun openInBrowser(url: String) {
        show(BROWSER)
        browser.openLink(url)
    }
    // Where Sign in was tapped, which is gone back to once the site's tab has closed.
    var signInFrom by rememberSaveable { mutableIntStateOf(DOWNLOADS) }
    var seekDns by remember { mutableStateOf(false) }
    fun showDns() {
        seekDns = true
        show(SETTINGS)
    }
    fun signInTo(site: Site) {
        val from = pager.currentPage
        if (!browser.signIn(site)) return
        signInFrom = from
        show(BROWSER)
    }
    val bars = rememberHidingBars()
    LaunchedEffect(tab) { bars.show() }
    LaunchedEffect(browse) {
        if (browse.isEmpty()) return@LaunchedEffect
        openInBrowser(browse)
        onBrowsed()
    }
    LaunchedEffect(signIn) {
        if (signIn == null) return@LaunchedEffect
        if (browser.signIn(signIn)) show(BROWSER) else onSignedIn()
        onSignInOpened()
    }
    LaunchedEffect(browser) { browser.signedIn.collect { if (!onSignedIn()) show(signInFrom) } }
    LaunchedEffect(browser) { browser.offers.collect(model::take) }
    val dark = GfgTheme.colors.dark
    LaunchedEffect(browser, dark) { browser.followTheme(dark) }
    val page by browser.state.collectAsStateWithLifecycle()
    val webTabs by browser.tabs.collectAsStateWithLifecycle()
    var lyricsOpen by rememberSaveable { mutableStateOf(false) }
    var historyOpen by rememberSaveable { mutableStateOf(false) }
    val snackbar = remember { SnackbarHostState() }
    // Only while this screen is the one showing: the share sheet says its own.
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(model, lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) { model.messages.collect { snackbar.showSnackbar(it) } }
    }
    LaunchedEffect(model, lifecycle) { lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) { model.watchFiles() } }
    val linkState by model.linkState.collectAsStateWithLifecycle()
    val audio by model.audioState.collectAsStateWithLifecycle()
    val downloads = rememberLazyListState()
    val library = rememberLazyGridState()
    val settings = rememberScrollState()
    val collapsed = when (tab) {
        DOWNLOADS -> downloads.titleScrolledAway()
        BROWSER -> false
        LIBRARY -> library.titleScrolledAway()
        else -> settings.titleScrolledAway()
    }
    val playing = audio.itemId != null
    val carried = if (playing) MINI_PLAYER_HEIGHT else 0.dp
    val below = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding() + carried
    // An open page takes the sideways swipes meant for it; those on the bar still change tabs.
    val onPage = tab == BROWSER && !page.blank && !webTabs.covered
    // Once a page was open, the browser keeps its own bar, on the speed dial too, until another tab is shown.
    var browsed by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(tab, page.blank) { browsed = tab == BROWSER && (browsed || !page.blank) }
    val inBrowser = onPage || (tab == BROWSER && browsed && !webTabs.covered)
    // What covers the screen hides it from a screen reader too.
    val covered = webTabs.listed || historyOpen || (playing && (playerOpen || lyricsOpen))
    Box(if (covered) Modifier.clearAndSetSemantics { } else Modifier) { LargeTitleScaffold(
        collapsed = collapsed,
        bottomBar = {
            // A swipe on the bar moves the tabs as one on them does.
            Column(Modifier.scrollable(pager, Orientation.Horizontal, flingBehavior = PagerDefaults.flingBehavior(pager),
                reverseDirection = ScrollableDefaults.reverseDirection(LocalLayoutDirection.current, Orientation.Horizontal, false))) {
                AnimatedVisibility(playing, enter = fadeIn() + expandVertically(), exit = fadeOut() + shrinkVertically()) {
                    MiniPlayer(audio, model, onOpen = { setPlayerOpen(true) })
                }
                AnimatedContent(inBrowser, transitionSpec = { fadeIn(GfgMotion.fade()) togetherWith fadeOut(GfgMotion.fade()) }, label = "bar") { browsing ->
                    HidingBar(bars, if (browsing) BROWSER_BAR_SPACE else NAV_BAR_SPACE) {
                        if (browsing) BrowserBar(page, webTabs, browser, TABS - TABS[BROWSER], onHistory = { historyOpen = true }, onPlace = { show(TABS.indexOf(it)) })
                        else FloatingNavBar(TABS, pager.targetPage, onSelect = { chosen ->
                            // The tab already shown goes back to its top.
                            if (chosen != tab) show(chosen) else scope.launch {
                                when (chosen) {
                                    DOWNLOADS -> downloads.animateScrollToItem(0)
                                    LIBRARY -> library.animateScrollToItem(0)
                                    SETTINGS -> settings.animateScrollTo(0)
                                }
                            }
                        })
                    }
                }
            }
        },
        snackbarHost = { GfgSnackbarHost(snackbar) },
        bottomInset = carried,
        still = onPage,
        bars = bars,
        barSpace = if (inBrowser) BROWSER_BAR_SPACE else NAV_BAR_SPACE,
        front = {
            // A web page is in front of the tabs, where nothing blurs it, and moves with its place among them.
            fun away() = BROWSER - pager.currentPage - pager.currentPageOffsetFraction
            val near by remember(pager) { derivedStateOf { abs(away()) < 1f } }
            if (!page.blank && near) {
                Box(Modifier.offset { IntOffset((away() * pager.layoutInfo.pageSize).roundToInt(), 0) }) { BrowserScreen(page, webTabs, browser, bars, onPage, inBrowser, below, ::showDns) { historyOpen = true } }
            }
        },
    ) { padding ->
        HorizontalPager(pager, Modifier.fillMaxSize(), userScrollEnabled = !onPage) { shown ->
            when (shown) {
                DOWNLOADS -> DownloadsScreen(model, clipboard, onShowLibrary = { show(LIBRARY) }, onBrowse = ::openInBrowser, onSignIn = ::signInTo, listState = downloads,
                    contentPadding = padding)
                BROWSER -> if (page.blank) BrowserScreen(page, webTabs, browser, bars, tab == BROWSER, inBrowser, below, ::showDns) { historyOpen = true }
                LIBRARY -> LibraryScreen(model, library, padding)
                else -> SettingsScreen(model, browser, ::signInTo, seekDns && pager.settledPage == SETTINGS, { seekDns = false }, { historyOpen = true }, settings, padding)
            }
        }
    } }
    if (linkState !is LinkState.Idle) {
        LinkSheet(model, linkState, onBrowse = if (tab == BROWSER) null else ::openInBrowser, onSignIn = { model.leaveForSignIn(); signInTo(it) },
            onOthers = browser::listVideos)
    }
    val shownVaults by model.shownVaults.collectAsState()
    if (shownVaults.isNotEmpty()) HiddenFromRecents(screenshots = false)
    StoragePermission(model)
    AnimatedVisibility(webTabs.listed, enter = fadeIn(GfgMotion.fade()), exit = fadeOut(GfgMotion.fade())) { TabsScreen(webTabs, browser) }
    AnimatedVisibility(historyOpen, enter = fadeIn(GfgMotion.fade()), exit = fadeOut(GfgMotion.fade())) {
        HistoryScreen(browser, onOpened = { historyOpen = false; show(BROWSER) }, onClose = { historyOpen = false })
    }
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
    page.fullScreen?.let { FullScreenVideo(it, page.portrait, browser::leaveFullScreen) }
}
