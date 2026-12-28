package com.gfgroyal.mediadownloader.core

import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.security.SecureRandom
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.round

/*
 * Finds the video a web page plays, from what its player asked for in the Browser (`gfgmd/core/page_media.py`).
 *
 * A page's HTML often offers yt-dlp only a small fallback file, while the page's script asks for a list with
 * better streams. The Browser sees those requests; this picks out the lists and files among them, reads the
 * lists with the page's own session, and gives each video as yt-dlp's details, so the quality choices, the
 * queue, and the retries work on it as on any link.
 *
 * What a page says about its players (`page.js`) only orders the choices: a page can claim anything.
 */

/** What a page asked for: a list of streams in one of two forms, or a media file. */
enum class StreamKind { HLS, DASH, FILE }

/** What a download of a page's video is filed under when the page was opened in Incognito. */
const val PRIVATE_SITE = "incognito"

/** The largest list a page's player is taken to need. */
const val LIST_MAX_BYTES = 8 * 1024 * 1024
// A page's requests kept (the newest), the lists and files read for one press of Download, and how many at once.
private const val MAX_REQUESTS = 200
private const val MAX_READ = 16
private const val AT_ONCE = 6
// Two lengths this close are one video's: a list counts whole pieces, a player what it decoded.
private const val SAME_SECONDS = 1.5
private const val SAME_SHARE = 0.01
// How long an advert that doesn't say it is one lasts at most, and how many times that the video after it at least.
private const val SHORT_CLIP = 90.0
private const val MUCH_LONGER = 5

private val LIST_TYPES = mapOf(
    "application/vnd.apple.mpegurl" to StreamKind.HLS, "application/x-mpegurl" to StreamKind.HLS,
    "audio/mpegurl" to StreamKind.HLS, "audio/x-mpegurl" to StreamKind.HLS, "application/dash+xml" to StreamKind.DASH,
)
private val LIST_NAMES = mapOf(".m3u8" to StreamKind.HLS, ".mpd" to StreamKind.DASH)
private val FILE_NAMES = mapOf(
    ".mp4" to "mp4", ".m4v" to "mp4", ".webm" to "webm", ".mov" to "mov", ".mkv" to "mkv", ".mp3" to "mp3",
    ".m4a" to "m4a", ".aac" to "aac", ".ogg" to "ogg", ".opus" to "opus", ".flac" to "flac", ".wav" to "wav",
)
private val FILE_TYPES = mapOf(
    "video/mp4" to "mp4", "video/webm" to "webm", "video/quicktime" to "mov", "video/x-matroska" to "mkv",
    "audio/mpeg" to "mp3", "audio/mp4" to "m4a", "audio/aac" to "aac", "audio/ogg" to "ogg", "audio/flac" to "flac",
    "audio/wav" to "wav", "audio/webm" to "webm",
)
private val SOUND = setOf("mp3", "m4a", "aac", "ogg", "opus", "flac", "wav")
private val VAGUE_TYPES = setOf("", "application/octet-stream", "binary/octet-stream")
// Pieces of a stream, which are no video of their own: by type, by ending, and by the names packagers give them.
private val PIECE_TYPES = listOf("video/mp2t", "video/iso.segment", "audio/iso.segment")
/** Words in an address that hint at a list when its ending doesn't say ("/manifest?id=7"). */
private val LIST_HINT = Regex("m3u8|mpd|hls|dash|manifest|playlist", RegexOption.IGNORE_CASE)
private val OTHER_FILE = Regex("\\.(?:js|mjs|css|json|jpe?g|png|gif|webp|avif|svg|ico|woff2?|ttf|html?|php|vtt|srt|ts|m4s|key|wasm)$", RegexOption.IGNORE_CASE)
private val PIECE_NAME = Regex("\\.(?:ts|m4s|cmf[va])$|(?:^|[/_-])(?:init|seg|segment|chunk|frag|fragment)[-_.\\d]*[^/]*\\.mp4$", RegexOption.IGNORE_CASE)
private val KEY = Regex("(?m)^#EXT-X-(?:SESSION-)?KEY:(.*)$")
private val KEY_METHOD = Regex("METHOD=([\\w-]+)")
private val KEY_SYSTEM = Regex("KEYFORMAT=\"([^\"]*)\"")
private val PIECE_SECONDS = Regex("(?m)^#EXTINF:([\\d.]+)")
private val LIVE_MPD = Regex("<MPD\\b[^>]*\\btype=[\"']dynamic")

