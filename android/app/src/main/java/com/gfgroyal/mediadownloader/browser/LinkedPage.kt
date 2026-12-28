package com.gfgroyal.mediadownloader.browser

import android.view.View
import android.view.View.MeasureSpec
import com.gfgroyal.mediadownloader.core.PagePlayer
import com.gfgroyal.mediadownloader.core.PageVideo
import com.gfgroyal.mediadownloader.core.StreamKind
import com.gfgroyal.mediadownloader.core.linkedVideo
import com.gfgroyal.mediadownloader.core.readNamed
import com.gfgroyal.mediadownloader.core.readPage
import com.gfgroyal.mediadownloader.core.readPlayers
import com.gfgroyal.mediadownloader.engine.PageReader
import kotlinx.coroutines.delay

/**
 * The page a thumbnail leads to, for the best quality of its video.
 *
 * yt-dlp reads a page of a site it doesn't know from its HTML alone, which often names only a small file for
 * search engines. The page's own player asks for more, so the page is opened out of sight in the tab's profile
 * until it has asked for its video or has had time to. Nothing on it is pressed or started.
 */
class LinkedPage(private val host: TabHost, private val tab: BrowserTab, private val link: String) {
    private var address = link
    private var title = ""
    private var loaded = false
    private var over = false

    /** The page's own video and the page's address; null when it shows none, which leaves the link to yt-dlp. */
    suspend fun read(): Pair<PageVideo, String>? {
        val page = try {
            host.newPage(tab, Events())
        } catch (error: RuntimeException) {
            return null // the phone's WebView is switched off or being updated
        }
        try {
            val (across, down) = SIZE.map { MeasureSpec.makeMeasureSpec(it, MeasureSpec.EXACTLY) }
            page.view.measure(across, down)
            page.view.layout(0, 0, SIZE[0], SIZE[1])
            page.open(link)
            if (!settle(page)) return null
            val seen = page.requests
            val answers = page.players(unplayed = true)
            if (over) return null
            val (players, image) = readPlayers(answers)
            val (named, seconds) = readNamed(answers, address)
            val now = pageOf(page, address, title, tab.private, image, players)
            val media = readPage(now, named + seen, PageReader(now, page::cookies))
            return linkedVideo(media, players, seconds, seen.mapTo(mutableSetOf()) { it.address })?.let { it to address }
        } finally {
            page.close()
        }
    }

    /** Wait until the page's player has asked for a list, or has had its time; false when the page ended. */
    private suspend fun settle(page: WebPage): Boolean {
        var waited = 0L
        var sinceLoading = 0L
        var sinceList = 0L
        while (waited < MOST_MS) {
            delay(LOOK_MS)
            waited += LOOK_MS
            if (over) return false
            sinceLoading = if (loaded) sinceLoading + LOOK_MS else 0
            sinceList = if (loaded && page.requests.any { it.kind != StreamKind.FILE }) sinceList + LOOK_MS else 0
            if (sinceList > AFTER_LIST_MS || sinceLoading > AFTER_LOADING_MS) break
        }
        return true
    }

    private inner class Events : PageEvents {
        override fun opened(address: String) {
            this@LinkedPage.address = address
            title = ""
            loaded = false
        }

        override fun moved(address: String) {
            this@LinkedPage.address = address
        }

        override fun titled(title: String) {
            this@LinkedPage.title = title
        }

        override fun loaded(percent: Int) {
            loaded = percent >= 100
        }

        override fun failed(reason: String) {
            over = true
        }

        override fun stopped() {
            over = true
        }

        // Nobody sees the page, so nothing else it does counts.
        override fun asked(address: String) = Unit
        override fun drawn() = Unit
        override fun playing(some: Boolean) = Unit
        override fun pressed(player: PagePlayer) = Unit
        override fun windowAsked(address: String) = Unit
        override fun linkHeld(link: HeldLink) = Unit
        override fun fileOffered(address: String, type: String) = Unit
        override fun fullScreen(content: View?) = Unit
    }

    private companion object {
        const val LOOK_MS = 250L
        // How long the page may take, how long after it has loaded its player may, and how long other lists may follow the first.
        const val MOST_MS = 15_000L
        const val AFTER_LOADING_MS = 3_000L
        const val AFTER_LIST_MS = 800L
        /** The size it is laid out in, or its player may not be set up. */
        val SIZE = listOf(1080, 1920)
    }
}
