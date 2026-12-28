package com.gfgroyal.mediadownloader.ui

import android.annotation.SuppressLint
import android.app.Application
import android.content.Context
import android.os.Bundle
import android.util.Log
import android.view.ContextThemeWrapper
import android.webkit.ServiceWorkerClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.browser.BrowserProfiles
import com.gfgroyal.mediadownloader.browser.BrowserTab
import com.gfgroyal.mediadownloader.browser.Offer
import com.gfgroyal.mediadownloader.browser.PageAction
import com.gfgroyal.mediadownloader.browser.PageEvents
import com.gfgroyal.mediadownloader.browser.PageNotice
import com.gfgroyal.mediadownloader.browser.SpeedDials
import com.gfgroyal.mediadownloader.browser.TabGroup
import com.gfgroyal.mediadownloader.browser.TabHost
import com.gfgroyal.mediadownloader.browser.TabSet
import com.gfgroyal.mediadownloader.browser.TabState
import com.gfgroyal.mediadownloader.browser.WebPage
import com.gfgroyal.mediadownloader.browser.hostOf
import com.gfgroyal.mediadownloader.browser.openWebViewUpdate
import com.gfgroyal.mediadownloader.core.PageVideo
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.core.WebSession
import com.gfgroyal.mediadownloader.core.allowsSite
import com.gfgroyal.mediadownloader.core.browseAddress
import com.gfgroyal.mediadownloader.core.searchPage
import com.gfgroyal.mediadownloader.core.showsAccount
import com.gfgroyal.mediadownloader.core.siteForHost
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.core.webAddress
import com.gfgroyal.mediadownloader.data.OpenTab
import com.gfgroyal.mediadownloader.data.SpeedDial
import com.gfgroyal.mediadownloader.data.WebVisit
import com.gfgroyal.mediadownloader.data.matching
import com.gfgroyal.mediadownloader.engine.DnsRelay
import java.io.File
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** How the ad blocking stands on the page in front. */
enum class Shield { ON, ALLOWED, OFF, WAITING, FAILED }

/** The tabs of both modes, for the list of them. */
data class TabsState(
    /** The list is open. */
    val listed: Boolean = false,
    /** Incognito is in front. */
    val private: Boolean = false,
    /** Incognito's tabs wait for the phone's screen lock. */
    val locked: Boolean = false,
    val normal: List<TabState> = emptyList(),
    val incognito: List<TabState> = emptyList(),
    /** The id of the tab in front. */
    val front: Int = 0,
    /** The groups of both modes, by their id. */
    val sets: Map<Int, TabSet> = emptyMap(),
    /** The tabs of the groups that were closed and are kept. */
    val shelf: Map<Int, List<TabState>> = emptyMap(),
    /** How many tabs were closed last, which can be opened again. */
    val reopens: Int = 0,
    /** What was just closed, while Undo is offered. */
    val undo: String = "",
) {
    val shown: List<TabState> get() = if (private) incognito else normal
    /** The lock is in the place of what is in front. */
    val covered: Boolean get() = private && locked
}

/**
 * The Browser tab of the app: its own tabs, in Normal and Incognito (the desktop's `browser_ctrl.py`).
 * WebView loads with the first page. Normal's tabs come back after a restart; Incognito's share one profile,
 * which is forgotten when the last of them closes. Only a few pages are kept open at once.
 */
class BrowserViewModel(application: Application) : AndroidViewModel(application), TabHost {
    private val graph = application.app
    private val profiles = graph.browserProfiles
    private val visits = graph.db.visits()
    private val store = graph.db.openTabs()
    override val scope: CoroutineScope get() = viewModelScope

    private val speedDials = graph.speedDials
    val dials: StateFlow<List<SpeedDial>> = speedDials.all.stateIn(viewModelScope, SharingStarted.WhileSubscribed(DIALS_KEPT_MS), emptyList())
    /** The sites' icons, by [SpeedDials.siteOf]. */
    val icons: StateFlow<Map<String, File>> = speedDials.icons

    private val normal = TabGroup<BrowserTab>()
    private val incognito = TabGroup<BrowserTab>()
    private var private = false
    private var lastId = 0
    private val group: TabGroup<BrowserTab> get() = if (private) incognito else normal
    private val front: BrowserTab get() = checkNotNull(group.front)