/** A list or a media file the page asked for, with the headers its server may insist on. */
data class PageRequest(val address: String, val kind: StreamKind, val extension: String = "", val referer: String = "", val origin: String = "")

/**
 * A player on the page, as the page describes it: [playing] once it was started, [running] while it plays,
 * [shown] the part of the screen it takes, and [link] the page of the post it is in or, for a [preview], the page it leads to.
 * An [advert] plays in front of the page's video.
 */
data class PagePlayer(
    val source: String = "", val duration: Double = 0.0, val width: Int = 0, val height: Int = 0, val playing: Boolean = false,
    val running: Boolean = false, val shown: Int = 0, val link: String = "", val preview: Boolean = false,
    val advert: Boolean = false,
)

/** The player Download takes: the one playing or, with none, one stopped part-way; the largest on the screen of several. */
fun currentPlayer(players: List<PagePlayer>): PagePlayer? =
    players.filter { it.playing }.maxWithOrNull(compareBy({ it.running }, { it.shown }))

/**
 * The page shown when Download was pressed. A [private] one is named in no lasting record. [cookies] gives
 * those the browser sends to an address: Android's WebView tells them for one address at a time.
 */
class Page(
    val address: String, val title: String, val userAgent: String, val private: Boolean = false, val image: String = "",
    val players: List<PagePlayer> = emptyList(), val cookies: (String) -> List<Cookie> = { emptyList() },
)

/** One video found on a page: yt-dlp's details for it, and what the choice between several shows. */
data class PageVideo(
    val info: JsonObject, val kind: StreamKind, val duration: Double = 0.0, val height: Int = 0, val size: Long = 0,
    /** Its length or address is that of a player on the page. */
    val playing: Boolean = false,
    val address: String = "",
    /** Addresses its list names, which are no videos of their own. */
    val parts: Set<String> = emptySet(),
)

/** What a page held: its videos, best match first, and whether others were left out as copy-protected. */
class PageMedia(val videos: List<PageVideo> = emptyList(), val protected: Boolean = false) {
    /**
     * The video meant without asking: the only one, or the one playing when no other plays and none is longer,
     * as the video behind an advert is. A file of unknown length is judged by its size.
     */
    val clear: PageVideo?
        get() {
            val first = videos.firstOrNull() ?: return null
            val longer = videos.drop(1).any { if (it.duration > 0) it.playing || it.duration > first.duration else it.size >= first.size }
            return first.takeIf { videos.size == 1 || (it.playing && !longer) }
        }

    /**
     * The video to offer for [player], one of the page's [players]: the one it shows or, while an advert plays, the
     * longest other one (or the only one of unknown length), null when that isn't there yet. On a site the app doesn't know, a short clip whose page has
     * asked for one much longer video that no player shows is taken for an advert too ([known] sites load the next
     * video of a feed that way).
     */
    fun meantBy(player: PagePlayer, players: List<PagePlayer>, known: Boolean): PageVideo? {
        val others = videos.filter { it.duration > 0 && it.address != player.source && !sameLength(it.duration, player.duration) }
        if (player.advert) return others.filter { it.duration > player.duration }.maxByOrNull { it.duration }
            ?: videos.singleOrNull { it.duration == 0.0 && it.address != player.source }
        val shown = shownBy(player)
        if (known || player.link.isNotEmpty() || player.duration <= 0 || player.duration > SHORT_CLIP) return shown
        val waiting = others.filter { it.duration > MUCH_LONGER * player.duration && players.none { other -> sameLength(other.duration, it.duration) } }
        return waiting.singleOrNull() ?: shown
    }

    /** The video [player] shows: the one at its address or of its length, or the only one when it tells no length. */
    fun shownBy(player: PagePlayer): PageVideo? = videos.firstOrNull { it.address == player.source }
        ?: videos.filter { sameLength(it.duration, player.duration) }.minByOrNull { abs(it.duration - player.duration) }
        ?: videos.singleOrNull()?.takeIf { player.duration == 0.0 || it.duration == 0.0 }
}

