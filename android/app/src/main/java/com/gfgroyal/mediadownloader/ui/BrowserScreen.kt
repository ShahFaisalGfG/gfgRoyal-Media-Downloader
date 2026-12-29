package com.gfgroyal.mediadownloader.ui

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import android.graphics.Color as AndroidColor
import android.os.Build
import android.os.SystemClock
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.webkit.WebView
import android.widget.FrameLayout
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Link
import androidx.compose.material.icons.rounded.Menu
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.StarOutline
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.input.OffsetMapping
import androidx.compose.ui.text.input.TransformedText
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.coerceAtLeast
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.compose.LifecycleStartEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.DOT
import com.gfgroyal.kit.EmptyState
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GlassSheet
import com.gfgroyal.kit.GlassSurface
import com.gfgroyal.kit.HidingBars
import com.gfgroyal.kit.Illustration
import com.gfgroyal.kit.MorphLoader
import com.gfgroyal.kit.NAV_BAR_SPACE
import com.gfgroyal.kit.NavItem
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.mediadownloader.browser.HeldLink
import com.gfgroyal.mediadownloader.browser.PageNotice
import com.gfgroyal.mediadownloader.browser.PageView
import com.gfgroyal.mediadownloader.browser.TabState
import com.gfgroyal.mediadownloader.browser.hostOf
import com.gfgroyal.mediadownloader.core.CUSTOM
import com.gfgroyal.mediadownloader.core.DNS_OPTIONS
import com.gfgroyal.mediadownloader.core.PageVideo
import com.gfgroyal.mediadownloader.core.shownAddress
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.data.WebVisit
import com.gfgroyal.mediadownloader.engine.DnsRelay
import kotlin.math.roundToInt

/** The room the address bar takes above the page, and [BrowserBar] under it. */
private val ADDRESS_SPACE = 58.dp
val BROWSER_BAR_SPACE = 52.dp

// How long a page goes on scrolling after it was let go, and how long it takes to settle in a new size.
private const val FLING_MS = 3000L
private const val SETTLE_MS = 400L

// The keyboard has been away this long: it was closed.

/**
 * The Browser tab: the address bar with the page under it, above what is [below] it and the app's bar or,
 * while browsing ([ownBar]), [BrowserBar]. Both bars leave while the page is scrolled down. The page keeps its place
 * under the address bar as that goes, and changes its size once: a page laid out again at every step
 * would stutter. The page is a WebView, which glass can't blur.
 */