    @SuppressLint("StaticFieldLeak") // the app's own context again once the window closes
    private var place: Context = application
    private var dark = false
    /** Where pages open: [place], with a light or dark theme, which WebView passes on to them. */
    private val window: Context
        get() = ContextThemeWrapper(place, if (dark) android.R.style.Theme_Material_NoActionBar else android.R.style.Theme_Material_Light_NoActionBar)
    private var ordinary: BrowserProfiles.Data? = null
    private var session: BrowserProfiles.Data? = null // Incognito's, while it has a page

    private val sets = mutableMapOf<Int, TabSet>()
    private var lastSet = 0

    /** Tabs closed at once are opened again at once. */
    private class Closed(val tab: OpenTab, val pages: Bundle?)
    private val closed = ArrayDeque<List<Closed>>()
    private val shelf = mutableMapOf<Int, List<Closed>>() // the closed groups that are kept
    private var undoing: Job? = null
    private var takeBack: () -> Unit = {}
    private var restored = false
    private var stored = emptyList<OpenTab>()
    private var saving: Job? = null
    private var trimming: Job? = null

    private val shown: MutableStateFlow<TabState>
    private val listed: MutableStateFlow<TabsState>
    /** The tab in front. */
    val state: StateFlow<TabState>
    val tabs: StateFlow<TabsState>
    private val offered = Channel<Offer>(Channel.BUFFERED)
    val offers: Flow<Offer> = offered.receiveAsFlow()
    private val finished = Channel<Unit>(Channel.CONFLATED)
    /** The site a tab was opened to sign in to is signed in, and the tab has closed. */
    val signedIn: Flow<Unit> = finished.receiveAsFlow()

    init {
        normal.add(newTab(false))
        shown = MutableStateFlow(front.state)
        listed = MutableStateFlow(TabsState())
        state = shown.asStateFlow()
        tabs = listed.asStateFlow()
        publish()
        viewModelScope.launch { restore() }
        // Pages that are open go through a DNS server chosen meanwhile, too.
        viewModelScope.launch {
            graph.settings.flow.map { it.dns to it.dnsCustom }.distinctUntilChanged()
                .collect {
                    if (ordinary != null || session != null) graph.webRoute.settle {}
                    if (front.state.failure == DnsRelay.DNS_SILENT) tryAgain()
                }
        }
        viewModelScope.launch {
            graph.settings.flow.map { it.zoomAnyPage }.distinctUntilChanged().collect { on -> if (on) (normal.tabs + incognito.tabs).forEach(BrowserTab::allowZoom) }
        }
    }

    // ── The address bar ──────────────────────────────────────────────────────

    /** Open what was typed in the address bar: an address, or a web search for words. */
    fun open(text: String) {
        val address = browseAddress(text, graph.settings.current.let { searchPage(it.search, it.searchCustom) })
        if (address.isNotEmpty()) {
            front.open(address)
            trim()
        } else if (text.isNotBlank()) {
            graph.say("That address can't be opened")
        }
    }

    /** Open in Browser: a link from Downloads, always in Normal, whose downloads remember their page. */
    fun openLink(url: String) {
        setPrivate(false)
        if (!front.state.blank) openTab()
        open(url)
    }

    /** Pages from Normal's history that match what is being typed; none in Incognito. */
    suspend fun suggest(text: String): List<WebVisit> =
        if (private || text.isBlank()) emptyList() else visits.all().matching(text, SUGGESTIONS)

    /** Back a page, or from a tab's first one, to the tab that opened it or the speed dial. */
    fun back() {
        val tab = front
        if (!tab.state.canReturn && !tab.canGoBack && tab.opener != null && tab.opener in group.tabs) close(listOf(tab.state.id)) else tab.back()
    }

    fun forward() = front.forward()

    /** Show the speed dial in the tab's place. */
    fun home() = front.home()

    fun reload() = front.reload()

    /** Try the address that failed once more. */
    fun tryAgain() = front.open(front.state.address)

    // ── The shield ───────────────────────────────────────────────────────────