/** The lists and media files a page asked for, newest last; each page has its own. */
class PageRequests {
    private val found = LinkedHashMap<String, PageRequest>()

    @Synchronized fun all(): List<PageRequest> = found.values.toList()

    /** Note a request; true when it is, or may be, a list or a media file not seen before. [ranged] ones asked for a part of a file. */
    @Synchronized fun add(address: String, referer: String = "", origin: String = "", ranged: Boolean = false): Boolean {
        val (kind, extension) = streamKind(address) ?: likelyKind(address, ranged) ?: return false
        val new = found.remove(address) == null
        found[address] = PageRequest(address, kind, extension, referer, origin)
        while (found.size > MAX_REQUESTS) found.remove(found.keys.first())
        return new
    }
}

/**
 * The details a link was read with, without the page they came from, for a download from Incognito: yt-dlp
 * would write that page into the file.
 */
fun nameless(info: JsonObject): JsonObject = JsonObject(info.filterKeys { it !in NAMES_THE_PAGE } + ("id" to JsonPrimitive(madeUpId())))

private val NAMES_THE_PAGE = setOf("webpage_url", "original_url", "webpage_url_basename", "webpage_url_domain", "display_id",
    "channel_url", "uploader_url", "description", "comments")

/**
 * What a page's video is queued and archived as: one video of the page's site, which a private one doesn't name.
 */
fun pageSource(videoId: String, page: String, private: Boolean): Source =
    Source("video", videoId, if (private) PRIVATE_SITE else resolveSite(urlSplit(page).hostname).key)

/**
 * Whether an address is a list of streams or a media file, and the file's extension; null for anything
 * else, a stream's pieces included.
 */
fun streamKind(address: String, contentType: String = ""): Pair<StreamKind, String>? {
    val parts = urlSplit(address)
    if (parts.scheme !in setOf("https", "http") || ('[' in parts.netloc) != (']' in parts.netloc)) return null
    val type = contentType.substringBefore(';').trim().lowercase()
    val path = parts.path.lowercase()
    val ending = path.substringAfterLast('/').let { if ('.' in it) ".${it.substringAfterLast('.')}" else "" }
    (LIST_TYPES[type] ?: LIST_NAMES[ending])?.let { return it to "" }
    if (PIECE_TYPES.any(type::startsWith) || PIECE_NAME.containsMatchIn(path)) return null
    // A server that names no useful type leaves the address to say; a web page or a picture is neither.
    val named = if (type in VAGUE_TYPES || type.startsWith("video/") || type.startsWith("audio/")) FILE_NAMES[ending] else null
    return (FILE_TYPES[type] ?: named)?.let { StreamKind.FILE to it }
}

/**
 * What an address whose ending says nothing may be. Android's WebView tells what a page asks for but not
 * the type it got, so these are read to find out, and left out when they are something else.
 */
private fun likelyKind(address: String, ranged: Boolean): Pair<StreamKind, String>? {
    val parts = urlSplit(address)
    val path = parts.path.lowercase()
    if (parts.scheme !in setOf("https", "http") || OTHER_FILE.containsMatchIn(path) || PIECE_NAME.containsMatchIn(path)) return null
    return if (ranged) StreamKind.FILE to "" else if (LIST_HINT.containsMatchIn("${parts.path}?${parts.query}")) StreamKind.HLS to "" else null
}

/** [requests] with the files the page's players show, which Android can load without the page asking for them. */
fun withPlayers(requests: List<PageRequest>, page: Page): List<PageRequest> {
    val known = requests.map { it.address }.toSet()
    return requests + page.players.map { it.source }.filter { it !in known }.distinct().mapNotNull { source ->
        (streamKind(source) ?: likelyKind(source, ranged = true))?.let { (kind, extension) -> PageRequest(source, kind, extension, page.address) }
    }
}

/**
 * The players that `page.js` found in the page and its frames, and the page's picture. The answers
 * come from the page, so anything unexpected in them is left out.
 */