@Composable
fun BrowserScreen(state: TabState, tabs: TabsState, browser: BrowserViewModel, bars: HidingBars, inFront: Boolean, ownBar: Boolean, below: Dp,
                  onSettings: () -> Unit, onHistory: () -> Unit) {
    val keyboard = WindowInsets.ime.asPaddingValues().calculateBottomPadding()
    var typing by remember { mutableStateOf(false) }
    var typed by remember { mutableStateOf("") }
    var pages by remember { mutableStateOf(emptyList<WebVisit>()) }
    val box = LocalTyping.current
    fun leaveBar() {
        box.rest()
        state.view?.requestFocus() // it belongs to the page now
    }
    LaunchedEffect(typing, typed) { pages = if (typing && typed != state.address) browser.suggest(typed) else emptyList() }
    // A page out of sight rests.
    LifecycleStartEffect(state.view) {
        val shown = state.view
        shown?.onResume()
        onStopOrDispose { shown?.onPause() }
    }
    LaunchedEffect(inFront, state.id) { if (inFront) browser.appear() }
    BackHandler(inFront && state.canGoBack && !typing, browser::back)
    LaunchedEffect(state.id, state.opened, state.failure, state.view, typing) { bars.show() }
    val bar = if (ownBar) BROWSER_BAR_SPACE else NAV_BAR_SPACE
    state.view?.let { ScrollsBars(it, bars, ADDRESS_SPACE + bar) }
    if (state.private && !state.blank) HiddenFromRecents()
    if (tabs.covered) {
        BackHandler(inFront) { browser.setPrivate(false) }
        LockedIncognito(browser::unlockIncognito, Modifier.padding(bottom = below)) { browser.setPrivate(false) }
        return
    }

    fun open(text: String) {
        leaveBar()
        browser.open(text)
    }
    val top = WindowInsets.statusBars.asPaddingValues().calculateTopPadding()
    // While the bars move, the page has the size it has without them.
    val whole by remember(bars) { derivedStateOf { bars.hidden || bars.gone > 0f } }
    Box(Modifier.fillMaxSize().padding(top = top, bottom = below.coerceAtLeast(keyboard)).clipToBounds()) {
        val room = if (whole) Modifier.offset { IntOffset(0, (ADDRESS_SPACE.toPx() * (1f - bars.gone)).roundToInt()) }
            else Modifier.padding(top = ADDRESS_SPACE, bottom = if (keyboard > below) 0.dp else bar)
        Box(Modifier.fillMaxSize().then(room)) {
            PageArea(state, browser, onSettings)
            if (pages.isNotEmpty()) Suggestions(pages, onPick = { open(it.address) })
        }
        // Over the page, in the corner above the bar, which they follow down as it leaves.
        Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth()
            .offset { IntOffset(0, if (keyboard > below) 0 else -(bar.toPx() * (1f - bars.gone)).roundToInt()) }) {
            // It takes the video that plays; the page's others carry buttons of their own.
            AnimatedVisibility(!state.blank && state.failure.isEmpty() && !typing && keyboard <= below && (state.playing || state.finding),
                Modifier.align(Alignment.End), enter = fadeIn() + scaleIn(), exit = fadeOut() + scaleOut()) {
                DownloadButton(state.finding, browser::download, Modifier.padding(16.dp))
            }
            val notice = state.notice
            if (notice != null) NoticeStrip(notice, browser) else UndoStrip(tabs, browser)
        }
        Row(Modifier.fillMaxWidth().offset { IntOffset(0, -(ADDRESS_SPACE.toPx() * bars.gone).roundToInt()) }.height(ADDRESS_SPACE)
            .padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            SearchField(
                value = if (typing) typed else state.address,
                onValueChange = { typed = it },
                placeholder = "Search the web or enter an address",
                leading = when {
                    state.private -> GfgIcons.Hidden
                    typing || state.address.isEmpty() -> Icons.Rounded.Search
                    state.address.startsWith("https:") && state.failure.isEmpty() -> GfgIcons.Lock
                    else -> GlobeIcon
                },
                submitIcon = if (typing) Icons.AutoMirrored.Rounded.ArrowForward else if (state.loading) Icons.Rounded.Close else Icons.Rounded.Refresh,
                submitLabel = if (typing) "Open" else if (state.loading) "Stop" else "Reload",
                onSubmit = { if (typing) open(typed) else browser.reload() },
                onEnter = { open(typed) },
                modifier = Modifier.weight(1f),
                quiet = !typing,
                selectOnFocus = true,
                height = 46.dp,
                display = if (typing) VisualTransformation.None else ShortAddress,
                onFocusChange = { focused ->
                    if (focused) typed = state.address
                    typing = focused
                },
                onLeave = ::leaveBar,
                stays = typed != state.address, // its suggestions are there to be read
            )
            // A page has it in the menu under it.
            if (state.blank && !state.private && !typing) {
                IconButton(onClick = onHistory) { Icon(Icons.Rounded.History, contentDescription = "History") }
            }
            if (!state.blank && !typing) ShieldButton(hostOf(state.address), browser, onSettings)
            // The browser's own bar has it too.
            if (!ownBar) TabsButton(tabs.shown.size) { browser.listTabs(true) }
        }
        LoadingLine(state, Modifier.offset { IntOffset(0, (ADDRESS_SPACE.toPx() * (1f - bars.gone)).roundToInt() - 2.dp.roundToPx()) })
    }
    if (state.choices.isNotEmpty()) PageVideosSheet(state.choices, browser)
    state.held?.let { HeldLinkSheet(it, state.private, browser) }
}