    /** Whether ads are blocked on the page in front. */
    val shield: StateFlow<Shield> = combine(graph.blocker.flow, graph.settings.flow, shown) { blocker, settings, tab ->
        when {
            !settings.blockAds -> Shield.OFF
            allowsSite(graph.blocker.allowed(tab.private), hostOf(tab.address)) -> Shield.ALLOWED
            blocker.ready -> Shield.ON
            blocker.failed && !blocker.busy -> Shield.FAILED
            else -> Shield.WAITING
        }
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(DIALS_KEPT_MS), Shield.WAITING)

    /** Let the ads of the site in front through, or block them again; the page loads once more. */
    fun allowAds(on: Boolean) {
        graph.blocker.allow(hostOf(front.state.address), on, private)
        reload()
    }

    /** Turn blocking on, or try again to fetch its lists. */
    fun startBlocking() {
        graph.blocker.turn(true)
        graph.blocker.whenSettled { if (!front.state.blank && graph.blocker.flow.value.ready) reload() }
    }

    /** The DNS server chosen in Settings. */
    val dns: StateFlow<String> = graph.settings.flow.map { it.dns }.stateIn(viewModelScope, SharingStarted.Eagerly, graph.settings.current.dns)

    /** Look names up with another DNS server; the page that didn't open tries again with it. */
    fun useDns(code: String) = graph.settings.update { it.copy(dns = code) }

    /** The Browser is on the screen: the page in front opens if it sleeps. */
    fun appear() {
        front.show()
        trim()
    }

    /** The window the pages' menus and dialogs open in. */
    fun showIn(context: Context) {
        place = context
        (normal.tabs + incognito.tabs).forEach { it.showIn(window) }
    }

    /** Pages are light or dark as the app is. */
    fun followTheme(dark: Boolean) {
        if (this.dark == dark) return
        this.dark = dark
        showIn(place)
    }

    // ── The tabs ─────────────────────────────────────────────────────────────

    private fun newTab(private: Boolean, address: String = "", title: String = "", set: Int = 0, pages: Bundle? = null, opener: BrowserTab? = null,
                       signIn: Site? = null) = BrowserTab(this, ++lastId, private, address, title, set, pages, opener, signIn)

    /** A new tab, with the speed dial; an empty one in front will do. */
    fun openTab() {
        if (!front.state.blank) newTab(private).let { group.add(it); bringUp(it) }
        listTabs(false)
    }

    /** Open [address] in a tab of its own, in front or, for a link held down, behind this one. */
    private fun openBeside(address: String, private: Boolean, opener: BrowserTab?, inFront: Boolean) {
        val into = if (private) incognito else normal
        val tab = newTab(private, address, set = opener?.state?.set ?: 0, opener = opener) // it joins the group of the page it is from
        into.add(tab, beside = opener)
        if (inFront) bringUp(tab) else publish()
    }

    override fun openBeside(tab: BrowserTab, address: String) = openBeside(address, tab.private, tab, inFront = isFront(tab))

    override fun updateWebView(): Boolean = getApplication<Application>().openWebViewUpdate()

    /** The held link's menu: open it in a new tab, which waits behind this one. */
    fun openHeld(private: Boolean) {
        val tab = front
        val address = tab.state.held?.address ?: return
        tab.letGo()
        if (private && !canHide()) return
        openBeside(address, private, tab.takeIf { it.private == private }, inFront = false)
        graph.say(if (private && !tab.private) "Opened in Incognito" else "Opened in a new tab")
    }

    fun readHeld() {
        val address = front.state.held?.address ?: return
        front.letGo()
        offer(Offer.Link(address, private))
    }

    fun letGo() = front.letGo()

    /** Put a tab in front. */
    fun show(id: Int) {
        group.tabs.firstOrNull { it.state.id == id }?.let(::bringUp)
        listTabs(false)
    }

    private fun bringUp(tab: BrowserTab) {
        if (!isFront(tab)) front.takePicture()
        private = tab.private
        group.show(tab)
        publish()
        tab.show()
        trim()
    }