fun readPlayers(answers: List<String>): Pair<List<PagePlayer>, String> {
    val players = mutableListOf<PagePlayer>()
    var image = ""
    for (answer in answers) {
        val told = runCatching { STRICT_JSON.parseToJsonElement(answer) }.getOrNull().obj ?: continue
        image = image.ifEmpty { told["image"].told() }
        for (item in told["players"].array.orEmpty().take(8)) {
            if (item !is JsonObject) continue
            players += readPlayer(item)
            image = image.ifEmpty { item["poster"].told() }
        }
    }
    return players to if (image.startsWith("https://")) image else ""
}

private fun readPlayer(told: JsonObject) = PagePlayer(told["source"].told(), told["duration"].count(), told["width"].count().toInt(),
    told["height"].count().toInt(), told["playing"].isTrue(), told["running"].isTrue(), told["shown"].count().toInt(),
    told["link"].told().takeIf { it.startsWith("https://") || it.startsWith("http://") }.orEmpty(), told["preview"].isTrue(), told["advert"].isTrue())

/** What a page tells by itself: that one of its videos was started or none is left, or that the button on one was pressed. */
class PageWord(val playing: Boolean?, val pressed: PagePlayer?)

fun readWord(text: String): PageWord {
    val told = runCatching { STRICT_JSON.parseToJsonElement(text) }.getOrNull().obj
    return PageWord(told?.get("playing")?.let { it.isTrue() }, told?.get("press").obj?.let(::readPlayer))
}

/**
 * The lists that `page.js` found named in the page at [page], which was opened only to read it, and how long the
 * page says its video is.
 */
fun readNamed(answers: List<String>, page: String): Pair<List<PageRequest>, Double> {
    val parts = urlSplit(page)
    val site = "${parts.scheme}://${parts.netloc}"
    val told = answers.mapNotNull { runCatching { STRICT_JSON.parseToJsonElement(it) }.getOrNull().obj }
    val named = told.flatMap { it["named"].array.orEmpty().take(MAX_READ) }.map { it.told() }.distinct().mapNotNull { address ->
        val (kind, extension) = streamKind(address)?.takeIf { it.first != StreamKind.FILE } ?: return@mapNotNull null
        PageRequest(address, kind, extension, "$site/", if (urlSplit(address).netloc != parts.netloc) site else "")
    }
    return named to (told.map { it["seconds"].count() }.firstOrNull { it > 0 } ?: 0.0)
}

/**
 * The page's own video on a page opened only to read it, where nothing plays: the list of the length the page
 * ([seconds]) or its player tells. When neither does, the only one it [asked] for, or names, that is too long for
 * an advert or a trailer. Null leaves the page to yt-dlp.
 */
fun linkedVideo(media: PageMedia, players: List<PagePlayer>, seconds: Double, asked: Set<String>): PageVideo? {
    val lists = media.videos.filter { it.kind != StreamKind.FILE && it.duration > 0 }
    val length = if (seconds > 0) seconds else players.maxOfOrNull { it.duration } ?: 0.0
    if (length > 0) return lists.filter { sameLength(it.duration, length) }.maxWithOrNull(compareBy({ it.address in asked }, { it.height }))
    val long = lists.filter { it.duration > SHORT_CLIP }
    return long.filter { it.address in asked }.ifEmpty { long }.singleOrNull()
}

private fun JsonElement?.isTrue(): Boolean = (this as? JsonPrimitive)?.takeIf { !it.isString }?.booleanOrNull == true

private fun JsonElement?.told(): String =
    (this as? JsonPrimitive)?.takeIf { it.isString && it.content.length < 4096 }?.content.orEmpty()

private fun JsonElement?.count(): Double = number()?.takeIf { it >= 0 && it < 1e7 } ?: 0.0

// ── Reading with the page's session ──────────────────────────────────────────

/** The requests a read makes, each with the page's session; tests pass a stand-in. */
interface PageFetcher {
    /** Where the list at [address] was read from in the end, and its text; null when it can't be read. */
    suspend fun text(address: String, request: PageRequest): Pair<String, String>?

    /** What a file's server says of it. */
    suspend fun file(request: PageRequest): PageFile
}

/** A file's type, and its size in bytes; empty and 0 when its server doesn't say. */
data class PageFile(val type: String = "", val size: Long = 0)