/** Tells whether the page's ads are blocked, and turns that off and on for its [site]. */
@Composable
private fun ShieldButton(site: String, browser: BrowserViewModel, onSettings: () -> Unit) {
    val shield by browser.shield.collectAsStateWithLifecycle()
    var open by remember { mutableStateOf(false) }
    val scheme = MaterialTheme.colorScheme
    Box {
        IconButton(onClick = { open = true }) {
            Icon(if (shield == Shield.ON) FilledShieldIcon else GfgIcons.Shield, contentDescription = when (shield) {
                Shield.ON -> "Ads and trackers are blocked"
                Shield.ALLOWED -> "Ads are allowed on this site"
                Shield.OFF -> "Blocking is off"
                Shield.WAITING -> "Blocking isn't ready yet"
                Shield.FAILED -> "Blocking isn't working"
            }, tint = when (shield) {
                Shield.ON -> scheme.primary
                Shield.FAILED -> scheme.error
                else -> scheme.onSurfaceVariant
            })
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            val close = { open = false }
            when (shield) {
                Shield.ON -> if (site.isNotEmpty()) MenuItem("Allow ads on $site", close, icon = GfgIcons.Shield) { browser.allowAds(true) }
                Shield.ALLOWED -> MenuItem("Block ads on $site", close, icon = FilledShieldIcon) { browser.allowAds(false) }
                Shield.OFF -> MenuItem("Turn on blocking", close, icon = FilledShieldIcon, onClick = browser::startBlocking)
                Shield.FAILED -> MenuItem("Try again", close, icon = Icons.Rounded.Refresh, onClick = browser::startBlocking)
                Shield.WAITING -> MenuItem("Getting ready", close, icon = GfgIcons.Shield) {}
            }
            MenuItem("Blocking settings", close, icon = GfgIcons.Settings, onClick = onSettings)
        }
    }
}

/** The address without what the lock beside it says; the field itself keeps all of it. */
private val ShortAddress = VisualTransformation { text ->
    val shown = shownAddress(text.text)
    val start = if (shown.length == text.length) 0 else text.length - shown.length - (if (shown.endsWith('/') || !text.endsWith('/')) 0 else 1)
    TransformedText(AnnotatedString(shown), object : OffsetMapping {
        override fun originalToTransformed(offset: Int) = (offset - start).coerceIn(0, shown.length)
        override fun transformedToOriginal(offset: Int) = offset + start
    })
}

/** How much of the page has loaded, as a thin line under the address bar. */
@Composable
private fun LoadingLine(state: TabState, modifier: Modifier) {
    Box(modifier.fillMaxWidth().height(2.dp)) {
        if (state.view != null && state.loading) {
            LinearProgressIndicator(progress = { state.progress / 100f }, modifier = Modifier.fillMaxWidth(), gapSize = 0.dp, drawStopIndicator = {})
        }
    }
}

/** The page, or what stands in its place: the speed dial, or why the address didn't open. */
@Composable
private fun PageArea(state: TabState, browser: BrowserViewModel, onSettings: () -> Unit) {
    val view = state.view
    val shown = state.drawn && state.failure.isEmpty()
    if (view != null) {
        key(view) {
            // Until it has something to show, the page is clear rather than hidden: WebView wouldn't draw a hidden one.
            AndroidView(factory = { view.apply { (parent as? ViewGroup)?.removeView(this) } }, modifier = Modifier.fillMaxSize().clipToBounds(),
                update = { it.alpha = if (shown) 1f else 0f })
            LaunchedEffect(Unit) { view.requestFocus() }
        }
    }
    when {
        state.failure == DnsRelay.DNS_SILENT -> Cover { DnsFailure(state.failure, browser, onSettings) }
        state.failure.isNotEmpty() -> Cover {
            EmptyState(Illustration.Browser, "This page didn't open", state.failure, actionLabel = "Try again", onAction = browser::tryAgain)
        }
        state.blank -> if (!state.private) SpeedDialPage(browser)
            else Cover { EmptyState(Illustration.Vault, "Incognito", "Nothing you open here is kept. Saved files stay.") }
        // A page that stopped has its message, and a button.
        !state.drawn && state.notice == null -> Cover { MorphLoader(label = "Loading") }
    }
}

/** The chosen DNS server is why the page didn't open: another one, here or in Settings, is what helps. */
@Composable
private fun DnsFailure(reason: String, browser: BrowserViewModel, onSettings: () -> Unit) {
    val chosen by browser.dns.collectAsStateWithLifecycle()
    var choosing by remember { mutableStateOf(false) }
    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        EmptyState(Illustration.Browser, "This page didn't open", reason)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box {
                PillButton("Switch DNS", { choosing = true })
                DropdownMenu(expanded = choosing, onDismissRequest = { choosing = false }) {
                    // A server of the user's own is typed in Settings.
                    DNS_OPTIONS.filter { (code, _) -> code != chosen && code != CUSTOM }.forEach { (code, name) ->
                        MenuItem(name, { choosing = false }) { browser.useDns(code) }
                    }
                }
            }
            PillButton("DNS settings", onSettings, kind = PillKind.Tonal)
        }
        PillButton("Try again", browser::tryAgain, kind = PillKind.Ghost)
    }
}