    /** Close these tabs of the mode in front. */
    fun close(ids: Collection<Int>) {
        val leaving = group.tabs.filter { it.state.id in ids }
        val kept = remember(leaving)
        if (kept.isNotEmpty()) {
            closed.addLast(kept)
            while (closed.size > MAX_CLOSED) closed.removeFirst()
            offerUndo(kept.singleOrNull()?.let { "Closed ${leaving.first { tab -> !tab.state.blank }.state.name}" } ?: "Closed ${kept.size} tabs") {
                reopen(stay = true)
            }
        }
        end(leaving)
    }

    /** Close every tab of the mode in front. */
    fun closeAll() = close(group.tabs.map { it.state.id })

    /** What is kept of [tabs] to open them again: nothing of Incognito's, of new ones, and of those opened to sign in. */
    private fun remember(tabs: List<BrowserTab>): List<Closed> =
        tabs.filter { !it.private && !it.state.blank && it.signIn == null }.map { Closed(rowOf(it), it.remember()) }

    private fun end(tabs: List<BrowserTab>) {
        if (tabs.isEmpty()) return
        val wasFront = tabs.any(::isFront)
        tabs.forEach { tab ->
            tab.close()
            group.remove(tab, tab.opener)
        }
        settle(wasFront)
    }

    private fun offerUndo(what: String, back: () -> Unit) {
        takeBack = back
        listed.update { it.copy(undo = what) }
        undoing?.cancel()
        undoing = viewModelScope.launch {
            delay(UNDO_MS)
            listed.update { it.copy(undo = "") }
        }
    }

    fun undo() {
        dropUndo()
        takeBack()
    }

    fun dropUndo() {
        undoing?.cancel()
        listed.update { it.copy(undo = "") }
    }

    /** After tabs have closed: Incognito ends with its last one, and Normal always has one. */
    private fun settle(changed: Boolean) {
        if (incognito.tabs.isEmpty()) endSession()
        if (group.tabs.isEmpty()) {
            private = false
            if (normal.tabs.isEmpty()) {
                normal.add(newTab(false))
                listed.update { it.copy(listed = false) }
            }
        }
        publish()
        // With the list open, the next page can wait until it is chosen.
        if (changed && !listed.value.listed) appear()
    }

    /** Open the tabs closed last again, where they were, and go to them unless they only return to the list ([stay]). */
    fun reopen(stay: Boolean = false) {
        dropUndo()
        bringBack(closed.removeLastOrNull() ?: return, stay)
    }

    private fun bringBack(last: List<Closed>, stay: Boolean) {
        if (!stay) setPrivate(false)
        val untouched = normal.tabs.singleOrNull()?.takeIf { it.state.blank && !it.state.canReturn }
        val back = last.map { was ->
            val row = was.tab
            if (row.setId > 0) sets.getOrPut(row.setId) { TabSet(row.setId, row.setName, row.setColor) }
            newTab(false, row.address, row.title, row.setId, was.pages).also { normal.add(it, row.position) }
        }
        val front = back[last.indexOfFirst { it.tab.front }.coerceAtLeast(0)]
        if (!stay) {
            bringUp(front)
        } else if (last.any { it.tab.front }) {
            normal.show(front)
        }
        // The empty tab only stood in for the ones that were closed.
        if (untouched != null && normal.front !== untouched) {
            untouched.close()
            normal.remove(untouched)
        }
        publish()
        if (!stay) listTabs(false) else if (!listed.value.listed) appear()
    }

    // ── History ──────────────────────────────────────────────────────────────

    /** The pages opened in Normal, the last one first. */
    val history: StateFlow<List<WebVisit>?> = visits.latest().stateIn(viewModelScope, SharingStarted.WhileSubscribed(DIALS_KEPT_MS), null)

    /** Forget these pages. */
    fun forget(pages: Collection<WebVisit>) {
        // SQLite takes only so many addresses at once.
        viewModelScope.launch { pages.map { it.address }.chunked(500).forEach { visits.forget(it) } }
    }

    /** Forget every page, and the tabs that could be opened again. What sites keep stays. */
    fun clearHistory() {
        viewModelScope.launch { visits.clear() }
        closed.clear()
        dropUndo()
        publish()
    }