/** The videos among a page's requests: the one playing first, then the longest. */
suspend fun readPage(page: Page, requests: List<PageRequest>, fetch: PageFetcher): PageMedia = coroutineScope {
    // Those whose address says what they are come before the ones that only may be a list or a file.
    val (files, lists) = requests.sortedBy { streamKind(it.address) != null }.partition { it.kind == StreamKind.FILE }
    val turns = Semaphore(AT_ONCE)
    val read = (lists.takeLast(MAX_READ) + files.takeLast(MAX_READ))
        .map { request -> async { turns.withPermit { readRequest(request, page, fetch) } } }.awaitAll()
    val found = read.flatMap { it.videos }
    val parts = found.flatMapTo(mutableSetOf()) { it.parts }
    val videos = joined(withoutRepeats(found.filter { it.address !in parts }))
    PageMedia(videos.sortedWith(compareBy({ !it.playing }, { -it.duration }, { -it.height }, { -it.size })), read.any { it.protected })
}

/** The video of one list or file; none when it turns out to be neither. */
private suspend fun readRequest(request: PageRequest, page: Page, fetch: PageFetcher): PageMedia {
    if (request.kind != StreamKind.FILE) return readList(request, page, fetch)
    val file = fetch.file(request)
    val extension = request.extension.ifEmpty {
        val (kind, found) = streamKind(request.address, file.type) ?: return PageMedia()
        if (kind != StreamKind.FILE) return readList(request, page, fetch) // a player showed a list as its file
        found
    }
    return PageMedia(listOf(fileVideo(request, extension, file.size, page)))
}

/** The video of one list; none when it can't be read, or is live or copy-protected. */
private suspend fun readList(request: PageRequest, page: Page, fetch: PageFetcher): PageMedia {
    val (address, text) = fetch.text(request.address, request) ?: return PageMedia()
    return if ("<MPD" in text) readMpd(text, address, request, page) else readHls(text, address, request, page, fetch)
}

private fun readMpd(text: String, address: String, request: PageRequest, page: Page): PageMedia {
    if ("<ContentProtection" in text) return PageMedia(protected = true)
    if (LIVE_MPD.containsMatchIn(text)) return PageMedia()
    val formats = mpdFormats(text, address).ifEmpty { return PageMedia() }
    val pieces = formats.flatMap { format -> format["fragments"].array?.map { it.obj?.get("url").text() } ?: listOf(format["url"].text()) }
    return PageMedia(listOf(video(request, page, formats, mpdSeconds(text), pieces.toSet(), StreamKind.DASH)))
}

private suspend fun readHls(text: String, address: String, request: PageRequest, page: Page, fetch: PageFetcher): PageMedia {
    if (!text.trimStart().startsWith("#EXTM3U")) return PageMedia()
    if (isProtected(text)) return PageMedia(protected = true)
    var formats = emptyList<JsonObject>()
    var pieces = text
    var piecesAt = address
    if ("#EXT-X-STREAM-INF" in text) {
        formats = hlsFormats(text, address, 0.0, unsized = true)
        // The list of lists gives no length: one of its streams does, and says whether it is live.
        val best = formats.filter { it["vcodec"].text() != "none" }
            .maxWithOrNull(compareBy({ it["height"].number() ?: 0.0 }, { it["tbr"].number() ?: 0.0 })) ?: return PageMedia()
        val answer = fetch.text(best["url"].text(), request) ?: return PageMedia()
        piecesAt = answer.first
        pieces = answer.second
        if (isProtected(pieces)) return PageMedia(protected = true)
    }
    if ("#EXT-X-ENDLIST" !in pieces && "#EXT-X-PLAYLIST-TYPE:VOD" !in pieces) return PageMedia() // live
    val seconds = PIECE_SECONDS.findAll(pieces).sumOf { it.groupValues[1].toDoubleOrNull() ?: 0.0 }
    val named = formats.map { it["url"].text() }
    formats = if (named.isNotEmpty()) hlsFormats(text, address, seconds, unsized = true) else listOf(buildJsonObject {
        put("format_id", "hls")
        put("url", address)
        put("protocol", "m3u8_native")
        put("ext", "mp4")
        put("vcodec", "avc1")
        put("acodec", "mp4a")
    })
    val parts = pieces.lineSequence().map { it.trim() }.filter { it.isNotEmpty() && !it.startsWith("#") }.map { urlJoin(piecesAt, it) }
    return PageMedia(listOf(video(request, page, formats, seconds, named.toSet() + parts)))
}

