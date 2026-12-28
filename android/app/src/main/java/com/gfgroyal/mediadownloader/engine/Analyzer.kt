package com.gfgroyal.mediadownloader.engine

import android.util.Log
import com.gfgroyal.mediadownloader.BuildConfig
import com.gfgroyal.mediadownloader.core.Analysis
import com.gfgroyal.mediadownloader.core.Auth
import com.gfgroyal.mediadownloader.core.CATEGORIES
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.FIRST_RESULTS
import com.gfgroyal.mediadownloader.core.Failure
import com.gfgroyal.mediadownloader.core.LIST_CLIENT_ID
import com.gfgroyal.mediadownloader.core.LIST_CLIENT_VERSION
import com.gfgroyal.mediadownloader.core.LIST_MAX_PAGES
import com.gfgroyal.mediadownloader.core.LIST_URL
import com.gfgroyal.mediadownloader.core.MIX_LIMIT
import com.gfgroyal.mediadownloader.core.MIX_MAX_PAGES
import com.gfgroyal.mediadownloader.core.MIX_URL
import com.gfgroyal.mediadownloader.core.MixPlace
import com.gfgroyal.mediadownloader.core.infoFromMix
import com.gfgroyal.mediadownloader.core.mixPage
import com.gfgroyal.mediadownloader.core.mixRequest
import com.gfgroyal.mediadownloader.core.mixStart
import com.gfgroyal.mediadownloader.core.nameless
import com.gfgroyal.mediadownloader.core.text
import com.gfgroyal.mediadownloader.core.OEMBED_MAX_BYTES
import com.gfgroyal.mediadownloader.core.PLAYER_AGENT
import com.gfgroyal.mediadownloader.core.PLAYER_CLIENT_ID
import com.gfgroyal.mediadownloader.core.PLAYER_CLIENT_VERSION
import com.gfgroyal.mediadownloader.core.PLAYER_MAX_BYTES
import com.gfgroyal.mediadownloader.core.PLAYER_URL
import com.gfgroyal.mediadownloader.core.QuickInfo
import com.gfgroyal.mediadownloader.core.STRICT_JSON
import com.gfgroyal.mediadownloader.core.SearchResult
import com.gfgroyal.mediadownloader.core.Source
import com.gfgroyal.mediadownloader.core.analyzeCommand
import com.gfgroyal.mediadownloader.core.asksToSignIn
import com.gfgroyal.mediadownloader.core.channelTitle
import com.gfgroyal.mediadownloader.core.classify
import com.gfgroyal.mediadownloader.core.firstListPage
import com.gfgroyal.mediadownloader.core.hasAddresses
import com.gfgroyal.mediadownloader.core.infoFromList
import com.gfgroyal.mediadownloader.core.isMix
import com.gfgroyal.mediadownloader.core.listRequest
import com.gfgroyal.mediadownloader.core.nextListPage
import com.gfgroyal.mediadownloader.core.nextListRequest
import com.gfgroyal.mediadownloader.core.oembedUrl
import com.gfgroyal.mediadownloader.core.openListId
import com.gfgroyal.mediadownloader.core.parseInfo
import com.gfgroyal.mediadownloader.core.infoFromPlayer
import com.gfgroyal.mediadownloader.core.parseLine
import com.gfgroyal.mediadownloader.core.playerRequest
import com.gfgroyal.mediadownloader.core.playerVideoId
import com.gfgroyal.mediadownloader.core.quickInfoFrom
import com.gfgroyal.mediadownloader.core.resultFrom
import com.gfgroyal.mediadownloader.core.runMarker
import com.gfgroyal.mediadownloader.core.searchCommand
import com.gfgroyal.mediadownloader.core.sourceFromUrl
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.core.visitorFrom
import com.gfgroyal.mediadownloader.data.SignIns
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.cancelChildren
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.selects.select
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import java.io.File
import java.io.IOException

/** The link couldn't be read; [failure] says why and what the user can do. */
class AnalyzeError(val failure: Failure) : Exception(failure.category.message)

/** Reads a link's details before it downloads, and runs searches (`gfgmd/core/analyze.py`, `search.py`). */
class Analyzer(private val ytdlp: YtDlp, private val signIns: SignIns, private val scratch: File) {
    /** The visitor ID YouTube gave this run of the app; never stored. */
    @Volatile private var visitor = ""
    private val sites = SiteReader()

