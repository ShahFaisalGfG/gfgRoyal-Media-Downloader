package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

/*
 * One YouTube video's qualities and sizes in one request. yt-dlp starts Python, loads the watch page and
 * the player, and solves YouTube's challenge to get links it can download, which takes many seconds; the
 * link sheet only lists qualities, which YouTube's player service answers outright. It is asked as the
 * client yt-dlp itself uses where it can't run JavaScript. A first request often gets a sign-in check and
 * a visitor ID; the ID goes with the next request, as a browser would send it. The video's own page lists
 * the same details. Anything but a plain answer from those (a live stream, a private video) is left to yt-dlp.
 */

const val PLAYER_URL = "https://www.youtube.com/youtubei/v1/player?prettyPrint=false"
/** The client's number, which the service takes as a header beside its name in the request. */
const val PLAYER_CLIENT_ID = "101"
const val PLAYER_CLIENT_VERSION = "1.02"
const val PLAYER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15"
/** The largest answer read; a long video's is a few hundred kilobytes. */
const val PLAYER_MAX_BYTES = 8 * 1024 * 1024
/** yt-dlp's name for the same client, which needs no JavaScript challenge. */
const val PLAYER_YTDLP_CLIENT = "visionos"

/** The video a link is for when the player service can list its qualities: a YouTube video or Short, else "". */
fun playerVideoId(source: Source): String =
    if (source.site == "youtube" && (source.kind == "video" || source.kind == "short")) source.sourceId else ""

/** The request's body for [videoId], as the visitor YouTube named [visitor] ("" before it names one). */
fun playerRequest(videoId: String, visitor: String = ""): String = buildJsonObject {
    putJsonObject("context") {
        putJsonObject("client") {
            put("clientName", "VISIONOS")
            put("clientVersion", PLAYER_CLIENT_VERSION)
            put("deviceMake", "Apple")
            put("deviceModel", "RealityDevice17,1")
            put("osName", "visionOS")
            put("osVersion", "26.5.23O471")
            put("userAgent", PLAYER_AGENT)
            put("hl", "en")
            if (visitor.isNotEmpty()) put("visitorData", visitor)
        }
    }
    put("videoId", videoId)
    put("contentCheckOk", true)
    put("racyCheckOk", true)
}.toString()

/** True when YouTube answered with a sign-in check. */
fun asksToSignIn(data: JsonObject): Boolean = data["playabilityStatus"].obj?.get("status").text() == "LOGIN_REQUIRED"

/** The visitor ID YouTube gave with an answer, or "". */
fun visitorFrom(data: JsonObject): String = data["responseContext"].obj?.get("visitorData").text()

/** A video's own page, which carries the same answer as the service. */
fun watchPage(videoId: String): String = "https://www.youtube.com/watch?v=$videoId&hl=en"

/** The player's answer inside a video's page; null when the page has none. */
fun playerFromPage(html: String): JsonObject? {
    val mark = html.indexOf(PAGE_ANSWER).takeIf { it >= 0 } ?: return null
    val start = mark + PAGE_ANSWER.length - 1
    val end = jsonEnd(html, start).takeIf { it > start } ?: return null
    return runCatching { STRICT_JSON.parseToJsonElement(html.substring(start, end)) }.getOrNull() as? JsonObject
}

private const val PAGE_ANSWER = "ytInitialPlayerResponse = {"

/** Where the JSON object that starts at [start] ends (after its last brace), or -1. */
private fun jsonEnd(text: String, start: Int): Int {
    var depth = 0
    var quoted = false
    var index = start
    while (index < text.length) {
        when (text[index]) {
            '\\' -> if (quoted) index++
            '"' -> quoted = !quoted
            '{' -> if (!quoted) depth++
            '}' -> if (!quoted && --depth == 0) return index + 1
        }
        index++
    }
    return -1
}

/** The service's answer as yt-dlp's details, for [parseInfo]; null when yt-dlp has to read the link instead. */
fun infoFromPlayer(data: JsonObject, videoId: String): JsonObject? {
    if (data["playabilityStatus"].obj?.get("status").text() != "OK") return null
    val video = data["videoDetails"].obj ?: return null
    // A video this client may not play is answered with another one ("not available on this app").
    if (video["videoId"].text() != videoId || video["title"].text().isEmpty()) return null
    if (listOf("isLive", "isUpcoming", "isPostLiveDvr").any { video[it].truthy() }) return null
    val formats = data["streamingData"].obj?.get("adaptiveFormats").array.orEmpty().mapNotNull { it.obj?.let(::playerFormat) }
    if (formats.none { it["height"].integer() != null }) return null
    return buildJsonObject {
        put("id", videoId)
        put("title", video["title"].text())
        put("uploader", video["author"].text())
        put("extractor_key", "Youtube")
        put("webpage_url", "https://www.youtube.com/watch?v=$videoId")
        put("duration", video["lengthSeconds"].text().toDoubleOrNull() ?: 0.0)
        video["thumbnail"].obj?.get("thumbnails")?.let { put("thumbnails", it) }
        put("formats", buildJsonArray { formats.forEach(::add) })
    }
}

/** One of the service's formats as yt-dlp names its parts; null when it is neither video nor audio. */
private fun playerFormat(format: JsonObject): JsonObject? {
    val type = format["mimeType"].text()
    val codec = type.substringAfter("codecs=\"", "").substringBefore('"').substringBefore(',').trim()
    val video = type.startsWith("video/")
    if (codec.isEmpty() || (!video && !type.startsWith("audio/"))) return null
    return buildJsonObject {
        put("vcodec", if (video) codec else "none")
        put("acodec", if (video) "none" else codec)
        format["width"]?.let { put("width", it) }
        format["height"]?.let { put("height", it) }
        val size = format["contentLength"].text().toLongOrNull()
        val seconds = (format["approxDurationMs"].text().toDoubleOrNull() ?: 0.0) / 1000
        if (size != null) put("filesize", size) else put("filesize_approx", (format["bitrate"].number() ?: 0.0) * seconds / 8)
    }
}
