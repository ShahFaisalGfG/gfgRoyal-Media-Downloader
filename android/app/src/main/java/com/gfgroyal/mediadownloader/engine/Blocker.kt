package com.gfgroyal.mediadownloader.engine

import android.content.Context
import android.net.ConnectivityManager
import android.util.Base64
import android.util.Log
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import com.gfgroyal.mediadownloader.core.allowing
import com.gfgroyal.mediadownloader.core.allowsSite
import com.gfgroyal.mediadownloader.core.requestKinds
import com.gfgroyal.mediadownloader.data.Settings
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException

/** How the ad blocker is doing. */
data class BlockerState(
    /** Its lists are open: pages are checked. */
    val ready: Boolean = false,
    /** It is being opened, fetched, or updated. */
    val busy: Boolean = false,
    /** The last try to fetch it failed. */
    val failed: Boolean = false,
    /** What is on the phone, and how much room it takes; null when it isn't there. */
    val record: BlockerRecord? = null,
    val size: Long = 0,
    /** The sites Incognito lets through, once they differ from Normal's. */
    val privateAllowed: List<String>? = null,
)

/**
 * The Browser's ad and tracker blocking: an add-on that fetches its lists the first time a page is opened, and
 * looks after them from then on, at each start of the Browser and every three hours, whether or not Settings
 * updates yt-dlp by itself: sites change to get around the lists.
 */
class Blocker(private val context: Context, private val settings: Settings, private val scope: CoroutineScope, userAgent: String) {
    private val files = BlockerFiles(File(context.filesDir, "blocker"), File(context.cacheDir, "blocker"), userAgent, ScriptConverter(context)::convert)
    private val busy = Mutex()
    private val state = MutableStateFlow(BlockerState())
    val flow: StateFlow<BlockerState> = state.asStateFlow()
    @Volatile private var engine: BlockEngine? = null
    private var looking: Job? = null

    init {
        // Settings shows what is on the phone before the Browser opens it.
        scope.launch(Dispatchers.IO) { if (files.present) state.update { if (it.record != null) it else it.copy(record = files.record, size = files.size) } }
    }

    /** Whether a page has nothing to wait for: the lists are open, not wanted, or couldn't be fetched. */
    val settled: Boolean get() = engine != null || !settings.current.blockAds || state.value.failed

    /** Run [done] on the main thread once the lists are open, at once when they are. A page waits a few seconds for them at most. */
    fun whenSettled(done: () -> Unit) {
        if (settings.current.blockAds) look()
        if (settled) return done()
        scope.launch(Dispatchers.Main) {
            withTimeoutOrNull(PATIENCE_MS) { state.first { it.ready || it.failed } }
            done()
        }
    }

    /** Open what is on the phone, then keep it up to date for as long as the app runs. */
    @Synchronized
    private fun look() {
        if (looking?.isActive == true) return
        looking = scope.launch(Dispatchers.IO) {
            if (files.present) {
                open()
                if (engine != null) delay(FIRST_CHECK_MS)
            }
            while (settings.current.blockAds) {
                val done = !due() || update()?.failures?.isEmpty() == true
                delay(if (done) CHECK_MS else RETRY_MS)
            }
        }
    }

    /** On a connection that costs by the megabyte once a day has to do. */
    private fun due(): Boolean {
        if (engine == null) return true
        val metered = context.getSystemService(ConnectivityManager::class.java)?.isActiveNetworkMetered ?: false
        return !metered || System.currentTimeMillis() - settings.current.blockerCheckedAt > DAY_MS
    }

    private suspend fun open() = busy.withLock {
        state.update { it.copy(busy = true) }
        val opened = files.open()
        put(opened)
        state.update { it.copy(busy = false, ready = opened != null) }
    }

    /** Fetch what is new, if anything; null when that failed. */
    suspend fun update(): BlockerUpdate? = busy.withLock {
        withContext(Dispatchers.IO) {
            state.update { it.copy(busy = true) }
            try {
                val done = files.update()
                if (done.changed || engine == null) put(files.open())
                done.failures.forEach { Log.w(TAG, "not updated: $it") }
                if (done.failures.isEmpty()) settings.update { it.copy(blockerCheckedAt = System.currentTimeMillis()) }
                done
            } catch (error: IOException) {
                Log.w(TAG, "the ad blocker couldn't be updated", error)
                null
            } finally {
                state.update { it.copy(busy = false, ready = engine != null, failed = engine == null) }
            }
        }
    }