/** Something in the page's place; it scrolls when the keyboard leaves little room. */
@Composable
private fun Cover(content: @Composable () -> Unit) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Box(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(SCREEN_EDGE), contentAlignment = Alignment.Center) { content() }
    }
}

/** Pages opened before that match what is typed, over the page. */
@Composable
private fun Suggestions(pages: List<WebVisit>, onPick: (WebVisit) -> Unit) {
    TintedCard(Modifier.fillMaxWidth().padding(horizontal = SCREEN_EDGE, vertical = 4.dp).partOfTyping()) {
        LazyColumn {
            items(pages, key = { it.address }) { page ->
                TwoLines(GlobeIcon, page.title.ifEmpty { page.address }, page.address) { onPick(page) }
            }
        }
    }
}

/** A tappable row: an icon, a line, and a smaller one under it, which gives way in the middle. */
@Composable
private fun TwoLines(icon: ImageVector, first: String, second: String, trailing: (@Composable () -> Unit)? = null, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).heightIn(min = 56.dp).padding(horizontal = 16.dp, vertical = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
        Column(Modifier.weight(1f)) {
            Text(first, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(second, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.MiddleEllipsis,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        trailing?.invoke()
    }
}

/** A message about the page, over its foot, with the button that helps. */
@Composable
fun NoticeStrip(notice: PageNotice, browser: BrowserViewModel) =
    Strip(notice.text, notice.action?.label, browser::act, browser::dismiss)

/** Offers to open the tabs that were just closed again. */
@Composable
fun UndoStrip(tabs: TabsState, browser: BrowserViewModel) {
    if (tabs.undo.isNotEmpty() && !tabs.private) Strip(tabs.undo, "Undo", browser::undo, browser::dropUndo)
}

@Composable
private fun Strip(text: String, action: String?, onAction: () -> Unit, onDismiss: () -> Unit) {
    TintedCard(Modifier.fillMaxWidth().padding(horizontal = SCREEN_EDGE).padding(bottom = 8.dp)) {
        Row(Modifier.padding(start = 16.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(text, maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.weight(1f).padding(vertical = 10.dp).semantics { liveRegion = LiveRegionMode.Polite })
            action?.let { PillButton(it, onAction, kind = PillKind.Ghost) }
            IconButton(onClick = onDismiss) { Icon(Icons.Rounded.Close, contentDescription = "Dismiss") }
        }
    }
}

/**
 * The bar under the pages while browsing, in the app bar's place: Back, Forward, Home, the open [tabs], and the menu,
 * which leads to the app's other [places] too.
 */
@Composable
fun BrowserBar(state: TabState, tabs: TabsState, browser: BrowserViewModel, places: List<NavItem>, onHistory: () -> Unit, onPlace: (NavItem) -> Unit) {
    GlassSurface(Modifier.fillMaxWidth(), shape = RectangleShape, shadow = 0.dp) {
        Row(Modifier.navigationBarsPadding().fillMaxWidth().height(BROWSER_BAR_SPACE).padding(horizontal = 8.dp),
            horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = browser::back, enabled = state.canGoBack) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = "Back") }
            IconButton(onClick = browser::forward, enabled = state.canGoForward) {
                Icon(Icons.AutoMirrored.Rounded.ArrowForward, contentDescription = "Forward")
            }
            IconButton(onClick = browser::home, enabled = !state.blank) { Icon(HomeIcon, contentDescription = "Home") }
            TabsButton(tabs.shown.size) { browser.listTabs(true) }
            var open by remember { mutableStateOf(false) }
            Box {
                IconButton(onClick = { open = true }) { Icon(Icons.Rounded.Menu, contentDescription = "Menu") }
                DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                    val close = { open = false }
                    MenuItem("New tab", close, icon = Icons.Rounded.Add, onClick = browser::openTab)
                    if (!state.blank) MenuItem("Download page link", close, icon = Icons.Rounded.Link, onClick = browser::readLink)
                    if (!state.blank && !state.private) MenuItem("Add to speed dial", close, icon = Icons.Rounded.StarOutline, onClick = browser::addPage)
                    if (!state.private) MenuItem("History", close, icon = Icons.Rounded.History, onClick = onHistory)
                    HorizontalDivider()
                    places.forEach { place -> MenuItem(place.label, close, icon = place.icon) { onPlace(place) } }
                }
            }
        }
    }
}