    /** Open pages from the history in tabs of their own in Normal, the first in front, as one group if [together]. */
    fun openPages(pages: List<WebVisit>, together: Boolean) {
        if (pages.isEmpty()) return
        setPrivate(false)
        val empty = front.takeIf { it.state.blank && !it.state.canReturn }
        val tabs = pages.map { page -> newTab(false, page.address, page.title).also { normal.add(it) } }
        if (together) putTogether(tabs.map { it.state.id }, "", TabSet.nextColor(sets.values))
        bringUp(tabs.first())
        // It only held the place of the pages.
        empty?.let { it.close(); normal.remove(it) }
        publish()
        listTabs(false)
    }

    // ── Groups of tabs ───────────────────────────────────────────────────────

    /** Put these tabs in one group, where the first of them stands: the group one of them is in, or a new one. */
    fun putTogether(ids: Collection<Int>, name: String, color: Int) {
        val some = group.tabs.filter { it.state.id in ids }
        if (some.isEmpty()) return
        val id = some.firstOrNull { it.state.set in sets }?.state?.set ?: ++lastSet
        sets[id] = TabSet(id, name.trim(), color)
        group.move(some, beside = some.first(), after = true)
        some.forEach { it.join(id) }
        publish()
    }

    /** Add these tabs to a group. */
    fun putIn(set: Int, ids: Collection<Int>) {
        val some = group.tabs.filter { it.state.id in ids }
        val last = group.tabs.lastOrNull { it.state.set == set && it !in some } ?: return
        group.move(some, beside = last, after = true)
        some.forEach { it.join(set) }
        publish()
    }

    /** Move these tabs before or [after] the ones of another card. */
    fun move(ids: Collection<Int>, beside: List<Int>, after: Boolean) {
        val other = group.tabs.filter { it.state.id in beside }.let { if (after) it.lastOrNull() else it.firstOrNull() } ?: return
        group.move(group.tabs.filter { it.state.id in ids }, other, after)
        publish()
    }

    fun changeSet(id: Int, name: String, color: Int) {
        if (id !in sets) return
        sets[id] = TabSet(id, name.trim(), color)
        publish()
    }

    /** Take these tabs out of their group; a group without tabs is gone. */
    fun takeOut(ids: Collection<Int>) {
        val some = group.tabs.filter { it.state.id in ids }
        val set = some.firstOrNull()?.state?.set ?: return
        group.tabs.lastOrNull { it.state.set == set && it !in some }?.let { group.move(some, beside = it, after = true) }
        some.forEach { it.join(0) }
        publish()
    }

    /** A new tab in a group. */
    fun openTabIn(set: Int) {
        newTab(private, set = set).let { group.add(it, beside = group.tabs.lastOrNull { tab -> tab.state.set == set }); bringUp(it) }
        listTabs(false)
    }

    /** Close a group but keep it among the groups, to open again. Incognito keeps none. */
    fun closeSet(id: Int) {
        val leaving = group.tabs.filter { it.state.set == id }
        val kept = remember(leaving)
        if (kept.isEmpty()) return end(leaving)
        shelf[id] = kept
        offerUndo("Closed ${checkNotNull(sets[id]).label(leaving.size)}") { openSet(id, asItWas = true) }
        end(leaving)
    }

    /** Open a closed group's tabs; the one that was in front is again only when that is undone ([asItWas]). */
    fun openSet(id: Int, asItWas: Boolean = false) {
        val kept = shelf.remove(id) ?: return
        bringBack(if (asItWas) kept else kept.map { Closed(it.tab.copy(front = false), it.pages) }, stay = true)
    }

    /** Close a group for good. */
    fun deleteSet(id: Int) {
        val set = sets[id] ?: return
        val kept = shelf.remove(id) ?: return close(group.tabs.filter { it.state.set == id }.map { it.state.id })
        offerUndo("Deleted ${set.label(kept.size)}") {
            sets[id] = set
            shelf[id] = kept
            publish()
        }
        publish()
    }

    /** Open or close the list of tabs. */
    fun listTabs(open: Boolean) {
        if (open == listed.value.listed) return
        if (open) front.takePicture()
        listed.update { it.copy(listed = open) }
        if (!open) appear()
    }