/**
 * True for a list whose pieces are locked by a copy protection system. AES-128 with a plain key isn't one:
 * every player the site lets in is given that key, yt-dlp included.
 */
fun isProtected(playlist: String): Boolean = "#EXT-X-FAXS-CM" in playlist || KEY.findAll(playlist).any { key ->
    val method = KEY_METHOD.find(key.groupValues[1])?.groupValues?.get(1)
    val system = KEY_SYSTEM.find(key.groupValues[1])?.groupValues?.get(1)
    (method != null && method != "NONE" && method != "AES-128") || (system != null && system != "identity")
}

private fun fileVideo(request: PageRequest, extension: String, size: Long, page: Page): PageVideo {
    val player = page.players.firstOrNull { it.source == request.address }
    val format = buildJsonObject {
        put("format_id", "file")
        put("url", request.address)
        put("protocol", urlSplit(request.address).scheme)
        put("ext", extension)
        put("vcodec", if (extension in SOUND) "none" else "avc1")
        put("acodec", if (extension in SOUND) extension else "mp4a")
        if (size > 0) put("filesize", size)
        player?.let { sizeOf(it).forEach { (name, value) -> put(name, value) } }
    }
    return video(request, page, listOf(format), player?.duration ?: 0.0, emptySet(), StreamKind.FILE).copy(playing = player != null, size = size)
}

/** The size of the picture a player shows, as yt-dlp's fields; none when it shows no picture yet. */
private fun sizeOf(player: PagePlayer): Map<String, JsonPrimitive> =
    if (player.height == 0) emptyMap()
    else mapOf("width" to player.width, "height" to player.height).filterValues { it > 0 }.mapValues { JsonPrimitive(it.value) }

/** A video as yt-dlp's details, with the headers and cookies its servers expect. */
private fun video(request: PageRequest, page: Page, formats: List<JsonObject>, seconds: Double, parts: Set<String>,
                  kind: StreamKind = StreamKind.HLS): PageVideo {
    val player = page.players.firstOrNull { sameLength(it.duration, seconds) }
    // A list with one stream doesn't give its size; the player showing it does.
    val sized = if (player != null && formats.size == 1 && (formats[0]["height"].number() ?: 0.0) == 0.0) {
        listOf(JsonObject(formats[0] + sizeOf(player)))
    } else formats
    val headers = buildJsonObject { pageHeaders(page.userAgent, request).forEach { (name, value) -> put(name, value) } }
    // A server's cookies can differ from folder to folder, so each folder is asked for once.
    val servers = (listOf(request.address) + parts + sized.map { it["url"].text() }).distinctBy { it.substringBefore('?').substringBeforeLast('/') }
    val cookies = cookieField(servers.flatMap(page.cookies).distinctBy { it.key })
    val complete = sized.map { format ->
        JsonObject(format + ("http_headers" to headers) + if (cookies.isEmpty()) emptyMap() else mapOf("cookies" to JsonPrimitive(cookies)))
    }
    val info = buildJsonObject {
        put("id", videoId(page, seconds))
        put("title", page.title.trim().ifEmpty { pageName(page.address) })
        put("extractor", "generic")
        put("extractor_key", "Generic")
        put("formats", JsonArray(complete))
        if (seconds > 0) put("duration", round(seconds * 1000) / 1000)
        if (page.image.isNotEmpty()) put("thumbnail", page.image)
        if (!page.private) put("webpage_url", page.address)
    }
    val height = complete.mapNotNull { format ->
        format["height"].number()?.takeIf { it > 0 }?.let { min(it, format["width"].number() ?: it) }
    }.maxOrNull() ?: 0.0
    val size = complete.maxOf { it["filesize_approx"].number() ?: 0.0 }
    return PageVideo(info, kind, seconds, height.toInt(), size.toLong(), player != null, request.address, parts)
}