/** Offers the video that plays, from a button over the page: the app icon's tile with an arrow and a tray. */
@Composable
private fun DownloadButton(finding: Boolean, onClick: () -> Unit, modifier: Modifier) {
    val tile = RoundedCornerShape(24)
    Box(
        modifier.size(54.dp).shadow(6.dp, tile).clip(tile).background(Brush.linearGradient(ICON_COLORS))
            .clickable(enabled = !finding, role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        if (finding) {
            CircularProgressIndicator(Modifier.size(24.dp).semantics { contentDescription = "Looking for the video" }, Color.White, strokeWidth = 2.5.dp)
        } else {
            Icon(BoldDownloadIcon, contentDescription = "Download the playing video", modifier = Modifier.size(28.dp), tint = Color.White)
        }
    }
}

// The app icon's gradient, as scripts/make_icons.py draws it.
private val ICON_COLORS = listOf(Color(0xFFF43F5E), Color(0xFFBE123C))

/**
 * Whether a page that scrolls by [room] pixels can have the [bars]' height too. One little longer than the screen would
 * then fit it and jump back to its top, which brings the bars back, over and over. One that doesn't scroll as a whole
 * (0) may have a part that does.
 */
internal fun roomForPage(room: Int, bars: Int): Boolean = room <= 0 || room >= 2 * bars

/** Hides and shows the [bars], [height] together, by how the page is scrolled: as a whole, or a part of it under the finger. */
@SuppressLint("ClickableViewAccessibility") // it only watches; the page gets every touch
@Composable
private fun ScrollsBars(view: WebView, bars: HidingBars, height: Dp) {
    val pixels = with(LocalDensity.current) { height.roundToPx() }
    DisposableEffect(view, bars, pixels) {
        var touchedAt = 0L
        var turnedAt = 0L
        // From the second finger until all have left, the page is zoomed: bars that moved then would move the page
        // under the fingers, which scrolls it, which moves the bars.
        var pinched = false
        var finger = 0f
        fun scrolled(down: Float) {
            // A page that has just been given another size moves by itself.
            val now = SystemClock.uptimeMillis()
            if (now - turnedAt < SETTLE_MS) return
            if (!bars.hidden && !roomForPage((view as? PageView)?.scrollRoom ?: 0, pixels)) return
            val before = bars.hidden
            bars.scrolled(down)
            if (bars.hidden != before) turnedAt = now
        }
        view.setOnTouchListener { _, event ->
            // Places on the screen: the page itself moves with the bars.
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    finger = event.rawY
                    pinched = false
                }
                MotionEvent.ACTION_POINTER_DOWN -> pinched = true
                MotionEvent.ACTION_MOVE -> {
                    val still = !view.canScrollVertically(1) && !view.canScrollVertically(-1)
                    if (still && !pinched) scrolled(finger - event.rawY)
                    finger = event.rawY
                }
            }
            touchedAt = SystemClock.uptimeMillis()
            false
        }
        view.setOnScrollChangeListener { _, _, y, _, before ->
            if (pinched) return@setOnScrollChangeListener
            if (y <= 0) bars.show() else if (SystemClock.uptimeMillis() - touchedAt < FLING_MS) scrolled((y - before).toFloat())
        }
        onDispose {
            view.setOnTouchListener(null)
            view.setOnScrollChangeListener(null)
        }
    }
}