    /** A link's details as read, and when: a download starts from them instead of reading the link again. */
    private class Details(val info: JsonObject, val at: Long)
    private val details = object : LinkedHashMap<String, Details>() {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Details>): Boolean = size > KEPT_DETAILS
    }

    private fun keep(url: String, info: JsonObject) {
        if ("entries" !in info) synchronized(details) { details[url] = Details(info, System.nanoTime()) }
    }

    /** [url]'s details as last read; null once the addresses in them may have stopped working. */
    private fun freshDetails(url: String): JsonObject? =
        synchronized(details) { details[url] }?.takeIf { System.nanoTime() - it.at < DETAILS_LAST_NANOS }?.info

    /** Drop [url]'s details, once a download found they no longer work. */
    fun forget(url: String) {
        synchronized(details) { details.remove(url) }
    }

    /** True for a link only this app can read signed out: yt-dlp would be refused. */
    fun readsItself(source: Source): Boolean = sites.covers(source) && !signIns.isSignedIn(source.site)

    /**
     * What a download of [url] can start from without reading the link again: the details the link sheet
     * read a moment ago, or a fresh read for the sites yt-dlp can't read itself. Null when yt-dlp should
     * read the link as usual.
     */
    suspend fun detailsFor(url: String): JsonObject? {
        freshDetails(url)?.let { return it }
        val source = runCatching { sourceFromUrl(url) }.getOrNull() ?: return null
        if (!sites.covers(source)) return null
        analyze(url, DownloadOptions())
        return synchronized(details) { details[url]?.info }
    }

    /**
     * Read [url]: a YouTube video or playlist straight from YouTube, a Reddit post or Vimeo video from the
     * pages those sites show everyone, anything else with yt-dlp, signed in when the site has a sign-in;
     * throws AnalyzeError with the reason when it can't. Cancelling stops yt-dlp. A link opened again within
     * minutes isn't asked for again: that is instant, and spares the site's patience.
     */
    suspend fun analyze(url: String, options: DownloadOptions, single: Boolean = false): Analysis {
        freshDetails(url)?.let { return parseInfo(it, options) }
        val source = runCatching { sourceFromUrl(url) }.getOrNull()
        if (source != null && !single && isMix(source)) {
            synchronized(mixes) { mixes.remove(url) }
            readMix(source, url, options)?.let { return it }
        }
        if (source?.site == "youtube") return readYouTube(url, options, single)
        if (source != null && sites.covers(source)) readFromSite(source, url, options)?.let { return it }
        return readWithYtDlp(url, options, single)
    }

    /**
     * A YouTube link, straight from YouTube. Once YouTube turns the first request away, yt-dlp starts on it
     * too while the next quick step runs, and the first to have an answer wins: neither waits for the other.
     */
    private suspend fun readYouTube(url: String, options: DownloadOptions, single: Boolean): Analysis = coroutineScope {
        val turnedAway = CompletableDeferred<Unit>()
        val quick = async {
            try {
                readFromYouTube(url, options, single) { turnedAway.complete(Unit) }
            } finally {
                turnedAway.complete(Unit)
            }
        }
        turnedAway.await()
        if (quick.isCompleted) quick.await()?.let { return@coroutineScope it }
        val usual = async { runCatching { readWithYtDlp(url, options, single) } }
        val first = select {
            quick.onAwait { it }
            usual.onAwait { it.getOrNull() }
        }
        (first ?: quick.await() ?: usual.await().getOrThrow()).also { coroutineContext.cancelChildren() }
    }

    /** A mix as far as it has been read: its videos, how many of them are [shown], and where the next ones follow. */
    private class Mix(var next: MixPlace?) {
        var title = ""
        var shown = 0
        val entries = LinkedHashMap<String, JsonObject>()
    }
    private val mixes = object : LinkedHashMap<String, Mix>() {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Mix>): Boolean = size > KEPT_DETAILS
    }

    /** The next videos of the mix at [url], after those read before; throws AnalyzeError when YouTube gives none. */
    suspend fun moreOfMix(url: String, options: DownloadOptions): Analysis {
        val had = synchronized(mixes) { mixes[url]?.shown } ?: 0
        // A mix yt-dlp read can't be gone on with: reading it again would give another one.
        val read = if (had > 0) readMix(sourceFromUrl(url), url, options) else null
        if (read != null && read.entries.size > had) return read
        throw AnalyzeError(Failure(CATEGORIES.getValue("network"), "no more videos in $url"))
    }

    /** The mix at [url] with one more batch of its videos; null when it can't be read this way. */
    private suspend fun readMix(source: Source, url: String, options: DownloadOptions): Analysis? = withContext(Dispatchers.IO) {
        val mix = synchronized(mixes) { mixes.getOrPut(url) { Mix(mixStart(source)) } }
        val wanted = mix.shown + MIX_LIMIT
        val started = System.nanoTime()
        val headers = mapOf("X-YouTube-Client-Name" to LIST_CLIENT_ID, "X-YouTube-Client-Version" to LIST_CLIENT_VERSION)
        try {
            for (request in 1..MIX_MAX_PAGES) {
                if (mix.entries.size >= wanted) break
                ensureActive()
                val page = ask(MIX_URL, mixRequest(source.sourceId, mix.next ?: break), headers)?.let(::mixPage) ?: break
                if (mix.title.isEmpty()) mix.title = page.title
                // It repeats videos it gave before; each is listed once.
                page.entries.forEach { mix.entries.putIfAbsent(it["id"].text(), it) }
                if (page.next == mix.next) break
                mix.next = page.next
            }
        } catch (error: IOException) {
            Log.w(TAG, "the mix $url stopped after ${mix.entries.size} videos: $error")
        } catch (error: IllegalArgumentException) {
            Log.w(TAG, "the mix $url gave an answer that isn't JSON: $error")
        }
        if (BuildConfig.DEBUG) Log.d(TAG, "YouTube read $url in ${(System.nanoTime() - started) / 1_000_000} ms: ${mix.entries.size} videos")
        // Pages come in uneven sizes; what is over waits for the next batch.
        mix.shown = minOf(wanted, mix.entries.size)
        if (mix.entries.isEmpty()) null else parseInfo(infoFromMix(source.sourceId, mix.title, mix.entries.values.take(mix.shown)), options)
    }

    /**
     * The details of the one finished video at [url], the link of a page open in Incognito: read without a
     * sign-in, kept nowhere, and named in no log. Throws AnalyzeError when it can't be read, and
     * IllegalArgumentException with what to do when the link holds anything else.
     */
    suspend fun readPrivate(url: String, options: DownloadOptions): JsonObject {
        val source = sourceFromUrl(url)
        val info = try {
            withContext(Dispatchers.IO) {
                when {
                    playerVideoId(source).isNotEmpty() -> readVideo(playerVideoId(source)) {}
                    sites.covers(source) -> sites.read(source, url)?.info
                    else -> null
                }
            }
        } catch (error: IOException) {
            null
        }
        val read = info ?: infoFromYtDlp(url, options, null, single = true, quiet = true)
        val analysis = parseInfo(read, options)
        require(analysis.kind == "video" && !analysis.isLive) {
            "This can't be downloaded from Incognito. Open one finished video, or switch to Normal."
        }
        return nameless(read)
    }

    /** Read [url] with yt-dlp, once more when the site gives one of the answers that pass. */
    private suspend fun readWithYtDlp(url: String, options: DownloadOptions, single: Boolean): Analysis = try {
        readOnce(url, options, single)
    } catch (error: AnalyzeError) {
        if (!error.failure.passes) throw error
        delay(AGAIN_AFTER_MS)
        readOnce(url, options, single)
    }

    /** Read [url] with yt-dlp, signed in when the site has a sign-in. */
    private suspend fun readOnce(url: String, options: DownloadOptions, single: Boolean): Analysis {
        val checkout = signIns.checkout(url, File(scratch, "read-${System.nanoTime()}"))
        try {
            return runYtDlp(url, options, checkout?.auth, single)
        } finally {
            checkout?.let {
                signIns.checkin(it)
                it.file.parentFile?.deleteRecursively()
            }
        }
    }

    private suspend fun runYtDlp(url: String, options: DownloadOptions, auth: Auth?, single: Boolean): Analysis {
        val info = infoFromYtDlp(url, options, auth, single)
        keep(url, info)
        return parseInfo(info, options)
    }

    /** What yt-dlp says of [url]; a [quiet] read leaves nothing of it in the phone's log. */
    private suspend fun infoFromYtDlp(url: String, options: DownloadOptions, auth: Auth?, single: Boolean, quiet: Boolean = false): JsonObject = withTools {
        val payload = StringBuilder()
        val errors = mutableListOf<String>()
        val tail = ArrayDeque<String>()
        val mix = runCatching { isMix(sourceFromUrl(url)) }.getOrDefault(false)
        val command = analyzeCommand(url, ytdlp.tools, ytdlp.cacheDir.path, auth, options, single, limit = if (mix) MIX_LIMIT else 0)
        val started = System.nanoTime()
        val code = ytdlp.run(command) { stream, line ->
            val text = line.trim()
            if (BuildConfig.DEBUG && !quiet) Log.d(TAG, "${(System.nanoTime() - started) / 1_000_000} ms: ${text.take(160)}")
            if (stream == "out" && text.startsWith("{")) {
                payload.setLength(0) // the last JSON line is the link's
                payload.append(text)
            } else if (text.startsWith("ERROR:")) {
                errors.add(text.substring(6).trim())
            } else if (text.isNotEmpty()) {
                tail.addLast(text.take(300))
                if (tail.size > LOG_TAIL) tail.removeFirst()
            }
        }
        if (BuildConfig.DEBUG && !quiet) Log.d(TAG, "read $url in ${(System.nanoTime() - started) / 1_000_000} ms")
        if (payload.isNotEmpty()) {
            val info = runCatching { STRICT_JSON.parseToJsonElement(payload.toString()) }.getOrElse {
                throw AnalyzeError(classify("yt-dlp returned unreadable details: ${it.message}"))
            }
            if (info is JsonObject) return@withTools info
        }
        // yt-dlp's own words, for "adb logcat" when a link fails in a way the app can't explain.
        if (!quiet) {
            errors.forEach { Log.w(TAG, "couldn't read $url: $it") }
            if (errors.isEmpty()) Log.w(TAG, "couldn't read $url: yt-dlp exited with status $code; last lines: ${tail.joinToString(" | ")}")
        }
        throw AnalyzeError(classify(errors.lastOrNull() ?: "yt-dlp exited with status $code", signedIn = auth != null, single = single))
    }

    /** A YouTube video's qualities or playlist's videos straight from YouTube; null when yt-dlp has to read the link. */
    private suspend fun readFromYouTube(url: String, options: DownloadOptions, single: Boolean, onRefused: () -> Unit): Analysis? = withContext(Dispatchers.IO) {
        val source = runCatching { sourceFromUrl(url) }.getOrNull() ?: return@withContext null
        val video = playerVideoId(source)
        val list = if (single) "" else openListId(source)
        if (video.isEmpty() && list.isEmpty()) return@withContext null
        val started = System.nanoTime()
        val info = try {
            if (video.isNotEmpty()) readVideo(video, onRefused) else readList(list)
        } catch (error: IOException) {
            null
        } catch (error: IllegalArgumentException) {
            null // not JSON
        }
        if (BuildConfig.DEBUG) Log.d(TAG, "YouTube ${if (info == null) "left $url to yt-dlp" else "read $url"} in ${(System.nanoTime() - started) / 1_000_000} ms")
        info?.let {
            if (hasAddresses(it)) keep(url, it)
            parseInfo(it, options)
        }
    }

    /**
     * A post from its site's public pages; null when yt-dlp should try instead: the link isn't one post, or
     * the site shows it only to some people and the app is signed in there.
     */
    private suspend fun readFromSite(source: Source, url: String, options: DownloadOptions): Analysis? {
        val started = System.nanoTime()
        val signedIn = signIns.isSignedIn(source.site)
        val read = try {
            sites.read(source, url)
        } catch (error: AnalyzeError) {
            Log.w(TAG, "couldn't read $url: ${error.failure.text}")
            if (signedIn) null else throw error
        } catch (error: IOException) {
            Log.w(TAG, "couldn't read $url: $error")
            throw AnalyzeError(Failure(CATEGORIES.getValue("network"), error.toString()))
        }
        if (BuildConfig.DEBUG) Log.d(TAG, "site read $url in ${(System.nanoTime() - started) / 1_000_000} ms")
        if (read == null) return null
        if (read.elsewhere.isNotEmpty()) {
            // The post only links to another site, whose video it is.
            if (urlSplit(read.elsewhere).hostname.isEmpty() || runCatching { sites.covers(sourceFromUrl(read.elsewhere)) }.getOrDefault(true)) return null
            return analyze(read.elsewhere, options).also { synchronized(details) { details[read.elsewhere]?.let { details[url] = it } } }
        }
        val info = read.info ?: return null
        keep(url, info)
        return parseInfo(info, options)
    }

    /**
     * A video from the player service, asked again once it has named this visitor. The video's page isn't
     * tried after that: yt-dlp, started by [onRefused], reads the same page.
     */
    private fun CoroutineScope.readVideo(id: String, onRefused: () -> Unit): JsonObject? {
        val headers = mapOf("X-YouTube-Client-Name" to PLAYER_CLIENT_ID, "X-YouTube-Client-Version" to PLAYER_CLIENT_VERSION)
        for (attempt in 1..2) {
            ensureActive()
            val known = visitor
            val named = if (known.isEmpty()) headers else headers + ("X-Goog-Visitor-Id" to known)
            val answer = ask(PLAYER_URL, playerRequest(id, known), named) ?: return null
            infoFromPlayer(answer, id)?.let { return it }
            onRefused()
            if (!asksToSignIn(answer)) break
            visitor = if (known.isEmpty()) visitorFrom(answer) else ""
        }
        return null
    }

    /** A playlist's videos, page by page; null when any page can't be read, so no video is missing or misplaced. */
    private fun CoroutineScope.readList(id: String): JsonObject? {
        val headers = mapOf("X-YouTube-Client-Name" to LIST_CLIENT_ID, "X-YouTube-Client-Version" to LIST_CLIENT_VERSION)
        val first = ask(LIST_URL, listRequest(id), headers) ?: return null
        var page = firstListPage(first) ?: return null
        val entries = page.entries.toMutableList()
        var pages = 1
        while (page.next.isNotEmpty()) {
            ensureActive()
            if (pages++ == LIST_MAX_PAGES) return null
            page = ask(LIST_URL, nextListRequest(page.next), headers)?.let(::nextListPage) ?: return null
            entries += page.entries
        }
        return if (entries.isEmpty()) null else infoFromList(first, id, entries)
    }

    /** YouTube's JSON answer to [body]; null when it isn't an object or is too large. */
    private fun ask(address: String, body: String, headers: Map<String, String>): JsonObject? =
        Http.postJson(address, PLAYER_AGENT, body, headers, QUICK_TIMEOUT_MS).use { response ->
            val answer = response.readLimited(PLAYER_MAX_BYTES)
            if (answer.size > PLAYER_MAX_BYTES) null else STRICT_JSON.parseToJsonElement(answer.toString(Charsets.UTF_8)) as? JsonObject
        }

    /**
     * A YouTube link's title, channel, and thumbnail from oEmbed in about a second; null for other links,
     * or when YouTube doesn't answer (yt-dlp's read fills them in then).
     */
    suspend fun quickInfo(source: Source, url: String): QuickInfo? {
        channelTitle(source)?.let { return it }
        val address = oembedUrl(source, url).ifEmpty { return null }
        return withContext(Dispatchers.IO) {
            try {
                Http.get(address, BROWSER_AGENT, { urlSplit(it).scheme == "https" }, mapOf("Accept" to "application/json"),
                    timeoutMs = QUICK_TIMEOUT_MS).use { response ->
                    val body = response.readLimited(OEMBED_MAX_BYTES)
                    if (response.code != 200 || body.size > OEMBED_MAX_BYTES) return@use null
                    (STRICT_JSON.parseToJsonElement(body.toString(Charsets.UTF_8)) as? JsonObject)?.let(::quickInfoFrom)
                }
            } catch (error: IOException) {
                null
            } catch (error: IllegalArgumentException) {
                null // not JSON
            }
        }
    }

    /**
     * Search YouTube (or YouTube Music's songs, [music]); each result goes to [onResult] as it arrives.
     * Throws AnalyzeError when the search found nothing because it couldn't run.
     */
    suspend fun search(query: String, music: Boolean, options: DownloadOptions, limit: Int = FIRST_RESULTS,
                       onResult: (SearchResult) -> Unit = {}): List<SearchResult> = withTools {
        val marker = runMarker()
        val results = mutableListOf<SearchResult>()
        val seen = mutableSetOf<String>()
        val errors = mutableListOf<String>()
        val code = ytdlp.run(searchCommand(query, music, limit, ytdlp.tools, ytdlp.cacheDir.path, options, marker)) { stream, line ->
            val event = parseLine(stream, line, marker)
            when (event.kind) {
                "entry" -> resultFrom(event.data, music)?.takeIf { seen.add(it.id) }?.let {
                    results.add(it)
                    onResult(it)
                }
                "error" -> errors.add(event.text)
            }
        }
        if (code != 0 && results.isEmpty()) throw AnalyzeError(classify(errors.lastOrNull() ?: "yt-dlp exited with status $code"))
        results
    }

    /** Run [work] with yt-dlp ready; throws AnalyzeError when the download tools are missing or don't start. */
    private suspend fun <T> withTools(work: suspend () -> T): T = try {
        ytdlp.prepare()
        work()
    } catch (error: ToolsMissing) {
        throw AnalyzeError(Failure(CATEGORIES.getValue("tools"), error.message.orEmpty()))
    }

    private companion object {
        const val TAG = "Analyzer"
        // Safari on macOS: YouTube refuses bare or app-named UAs.
        const val BROWSER_AGENT = PLAYER_AGENT
        const val QUICK_TIMEOUT_MS = 8_000
        const val LOG_TAIL = 8
        const val AGAIN_AFTER_MS = 800L
        /** How many links' details are kept, and for how long their addresses are trusted. */
        const val KEPT_DETAILS = 8
        const val DETAILS_LAST_NANOS = 30L * 60 * 1_000_000_000
    }
}
