package com.gfgroyal.mediadownloader.browser

import android.content.Context
import android.graphics.Bitmap
import android.os.Bundle
import android.util.Log
import android.view.View
import android.webkit.WebResourceRequest
import android.webkit.WebView
import com.gfgroyal.mediadownloader.core.Page
import com.gfgroyal.mediadownloader.core.PageMedia
import com.gfgroyal.mediadownloader.core.PagePlayer
import com.gfgroyal.mediadownloader.core.PageVideo
import com.gfgroyal.mediadownloader.core.READ_WHOLE
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.core.cookiesFromHeader
import com.gfgroyal.mediadownloader.core.currentPlayer
import com.gfgroyal.mediadownloader.core.readPage
import com.gfgroyal.mediadownloader.core.readPlayers
import com.gfgroyal.mediadownloader.core.resolveSite
import com.gfgroyal.mediadownloader.core.siteByKey
import com.gfgroyal.mediadownloader.core.sourceFromUrl
import com.gfgroyal.mediadownloader.core.streamKind
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.core.withPlayers
import com.gfgroyal.mediadownloader.engine.PageReader
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

/** What a tab shows: its page, and what is around it. */
data class TabState(
    val id: Int = 0,
    /** True for an Incognito tab. */
    val private: Boolean = false,
    /** The [TabSet] the tab is in; 0 for none. */
    val set: Int = 0,
    /** The open page; null in a new tab, and in one that sleeps. */
    val view: WebView? = null,
    /** The page's address; empty in a new tab. */
    val address: String = "",
    val title: String = "",
    /** How many pages have opened, which tells one from the next at the same address. */
    val opened: Int = 0,
    /** How much of the page has loaded, of 100. */
    val progress: Int = 100,
    /** The page has something to show. */
    val drawn: Boolean = false,
    val canGoForward: Boolean = false,
    /** Home was pressed on a page, which Back returns to. */
    val canReturn: Boolean = false,
    /** Why the address couldn't be opened, or the browser itself. */
    val failure: String = "",
    /** A video of the page was started, which Download takes; always true when the page can't tell. */
    val playing: Boolean = false,
    /** Download is looking for the video. */
    val finding: Boolean = false,
    val notice: PageNotice? = null,
    /** The videos to choose from, when the page has several. */
    val choices: List<PageVideo> = emptyList(),
    /** The link held down, whose menu is open. */
    val held: HeldLink? = null,
    /** What fills the screen, and whether it is taller than wide (null until the page has said). */
    val fullScreen: View? = null,
    val portrait: Boolean? = null,
    /** The page as it last looked, for the list of tabs. */
    val picture: Bitmap? = null,
) {
    val loading: Boolean get() = progress < 100
    /** A new tab, which shows the speed dial. */
    val blank: Boolean get() = address.isEmpty() && view == null
    val canGoBack: Boolean get() = !blank || canReturn
    val name: String get() = title.ifEmpty { hostOf(address) }.ifEmpty { "New tab" }
}

/** A message over the page, and the button that helps. */
data class PageNotice(val text: String, val action: PageAction? = null, val address: String = "")

enum class PageAction(val label: String) {
    OPEN("Open"),
    RELOAD("Reload"),
    UPDATE("Update"),
    /** Use the site's session for downloads, once the user says they have signed in, where its cookies don't tell. */
    SIGNED_IN("Done"),
}

data class HeldLink(val address: String, val text: String)

/** What the Browser hands to the link sheet. */
sealed interface Offer {
    /** A page's video, with its details; [page] is the page's link, and [others] how many more videos it has. */
    data class Video(val info: JsonObject, val page: String, val private: Boolean, val others: Int) : Offer
    /** A link, to read as any other. */
    data class Link(val url: String, val private: Boolean) : Offer
    /** Incognito ended, so what the sheet shows of it closes too. */
    data object Forget : Offer
}