    /** Switch between Normal's tabs and Incognito's. An Incognito that holds nothing yet ends here. */
    fun setPrivate(on: Boolean) {
        if (on == private) return
        if (on && !canHide()) return
        val left = front
        if (!on && left.state.blank) {
            incognito.remove(left)
            if (incognito.tabs.isEmpty()) endSession()
        }
        if (on && incognito.tabs.isEmpty()) incognito.add(newTab(true))
        left.takePicture()
        private = on
        publish()
        if (!listed.value.listed) appear()
    }

    private fun canHide(): Boolean {
        if (!profiles.separate) front.say(PageNotice("Update Android System WebView to use Incognito", PageAction.UPDATE))
        return profiles.separate
    }

    /** The app was left: Incognito's pages wait for the phone's screen lock, when Settings says so. */
    fun lockIncognito() {
        if (!graph.settings.current.lockIncognito || incognito.tabs.all { it.state.blank }) return
        incognito.tabs.forEach(BrowserTab::leaveFullScreen)
        listed.update { it.copy(locked = true) }
        offer(Offer.Forget)
    }

    fun unlockIncognito() = listed.update { it.copy(locked = false) }

    /** Incognito is over: what its pages stored goes, and what the sheet shows of them. */
    private fun endSession() {
        val over = session ?: return
        session = null
        over.workers.setServiceWorkerClient(null)
        profiles.clear(over)
        graph.blocker.forgetPrivate()
        unlockIncognito()
        offer(Offer.Forget)
    }

    /** Put the pages out of sight the longest to sleep, but for those that play. */
    private fun trim() {
        trimming?.cancel()
        trimming = viewModelScope.launch {
            delay(SETTLE_MS)
            val idle = (normal.tabs + incognito.tabs).filter { it.awake && !isFront(it) }.sortedByDescending { it.shownAt }.drop(MAX_AWAKE - 1)
            for (tab in idle) if (!tab.isPlaying() && !isFront(tab)) tab.sleep()
        }
    }

    // ── What the tabs ask for ────────────────────────────────────────────────

    override fun newPage(tab: BrowserTab, events: PageEvents): WebPage {
        val data = if (tab.private) session ?: opened(profiles.newPrivate()).also { session = it }
            else openNormal()
        return WebPage(window, profiles, data, tab.private, graph.webRoute, graph.blocker, { graph.settings.current.zoomAnyPage }, events)
    }

    /** Normal's profile, whose session at a site its downloads can use. */
    private fun openNormal(): BrowserProfiles.Data = ordinary ?: opened(BrowserProfiles.NORMAL).also {
        ordinary = it
        graph.signIns.browser = it.cookies
    }

    /** A profile, whose workers' requests are noted for the page they may belong to. */
    private fun opened(name: String): BrowserProfiles.Data = profiles.open(name).also { data ->
        data.workers.setServiceWorkerClient(object : ServiceWorkerClient() {
            override fun shouldInterceptRequest(request: WebResourceRequest): WebResourceResponse? {
                val headers = request.requestHeaders.orEmpty().mapKeys { it.key.lowercase() }
                val site = headers["referer"] ?: headers["origin"].orEmpty()
                if (graph.blocker.blocks(hostOf(site), data === session)) graph.blocker.stop(request, site)?.let { return it }
                viewModelScope.launch { (if (data === session) incognito else normal).tabs.forEach { it.note(request, site) } }
                return null
            }
        })
        data.workers.serviceWorkerWebSettings.apply {
            allowFileAccess = false
            allowContentAccess = false
        }
    }

    override fun changed(tab: BrowserTab) = publish()

    override fun isFront(tab: BrowserTab): Boolean = tab.private == private && group.front === tab

    override fun offer(offer: Offer) {
        offered.trySend(offer)
    }

    override suspend fun visited(address: String, title: String, again: Boolean) =
        if (again) visits.name(address, title) else visits.note(address, title)

    // ── Signing in ───────────────────────────────────────────────────────────

    /**
     * Sign in to [site] for its downloads: at once when the Browser is signed in there with a session they don't use
     * yet, else in a tab of its own, which closes when that is done. True when the tab opened.
     */
    fun signIn(site: Site): Boolean {
        val able = normalReady()
        if (able && graph.signIns.session(site).let { it == WebSession.NEW || it == WebSession.CHANGED } && graph.signIns.use(site)) {
            graph.say("Signed in to ${site.label}")
            return false
        }
        setPrivate(false)
        val tab = normal.tabs.firstOrNull { it.signIn == site } ?: newTab(false, site.loginUrl, signIn = site).also { normal.add(it) }
        bringUp(tab)
        listTabs(false)
        return true
    }