/** The page's videos to choose from: quality, length, and size, and the file each comes from. */
@Composable
private fun PageVideosSheet(videos: List<PageVideo>, browser: BrowserViewModel) {
    GlassSheet(onDismiss = browser::closeChoices) {
        Column(Modifier.fillMaxWidth().padding(horizontal = SCREEN_EDGE).padding(bottom = 12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("${videos.size} videos on this page", style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(top = 8.dp))
            TintedCard(Modifier.fillMaxWidth()) {
                LazyColumn(Modifier.heightIn(max = 360.dp)) {
                    items(videos) { video ->
                        TwoLines(CameraIcon, factsOf(video), fileOf(video), onClick = { browser.show(video) }, trailing = {
                            if (video.playing) {
                                Icon(PlayIcon, contentDescription = "Playing", tint = MaterialTheme.colorScheme.primary)
                            }
                        })
                    }
                }
            }
            PillButton("Use the page's link", browser::readLink, icon = Icons.Rounded.Link, kind = PillKind.Ghost)
        }
    }
}

/** What can be done with a link held down. */
@Composable
private fun HeldLinkSheet(link: HeldLink, private: Boolean, browser: BrowserViewModel) {
    val context = LocalContext.current
    GlassSheet(onDismiss = browser::letGo) {
        Column(Modifier.fillMaxWidth().padding(horizontal = SCREEN_EDGE).padding(bottom = 12.dp)) {
            if (link.text.isNotEmpty()) Text(link.text, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(link.address, style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis,
                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(bottom = 8.dp))
            LinkChoice(Icons.Rounded.Add, "Open in a new tab") { browser.openHeld(private) }
            if (!private) LinkChoice(GfgIcons.Hidden, "Open in Incognito") { browser.openHeld(true) }
            LinkChoice(GfgIcons.Download, "Download", browser::readHeld)
            LinkChoice(GfgIcons.Copy, "Copy link") {
                val copied = ClipData.newPlainText("Link", link.address)
                context.getSystemService(ClipboardManager::class.java).setPrimaryClip(copied)
                browser.letGo()
            }
        }
    }
}

@Composable
private fun LinkChoice(icon: ImageVector, label: String, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clip(GfgShapes.field).clickable(onClick = onClick).heightIn(min = 52.dp).padding(horizontal = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(16.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
        Text(label, style = MaterialTheme.typography.bodyLarge)
    }
}

/** "1080p • 0:24 • 18.2 MB", from what is known of it. */
private fun factsOf(video: PageVideo): String = listOfNotNull(
    if (video.height > 0) "${video.height}p" else null,
    if (video.duration > 0) formatDuration(video.duration) else null,
    if (video.size > 0) formatBytes(video.size) else null,
).joinToString(DOT).ifEmpty { "Video" }

private fun fileOf(video: PageVideo): String {
    val parts = urlSplit(video.address)
    val name = parts.path.substringAfterLast('/')
    return if (name.isEmpty()) parts.hostname else "$name from ${parts.hostname}"
}

/** How many screens keep the app out of the list of recent apps now, and how many of them out of screenshots too. */
private var unlisted = 0
private var unpictured = 0

/**
 * While an Incognito page or a vault's downloads are open, the phone's list of recent apps keeps no picture of them.
 * With [screenshots] off, none can be taken either. Several screens may ask for this at once.
 */
@Composable
fun HiddenFromRecents(screenshots: Boolean = true) {
    val activity = LocalActivity.current ?: return
    DisposableEffect(activity, screenshots) {
        fun count(change: Int) {
            unlisted += change
            if (!screenshots) unpictured += change
            val listsApart = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
            if (listsApart) activity.setRecentsScreenshotEnabled(unlisted == 0)
            if (unpictured > 0 || (!listsApart && unlisted > 0)) activity.window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
            else activity.window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
        }
        count(1)
        onDispose { count(-1) }
    }
}

/**
 * A page's video over the whole screen, turned to its shape ([portrait] null until that is known); Back
 * goes back to the page.
 */
@Composable
fun FullScreenVideo(content: View, portrait: Boolean?, onLeave: () -> Unit) {
    val activity = LocalActivity.current
    BackHandler(onBack = onLeave)
    DisposableEffect(content) {
        val bars = activity?.let { WindowInsetsControllerCompat(it.window, it.window.decorView) }
        bars?.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        bars?.hide(WindowInsetsCompat.Type.systemBars())
        onDispose {
            bars?.show(WindowInsetsCompat.Type.systemBars())
            activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
    }
    // A phone already turned went full screen by that, and leaves it when it is turned back.
    val turned = remember(content) { activity?.resources?.configuration?.orientation == Configuration.ORIENTATION_LANDSCAPE }
    LaunchedEffect(portrait) { if (!turned || portrait == true) activity?.turnTo(portrait) }
    AndroidView(
        factory = { context ->
            FrameLayout(context).apply {
                setBackgroundColor(AndroidColor.BLACK)
                (content.parent as? ViewGroup)?.removeView(content)
                addView(content, ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            }
        },
        modifier = Modifier.fillMaxSize(),
        onRelease = { it.removeAllViews() },
    )
}

/** Turn the window to a video's shape, either way up; nothing changes while the shape isn't known (null). */
internal fun Activity.turnTo(portrait: Boolean?) {
    requestedOrientation = when (portrait) {
        null -> return
        true -> ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT
        false -> ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
    }
}
