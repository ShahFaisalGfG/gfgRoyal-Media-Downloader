package com.gfgroyal.mediadownloader.engine

import android.util.Log
import com.gfgroyal.mediadownloader.BuildConfig
import com.gfgroyal.mediadownloader.core.Analysis
import com.gfgroyal.mediadownloader.core.Auth
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.FIRST_RESULTS
import com.gfgroyal.mediadownloader.core.Failure
import com.gfgroyal.mediadownloader.core.LIST_CLIENT_ID
import com.gfgroyal.mediadownloader.core.LIST_CLIENT_VERSION
import com.gfgroyal.mediadownloader.core.LIST_MAX_PAGES
import com.gfgroyal.mediadownloader.core.LIST_URL
import com.gfgroyal.mediadownloader.core.MIX_LIMIT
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
import com.gfgroyal.mediadownloader.core.YOUTUBE_HOSTS
import com.gfgroyal.mediadownloader.core.analyzeCommand
import com.gfgroyal.mediadownloader.core.asksToSignIn
import com.gfgroyal.mediadownloader.core.channelTitle
import com.gfgroyal.mediadownloader.core.classify
import com.gfgroyal.mediadownloader.core.firstListPage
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
import com.gfgroyal.mediadownloader.core.playerFromPage
import com.gfgroyal.mediadownloader.core.playerRequest
import com.gfgroyal.mediadownloader.core.playerVideoId
import com.gfgroyal.mediadownloader.core.quickInfoFrom
import com.gfgroyal.mediadownloader.core.resultFrom
import com.gfgroyal.mediadownloader.core.runMarker
import com.gfgroyal.mediadownloader.core.searchCommand
import com.gfgroyal.mediadownloader.core.sourceFromUrl
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.core.visitorFrom
import com.gfgroyal.mediadownloader.core.watchPage
import com.gfgroyal.mediadownloader.data.SignIns
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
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

    /**
     * Read [url]: a YouTube video or playlist straight from YouTube, anything else with yt-dlp, signed in
     * when the site has a sign-in; throws AnalyzeError with the reason when it can't. Cancelling stops
     * yt-dlp.
     */
    suspend fun analyze(url: String, options: DownloadOptions, single: Boolean = false): Analysis {
        readFromYouTube(url, options, single)?.let { return it }
        val checkout = signIns.checkout(url, File(scratch, "read-${System.nanoTime()}"))
        try {
            return analyze(url, options, checkout?.auth, single)
        } finally {
            checkout?.let {
                signIns.checkin(it)
                it.file.parentFile?.deleteRecursively()
            }
        }
    }

    private suspend fun analyze(url: String, options: DownloadOptions, auth: Auth?, single: Boolean): Analysis {
        ytdlp.prepare()
        val payload = StringBuilder()
        val errors = mutableListOf<String>()
        val mix = runCatching { isMix(sourceFromUrl(url)) }.getOrDefault(false)
        val command = analyzeCommand(url, ytdlp.tools, ytdlp.cacheDir.path, auth, options, single, limit = if (mix) MIX_LIMIT else 0)
        val started = System.nanoTime()
        val code = ytdlp.run(command) { stream, line ->
            val text = line.trim()
            if (BuildConfig.DEBUG) Log.d(TAG, "${(System.nanoTime() - started) / 1_000_000} ms: ${text.take(160)}")
            if (stream == "out" && text.startsWith("{")) {
                payload.setLength(0) // the last JSON line is the link's
                payload.append(text)
            } else if (text.startsWith("ERROR:")) {
                errors.add(text.substring(6).trim())
            }
        }
        if (BuildConfig.DEBUG) Log.d(TAG, "read $url in ${(System.nanoTime() - started) / 1_000_000} ms")
        if (payload.isNotEmpty()) {
            val info = runCatching { STRICT_JSON.parseToJsonElement(payload.toString()) }.getOrElse {
                throw AnalyzeError(classify("yt-dlp returned unreadable details: ${it.message}"))
            }
            if (info is JsonObject) return parseInfo(info, options)
        }
        throw AnalyzeError(classify(errors.lastOrNull() ?: "yt-dlp exited with status $code", signedIn = auth != null, single = single))
    }

    /** A YouTube video's qualities or playlist's videos straight from YouTube; null when yt-dlp has to read the link. */
    private suspend fun readFromYouTube(url: String, options: DownloadOptions, single: Boolean): Analysis? = withContext(Dispatchers.IO) {
        val source = runCatching { sourceFromUrl(url) }.getOrNull() ?: return@withContext null
        val video = playerVideoId(source)
        val list = if (single) "" else openListId(source)
        if (video.isEmpty() && list.isEmpty()) return@withContext null
        val started = System.nanoTime()
        val info = try {
            if (video.isNotEmpty()) readVideo(video) else readList(list)
        } catch (error: IOException) {
            null
        } catch (error: IllegalArgumentException) {
            null // not JSON
        }
        if (BuildConfig.DEBUG) Log.d(TAG, "YouTube ${if (info == null) "left $url to yt-dlp" else "read $url"} in ${(System.nanoTime() - started) / 1_000_000} ms")
        info?.let { parseInfo(it, options) }
    }

    /** A video from the player service, asked again once it has named this visitor, else from the video's page. */
    private fun CoroutineScope.readVideo(id: String): JsonObject? {
        val headers = mapOf("X-YouTube-Client-Name" to PLAYER_CLIENT_ID, "X-YouTube-Client-Version" to PLAYER_CLIENT_VERSION)
        for (attempt in 1..2) {
            ensureActive()
            val known = visitor
            val named = if (known.isEmpty()) headers else headers + ("X-Goog-Visitor-Id" to known)
            val answer = ask(PLAYER_URL, playerRequest(id, known), named) ?: return null
            infoFromPlayer(answer, id)?.let { return it }
            if (!asksToSignIn(answer)) break
            visitor = if (known.isEmpty()) visitorFrom(answer) else ""
        }
        ensureActive()
        return Http.get(watchPage(id), PLAYER_AGENT, { address -> urlSplit(address).let { it.scheme == "https" && it.hostname in YOUTUBE_HOSTS } },
            timeoutMs = QUICK_TIMEOUT_MS).use { response ->
            val body = response.readLimited(PLAYER_MAX_BYTES)
            if (response.code != 200 || body.size > PLAYER_MAX_BYTES) return@use null
            playerFromPage(body.toString(Charsets.UTF_8))?.let { infoFromPlayer(it, id) }
        }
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
                       onResult: (SearchResult) -> Unit = {}): List<SearchResult> {
        ytdlp.prepare()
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
        return results
    }

    private companion object {
        const val TAG = "Analyzer"
        // A plain browser name: YouTube refuses some requests from other clients.
        const val BROWSER_AGENT = "Mozilla/5.0"
        const val QUICK_TIMEOUT_MS = 8_000
    }
}