/** What a tab needs of the browser around it. */
interface TabHost {
    val scope: CoroutineScope
    /** A new page for [tab]; it throws a RuntimeException when the phone has no working WebView. */
    fun newPage(tab: BrowserTab, events: PageEvents): WebPage
    /** What [tab] shows has changed. */
    fun changed(tab: BrowserTab)
    fun isFront(tab: BrowserTab): Boolean
    /** Open [address] in a new tab beside [tab]. */
    fun openBeside(tab: BrowserTab, address: String)
    fun offer(offer: Offer)
    /** Open WebView's page in the phone's app store; false when nothing can show it. */
    fun updateWebView(): Boolean
    /** Put a page in Normal's history, or [again], only give it the title it has now. */
    suspend fun visited(address: String, title: String, again: Boolean)
    /** A page of [tab], one of Normal's, has settled: its site may have been signed in to. */
    fun settled(tab: BrowserTab)
    /** Use the session at the site of [tab] for downloads. */
    fun useSignIn(tab: BrowserTab)
}

/**
 * One tab: its page and the page's videos. The page is made when the tab is first shown, and put away while
 * the tab sleeps. While it is open, the lists and media files it asks for are noted; Download reads them and
 * offers the video, or the choice between several.
 */
class BrowserTab(private val host: TabHost, id: Int, val private: Boolean, address: String = "", title: String = "", set: Int = 0,
                 private var kept: Bundle? = null, val opener: BrowserTab? = null,
                 /** The site this tab was opened to sign in to; it closes once that is done. */
                 val signIn: Site? = null) {
    var state = TabState(id, private, set, address = address, title = title)
        private set
    /** When it was last in front, to tell which has been out of sight the longest. */
    var shownAt = 0L
        private set
    val awake: Boolean get() = page != null

    private var page: WebPage? = null
    private var visited = "" // the address last put in the history
    private var left: Left? = null // the page the speed dial was opened from

    /** A page the tab was taken from, and what was before it. */
    private class Left(val address: String, val title: String, val pages: Bundle?)

    private var media: PageMedia? = null // what was found when the page was last read
    private var wanted: PagePlayer? = null // whose button was pressed; none for Download itself
    private var reading: Job? = null
    private var noting: Job? = null

    private fun change(change: (TabState) -> TabState) {
        val next = change(state)
        if (next == state) return
        state = next
        host.changed(this)
    }

    /** Put the tab in a group, or in none (0). */
    fun join(set: Int) = change { it.copy(set = set) }

    // ── The page ─────────────────────────────────────────────────────────────

    fun open(address: String) {
        kept = null
        left = null
        change { it.copy(address = address, failure = "", notice = null, canReturn = false, canGoForward = false) }
        (page ?: start())?.open(address)
    }

    /** The tab is in front: open its page if it sleeps, where it was left. */
    fun show() {
        shownAt = System.nanoTime()
        if (page == null) wake()
    }

    private fun wake() {
        // One that stopped working waits for its button.
        if (state.address.isEmpty() || state.failure.isNotEmpty() || state.notice?.action == PageAction.RELOAD) return
        val before = kept
        kept = null
        val open = start() ?: return
        if (before == null || !open.restore(before)) open.open(state.address)
    }

    /** Put the page away to free its memory; the tab opens it again when it is shown. */
    fun sleep() {
        val open = page ?: return
        // An address that didn't open is tried again.
        val back = Bundle().takeIf { state.failure.isEmpty() && open.save(it) }
        val before = state
        end()
        kept = back
        change { TabState(it.id, private, it.set, address = before.address, title = before.title, picture = before.picture) }
    }

    /** Whether something plays in the page. */
    suspend fun isPlaying(): Boolean = page?.let { open -> readPlayers(open.players()).first.any { it.running } } ?: false

    fun back() {
        val open = page
        when {
            state.canReturn -> comeBack()
            open != null && open.view.canGoBack() -> open.view.goBack()
            !state.blank -> showDial(pageBefore = false)
        }
    }

    /** Let the open page be zoomed, also when it forbids that. */
    fun allowZoom() {
        page?.allowZoom()
    }

    val canGoBack: Boolean get() = page?.view?.canGoBack() == true

    fun forward() {
        if (state.blank) comeBack() else page?.view?.goForward()
    }

    /** Show the speed dial; Back returns to the page. */
    fun home() {
        if (!state.blank) showDial(pageBefore = true)
    }

    /** Show the speed dial in the page's place. [pageBefore]: the page is one step back from it, otherwise one forward. */
    private fun showDial(pageBefore: Boolean) {
        val from = Left(state.address, state.title, remember())
        end()
        kept = null
        left = from
        change { TabState(it.id, private, it.set, canReturn = pageBefore, canGoForward = !pageBefore) }
    }

    /** From the speed dial to the page it was opened from. */
    private fun comeBack() {
        val before = left ?: return
        left = null
        kept = before.pages
        change { it.copy(address = before.address, title = before.title, canReturn = false, canGoForward = false) }
        show()
    }

    /** Load the page again, or stop loading it; one whose process ended is opened anew. */
    fun reload() {
        page?.reload(state.loading) ?: open(state.address)
    }

    /** Forget the pages before this one, whose site data was cleared. */
    fun forget() {
        kept = null
        if (left == null) return
        left = null
        change { it.copy(canReturn = false, canGoForward = false) }
    }

    fun clearData(done: () -> Unit): Boolean = page?.let { it.clearData(done); true } ?: false

    /** Keep a small picture of the page for the list of tabs. */
    fun takePicture() {
        val open = page ?: return
        if (!state.drawn || state.failure.isNotEmpty()) return
        open.picture()?.let { picture -> change { it.copy(picture = picture) } }
    }

    /** What the tab was, to open it again. */
    fun remember(): Bundle? = page?.let { open -> Bundle().takeIf(open::save) } ?: kept

    fun showIn(window: Context) {
        page?.showIn(window)
    }

    fun leaveFullScreen() {
        page?.leaveFullScreen()
    }

    /** A request of a worker, which belongs to a site rather than a page: noted when it may be this page's. */
    fun note(request: WebResourceRequest, site: String) {
        if (site.isEmpty() || sameSite(site, state.address)) page?.note(request)
    }

    /** End the tab. */
    fun close() = end()

    private fun start(): WebPage? = try {
        val events = Events()
        host.newPage(this, events).also { made ->
            events.mine = made
            page = made
            change { it.copy(view = made.view, drawn = false) }
        }
    } catch (error: RuntimeException) {
        // The phone has no WebView, or it is switched off or being updated.
        Log.e(TAG, "WebView can't start: ${error.javaClass.name}")
        change { it.copy(failure = "The Browser needs Android System WebView. Turn it on or update it, then try again.",
            notice = PageNotice("Android System WebView isn't working", PageAction.UPDATE)) }
        null
    }

    private fun end() {
        listOf(reading, noting).forEach { it?.cancel() }
        media = null
        val open = page ?: return
        page = null
        open.close()
    }

    /** What [mine] does; dropped once another page took its place. */
    private inner class Events : PageEvents {
        var mine: WebPage? = null
        private val open: Boolean get() = mine != null && mine === page
        private fun note(change: (TabState) -> TabState) {
            if (open) change(change)
        }

        override fun asked(address: String) = note { it.copy(address = address, failure = "", notice = null, progress = minOf(it.progress, 10)) }

        override fun opened(address: String) {
            if (!open) return
            reading?.cancel()
            media = null
            note { it.copy(title = "", opened = it.opened + 1, playing = mine?.speaks == false, finding = false, choices = emptyList(), held = null) }
            moved(address)
        }

        override fun moved(address: String) {
            note { it.copy(address = address.takeIf { url -> url != "about:blank" }.orEmpty(), canGoForward = it.view?.canGoForward() == true) }
            noteVisit()
        }

        override fun titled(title: String) {
            note { it.copy(title = title) }
            noteVisit()
        }

        override fun loaded(percent: Int) = note { it.copy(progress = percent) }

        override fun drawn() = note { it.copy(drawn = true) }

        override fun failed(reason: String) = note { it.copy(failure = reason, progress = 100) }

        override fun playing(some: Boolean) = note { it.copy(playing = some) }

        override fun pressed(player: PagePlayer) {
            if (open) download(player)
        }

        override fun windowAsked(address: String) {
            if (!open) return
            // Another site's window is mostly an advert's, so it waits for a yes.
            if (sameSite(address, state.address)) host.openBeside(this@BrowserTab, address)
            else say(PageNotice("Blocked a pop-up from ${hostOf(address)}", PageAction.OPEN, address))
        }

        override fun linkHeld(link: HeldLink) = note { it.copy(held = link) }

        override fun fileOffered(address: String, type: String) {
            val page = mine?.takeIf { open } ?: return
            note { it.copy(address = it.view?.url ?: it.address, progress = 100) } // the page is still the one before
            if (streamKind(address, type) == null) {
                say(PageNotice("Only videos and music can be downloaded here"))
                return
            }
            page.addFile(address, state.address)
            download(PagePlayer(address))
        }

        override fun fullScreen(content: View?) {
            note { it.copy(fullScreen = content, portrait = null) }
            if (content == null) return
            host.scope.launch {
                val tall = readPlayers(mine?.players().orEmpty()).first.firstOrNull { it.height > 0 }?.let { it.height > it.width } ?: false
                note { if (it.fullScreen === content) it.copy(portrait = tall) else it }
            }
        }

        override fun stopped() {
            if (!open) return
            end()
            // One out of sight only sleeps.
            val notice = if (host.isFront(this@BrowserTab)) PageNotice("This page stopped working", PageAction.RELOAD, state.address) else null
            change { TabState(it.id, private, it.set, address = it.address, title = it.title, picture = it.picture, notice = notice) }
        }
    }

    /** Put the page in Normal's history, once it has settled. */
    private fun noteVisit() {
        noting?.cancel()
        if (private) return
        noting = host.scope.launch {
            delay(VISIT_MS)
            val address = state.address
            if (state.failure.isNotEmpty() || !(address.startsWith("https://") || address.startsWith("http://"))) return@launch
            // An address noted already only changed its title, or was loaded again.
            host.visited(address, state.title, address == visited)
            visited = address
            host.settled(this@BrowserTab)
        }
    }

    // ── What is over the page ────────────────────────────────────────────────

    fun say(notice: PageNotice) = change { it.copy(notice = notice) }

    fun dismiss() = change { it.copy(notice = null) }

    fun letGo() = change { it.copy(held = null) }

    /** The message's button. */
    fun act() {
        val notice = state.notice ?: return
        dismiss()
        when (notice.action) {
            PageAction.OPEN -> host.openBeside(this, notice.address)
            PageAction.RELOAD -> open(notice.address)
            PageAction.UPDATE -> if (!host.updateWebView()) say(PageNotice("No app store or browser to open"))
            PageAction.SIGNED_IN -> host.useSignIn(this)
            null -> Unit
        }
    }

    // ── The page's videos ────────────────────────────────────────────────────

    /**
     * Download: offer the video that plays or, with [player], the one its button was pressed on. When the
     * page's requests don't tell of it, its post's link is read, or the page's.
     */
    fun download(player: PagePlayer? = null) {
        if (page == null || state.address.isEmpty() || state.finding) return
        closeChoices()
        dismiss()
        wanted = player
        when {
            player?.preview != true -> read()
            player.link.isNotEmpty() && siteByKey(siteOf(player.link)) == null -> readLinked(player.link)
            else -> offerLink(player)
        }
    }

    /** Offer the video of [link]'s page as its own player shows it, or else what yt-dlp reads there. */
    private fun readLinked(link: String) {
        change { it.copy(finding = true) }
        reading = host.scope.launch {
            val found = try {
                LinkedPage(host, this@BrowserTab, link).read()
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                Log.w(TAG, "a thumbnail's page couldn't be read: ${error.javaClass.name}")
                null
            }
            change { it.copy(finding = false) }
            if (!host.isFront(this@BrowserTab)) return@launch // Download is pressed again once it is
            host.offer(if (found != null) Offer.Video(found.first.info, found.second, private, 0) else Offer.Link(link, private))
        }
    }

    /** Ask the page for its players, read what it asked for with its session, and offer the video meant. */
    private fun read() {
        val open = page ?: return
        change { it.copy(finding = true) }
        reading = host.scope.launch {
            var player = wanted
            var around = emptyList<PagePlayer>()
            media = try {
                val (players, image) = readPlayers(open.players())
                player = player ?: currentPlayer(players)
                around = players
                if (siteOf(state.address) in READ_WHOLE) PageMedia() else look(open, players, image)
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                Log.w(TAG, "a page's videos couldn't be read: ${error.javaClass.name}") // its words can name the page
                PageMedia()
            }
            change { it.copy(finding = false) }
            if (host.isFront(this@BrowserTab)) offer(player, around)
        }
    }

    private suspend fun look(open: WebPage, players: List<PagePlayer>, image: String): PageMedia {
        val seen = pageOf(open, state.address, state.title, private, image, players)
        return readPage(seen, withPlayers(open.requests, seen), PageReader(seen, open::cookies))
    }

    /**
     * Show the video of [player], one of the page's [players], in the link sheet, or say what stands in the way;
     * without one, what the page holds.
     */
    private fun offer(player: PagePlayer?, players: List<PagePlayer>) {
        val found = media ?: PageMedia()
        val video = if (player != null) found.meantBy(player, players, siteByKey(siteOf(state.address)) != null) else found.clear
        when {
            video != null -> show(video)
            player == null && found.videos.isNotEmpty() -> listVideos()
            found.protected -> say(PageNotice("This video is copy-protected, so it can't be downloaded"))
            else -> offerLink(player)
        }
    }

    /**
     * Read the link that [player] is a preview of, or that of its post in a feed of a site the app knows; else
     * the page's own, never one of the videos beside it.
     */
    private fun offerLink(player: PagePlayer?) {
        val link = player?.link.orEmpty()
        val inFeed = siteByKey(siteOf(state.address)) != null &&
            runCatching { sourceFromUrl(state.address).kind !in ONE_VIDEO }.getOrDefault(true)
        if (link.isNotEmpty() && (player?.preview == true || inFeed)) host.offer(Offer.Link(link, private)) else readLink()
    }

    /** List every video found on the page, to choose from; one that has changed since is read again. */
    fun listVideos() {
        val videos = media?.videos.orEmpty()
        if (videos.isEmpty()) download() else change { it.copy(choices = videos) }
    }

    fun closeChoices() = change { it.copy(choices = emptyList()) }

    /** Offer this one of the page's videos. */
    fun show(video: PageVideo) {
        closeChoices()
        val others = media?.videos.orEmpty().size - 1
        host.offer(Offer.Video(video.info, state.address, private, maxOf(others, 0)))
    }

    /** Offer what the page's link holds. */
    fun readLink() {
        closeChoices()
        host.offer(Offer.Link(state.address, private))
    }

    private companion object {
        const val TAG = "Browser"
        const val VISIT_MS = 1000L
        // What a link to one video, and no feed of them, is read as.
        val ONE_VIDEO = setOf("video", "short", "post")

        fun siteOf(address: String): String = resolveSite(urlSplit(address).hostname).key
    }
}

/** The page [open] shows, as its videos are read: with its User-Agent and its cookies. */
internal fun pageOf(open: WebPage, address: String, title: String, private: Boolean, image: String, players: List<PagePlayer>): Page =
    Page(address, title, open.userAgent, private, image, players) { asked ->
        val parts = urlSplit(asked)
        cookiesFromHeader(open.cookies(asked), parts.hostname, 0).map { it.copy(secure = parts.scheme == "https") }
    }

/** An address's server, as people name it. */
fun hostOf(address: String): String = urlSplit(address).hostname.lowercase().removePrefix("www.")

/** Whether two addresses are one site's: the same server, or one a part of the other's name. */
fun sameSite(address: String, other: String): Boolean {
    val (first, second) = hostOf(address) to hostOf(other)
    return first == second || first.endsWith(".$second") || second.endsWith(".$first")
}