/** What a page without a title is called: a file opened by itself by its name, any other by its site. */
private fun pageName(address: String): String {
    val parts = urlSplit(address)
    val name = if (streamKind(address) != null) unquote(parts.path.substringAfterLast('/')).substringBeforeLast('.', "") else ""
    return name.ifEmpty { parts.hostname }.ifEmpty { "Video" }
}

/**
 * The same for a page's video each time, so it isn't downloaded twice; a private page's is made up, as one
 * worked out from the address would tell which page it was.
 */
private fun videoId(page: Page, seconds: Double): String =
    if (page.private) madeUpId() else sha256Hex("${page.address.substringBefore('#')} ${round(seconds).toLong()}").take(10)

private fun madeUpId(): String = ByteArray(5).also(SecureRandom()::nextBytes).joinToString("") { "%02x".format(it) }

/** Each video once: a player asks for its list again with a new token in the address. */
private fun withoutRepeats(videos: List<PageVideo>): List<PageVideo> = videos.associateBy { video ->
    val parts = urlSplit(video.address)
    // A file of unknown length is told apart by its size.
    listOf(parts.hostname, parts.path, round(video.duration), if (video.kind == StreamKind.FILE) video.size else 0)
}.values.toList()

/** A file of the same length as the one list of that length is the same video in another quality. */
private fun joined(videos: List<PageVideo>): List<PageVideo> {
    val lists = videos.filter { it.kind != StreamKind.FILE }
    val pairs = videos.filter { it.kind == StreamKind.FILE && it.info["formats"].array?.firstOrNull().obj?.get("vcodec").text() != "none" }
        .mapNotNull { file -> lists.singleOrNull { sameLength(file.duration, it.duration) }?.let { file to it } }
    return videos.filter { video -> pairs.none { it.first === video } }.map { video ->
        val same = pairs.filter { it.second === video }.map { it.first }.ifEmpty { return@map video }
        val formats = same.asReversed().flatMap { it.info["formats"].array.orEmpty() } + video.info["formats"].array.orEmpty()
        video.copy(info = JsonObject(video.info + ("formats" to JsonArray(formats))), playing = video.playing || same.any { it.playing })
    }
}

private fun sameLength(one: Double, other: Double): Boolean =
    one > 0 && other > 0 && abs(one - other) <= max(SAME_SECONDS, SAME_SHARE * max(one, other))

// ── Headers and cookies ──────────────────────────────────────────────────────

/** The headers a page's player sent with [request], for reading a list and for yt-dlp. */
fun pageHeaders(userAgent: String, request: PageRequest): Map<String, String> =
    linkedMapOf("User-Agent" to userAgent, "Referer" to request.referer, "Origin" to request.origin).filterValues { it.isNotEmpty() }

/** Python's cookie jar, which yt-dlp uses, knows a server without dots ("localhost") as "localhost.local". */
private fun jarDomain(cookie: Cookie): String = if ('.' in cookie.domain) cookie.domain else "${cookie.domain}.local"

/** Cookies as yt-dlp's `cookies` field, each with the servers and addresses it belongs to. */
private fun cookieField(cookies: List<Cookie>): String = dropExpired(cookies).joinToString("; ") { cookie ->
    listOfNotNull("${cookie.name}=${quotedCookie(cookie.value)}", "Domain=${jarDomain(cookie)}", "Path=${cookie.path.ifEmpty { "/" }}",
        if (cookie.secure) "Secure" else null, if (cookie.expires > 0) "Expires=${cookie.expires}" else null).joinToString("; ")
}

private val PLAIN_COOKIE = Regex("[A-Za-z0-9_!#$%&'*+.^`|~:-]+")

/** A cookie's value as Python's SimpleCookie writes it: quoted when it holds more than plain characters. */
private fun quotedCookie(value: String): String {
    if (PLAIN_COOKIE.matches(value)) return value
    return value.asIterable().joinToString("", "\"", "\"") { char ->
        when {
            char == '"' || char == '\\' -> "\\$char"
            char.code > 255 || char.toString().matches(PLAIN_COOKIE) || char in " ()/<=>?@[]{}" -> char.toString()
            else -> "\\%03o".format(char.code)
        }
    }
}