    private fun put(opened: BlockEngine?) {
        val before = engine
        engine = opened
        before?.close()
        state.update { if (opened == null) it.copy(record = null, size = 0) else it.copy(record = files.record, size = files.size) }
    }

    /** Try again to fetch it, at the shield's or Settings' word. */
    @Synchronized
    fun retry() {
        state.update { it.copy(failed = false, busy = true) }
        looking?.cancel()
        looking = null
        look()
    }

    fun turn(on: Boolean) {
        settings.update { it.copy(blockAds = on) }
        if (on) retry() else looking?.cancel()
    }

    /** Turn blocking off and delete the lists, which come back when it is turned on again. */
    fun remove() {
        turn(false)
        scope.launch(Dispatchers.IO) {
            busy.withLock {
                put(null)
                files.remove()
                state.update { BlockerState(privateAllowed = it.privateAllowed) }
            }
        }
    }

    // ── Sites ────────────────────────────────────────────────────────────────

    fun allowed(private: Boolean): List<String> = state.value.privateAllowed?.takeIf { private } ?: settings.current.allowedSites

    /** Let a [site]'s ads through, or block them again. What is chosen in Incognito is forgotten with it. */
    fun allow(site: String, on: Boolean, private: Boolean) {
        val sites = allowing(allowed(private), site, on)
        if (private) state.update { it.copy(privateAllowed = sites) } else settings.update { it.copy(allowedSites = sites) }
    }

    /** Incognito is over. */
    fun forgetPrivate() = state.update { it.copy(privateAllowed = null) }

    // ── Pages ────────────────────────────────────────────────────────────────

    /** Whether the pages of [site] are checked. */
    fun blocks(site: String, private: Boolean): Boolean = engine != null && settings.current.blockAds && !allowsSite(allowed(private), site)

    fun rules(page: String): PageRules? = engine?.page(page)

    fun hide(classes: List<String>, ids: List<String>, except: List<String>): List<String> = engine?.hide(classes, ids, except).orEmpty()

    /** What to answer a request of [page] with instead of asking for it; null to let it pass. */
    fun stop(request: WebResourceRequest, page: String): WebResourceResponse? {
        val lists = engine ?: return null
        val address = request.url.toString()
        if (!address.startsWith("http")) return null
        val accept = request.requestHeaders.orEmpty().entries.firstOrNull { it.key.equals("accept", ignoreCase = true) }?.value.orEmpty()
        for (kind in requestKinds(accept, request.url.path.orEmpty(), request.method)) {
            val answer = lists.check(address, page, kind, request.method)
            if (answer.isNotEmpty()) return standIn(answer, kind)
        }
        return null
    }

    private fun standIn(answer: String, kind: String): WebResourceResponse {
        val open = mapOf("Access-Control-Allow-Origin" to "*")
        if (answer.startsWith("data:")) {
            val type = answer.substring(5, answer.indexOf(',')).substringBefore(';')
            return WebResourceResponse(type, "utf-8", 200, "OK", open, ByteArrayInputStream(Base64.decode(answer.substringAfter(','), Base64.DEFAULT)))
        }
        // An empty picture leaves no mark on the page where a missing one would.
        if (kind == "image") return WebResourceResponse("image/gif", null, 200, "OK", open, ByteArrayInputStream(EMPTY_PICTURE))
        return WebResourceResponse("text/plain", "utf-8", 403, "Blocked", open, ByteArrayInputStream(ByteArray(0)))
    }

    private companion object {
        const val TAG = "Blocker"
        const val PATIENCE_MS = 4000L
        const val FIRST_CHECK_MS = 20_000L
        const val CHECK_MS = 3 * 3600 * 1000L
        const val RETRY_MS = 10 * 60 * 1000L
        const val DAY_MS = 24 * 3600 * 1000L
        val EMPTY_PICTURE: ByteArray = Base64.decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7", Base64.DEFAULT)
    }
}