    /** Forget the sign-in at [site], for downloads and in the Browser. */
    fun signOut(site: Site) {
        normalReady()
        graph.signIns.signOut(site)
        graph.say("Signed out of ${site.label}")
    }

    private fun normalReady(): Boolean = try {
        openNormal()
        true
    } catch (error: RuntimeException) {
        Log.e(TAG, "WebView can't start: ${error.javaClass.name}")
        false
    }

    override fun settled(tab: BrowserTab) {
        val site = signInSite(tab) ?: return
        val wanted = tab.signIn != null
        if (!site.showsAccount) {
            if (wanted) tab.say(PageNotice("Signed in to ${site.label}?", PageAction.SIGNED_IN))
            return
        }
        when (graph.signIns.session(site)) {
            WebSession.NONE -> Unit
            WebSession.SAME -> if (wanted) tab.say(PageNotice("Sign in again, or with another account"))
            WebSession.NEW, WebSession.CHANGED -> useSignIn(tab)
        }
    }

    override fun useSignIn(tab: BrowserTab) {
        val site = signInSite(tab) ?: return
        if (!graph.signIns.use(site)) {
            graph.say("Not signed in to ${site.label} yet")
            return
        }
        if (tab.signIn == null) return
        graph.say("Signed in to ${site.label}")
        val wasFront = isFront(tab)
        tab.close()
        normal.remove(tab, tab.opener)
        settle(wasFront)
        if (wasFront) finished.trySend(Unit)
    }

    /** The site of a tab's page, when it is one to sign in to; none while the page of a sign-in is another's. */
    private fun signInSite(tab: BrowserTab): Site? = siteForHost(urlSplit(tab.state.address).hostname)
        ?.takeIf { it.signsIn && !it.galleryOnly && (tab.signIn == null || tab.signIn == it) }

    /** Tell the screen what changed, and keep Normal's tabs for the next start. */
    private fun publish() {
        shown.value = front.state
        sets.keys.retainAll((normal.tabs + incognito.tabs).map { it.state.set }.toSet() + shelf.keys)
        listed.update { it.copy(private = private, normal = normal.tabs.map(BrowserTab::state), incognito = incognito.tabs.map(BrowserTab::state),
            front = front.state.id, sets = sets.toMap(),
            shelf = shelf.mapValues { (_, kept) -> kept.map { TabState(address = it.tab.address, title = it.tab.title) } }, reopens = closed.lastOrNull()?.size ?: 0) }
        if (!restored || saving?.isActive == true) return
        saving = viewModelScope.launch {
            delay(SAVE_MS)
            val now = openTabs()
            if (now != stored) store.replace(now)
            stored = now
        }
    }

    private fun openTabs(): List<OpenTab> = (normal.tabs.filter { it.state.address.isNotEmpty() }.map(::rowOf) + shelf.flatMap { (id, kept) ->
        val set = checkNotNull(sets[id]) // its name may have changed since
        kept.map { it.tab.copy(front = false, setName = set.name, setColor = set.color, shelved = true) }
    }).mapIndexed { place, row -> row.copy(position = place) }

    /** One of Normal's tabs, as it is kept. */
    private fun rowOf(tab: BrowserTab): OpenTab {
        val set = sets[tab.state.set] ?: TabSet(0)
        return OpenTab(normal.tabs.indexOf(tab), tab.state.address, tab.state.title, tab === normal.front, set.id, set.name, set.color)
    }

    /** Bring back the tabs of the last run; their pages open when they are shown. */
    private suspend fun restore() {
        val (away, rows) = store.all().partition { it.shelved }
        // The last run's groups get numbers of this one's.
        val groups = (rows + away).filter { it.setId > 0 }.distinctBy { it.setId }.associate { it.setId to TabSet(++lastSet, it.setName, it.setColor) }
        groups.values.forEach { sets[it.id] = it }
        shelf += away.map { it.copy(setId = groups[it.setId]?.id ?: 0) }.groupBy { it.setId }.mapValues { (_, tabs) -> tabs.map { Closed(it, null) } }
        val tabs = rows.map { newTab(false, it.address, it.title, groups[it.setId]?.id ?: 0) }
        val untouched = normal.tabs.singleOrNull()?.takeIf { it.state.blank }
        normal.addFirst(tabs)
        val last = tabs.getOrNull(rows.indexOfFirst { it.front })
        if (untouched != null && last != null) {
            normal.show(last)
            normal.remove(untouched)
        }
        restored = true
        publish()
    }

    override fun onCleared() {
        val left = openTabs()
        if (restored) graph.scope.launch { store.replace(left) }
        (normal.tabs + incognito.tabs).forEach(BrowserTab::close)
        ordinary?.workers?.setServiceWorkerClient(null)
        endSession()
    }

    // ── The page in front ────────────────────────────────────────────────────

    fun leaveFullScreen() = front.leaveFullScreen()

    /** The message's close button. */
    fun dismiss() = front.dismiss()

    fun act() = front.act()

    fun download() = front.download()

    fun listVideos() = front.listVideos()

    fun closeChoices() = front.closeChoices()

    fun show(video: PageVideo) = front.show(video)

    fun readLink() = front.readLink()

    /** Forget Normal's history, sign-ins, and site data. Its tabs stay, and load anew. */
    fun clearData() {
        viewModelScope.launch { visits.clear() }
        closed.clear()
        shelf.replaceAll { _, kept -> kept.map { Closed(it.tab, null) } }
        val open = normal.front?.takeIf { it.awake }
        normal.tabs.forEach { tab ->
            if (tab !== open) tab.sleep()
            tab.forget()
        }
        publish()
        val done = {
            open?.takeIf { it.awake }?.reload()
            graph.say("Browsing data cleared")
        }
        try {
            if (open?.clearData(done) != true) profiles.clearNormal(done)
        } catch (error: RuntimeException) {
            Log.e(TAG, "the browsing data couldn't be cleared", error)
            graph.say("The browsing data couldn't be cleared")
        }
    }

    // ── The speed dial ───────────────────────────────────────────────────────

    /** The speed dial is on the screen: its first sites and its icons, if they are missing. */
    fun readyDials() {
        viewModelScope.launch { speedDials.prepare() }
    }

    fun openDial(dial: SpeedDial) = open(dial.address)

    /** Add a site; false when [typed] isn't an address. */
    fun addDial(typed: String, title: String): Boolean {
        val address = webAddress(typed)
        if (address.isEmpty()) return false
        viewModelScope.launch {
            graph.say(if (speedDials.add(address, title.ifEmpty { nameOf(address) })) "Added to the speed dial" else "Already on the speed dial")
            speedDials.prepare()
        }
        return true
    }

    /** Add the page in front, by its site's name when it is the site's first page. */
    fun addPage() {
        val page = front.state
        addDial(page.address, if (urlSplit(page.address).path.length <= 1) "" else page.title)
    }

    fun changeDial(dial: SpeedDial, typed: String, title: String): Boolean {
        val address = webAddress(typed)
        if (address.isEmpty()) return false
        viewModelScope.launch {
            speedDials.change(dial, address, title.ifEmpty { nameOf(address) })
            speedDials.prepare()
        }
        return true
    }

    fun removeDial(dial: SpeedDial) {
        viewModelScope.launch { speedDials.remove(dial) }
    }

    /** Keep the tiles in this order. */
    fun arrangeDials(ids: List<Long>) {
        viewModelScope.launch { speedDials.arrange(ids) }
    }

    private fun nameOf(address: String): String = siteForHost(urlSplit(address).hostname)?.label ?: hostOf(address)

    private companion object {
        const val TAG = "Browser"
        const val SUGGESTIONS = 6
        // The pages kept open at once, and the closed tabs that can be opened again.
        const val MAX_AWAKE = 4
        const val MAX_CLOSED = 10
        const val SAVE_MS = 500L
        const val UNDO_MS = 7000L
        const val DIALS_KEPT_MS = 5000L
        const val SETTLE_MS = 700L
    }
}
