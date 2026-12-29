package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.addJsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

/*
 * One YouTube video's qualities and sizes in one request. yt-dlp starts Python, loads the watch page and
 * the player, and solves YouTube's challenge to get links it can download, which takes many seconds; the
 * link sheet only lists qualities, which YouTube's player service answers outright. It is asked as the
 * client yt-dlp itself uses where it can't run JavaScript. A first request often gets a sign-in check and
 * a visitor ID; the ID goes with the next request, as a browser would send it. Anything but a plain answer
 * (a live stream, a private video) is left to yt-dlp, which starts as soon as YouTube turns a request away.
 * When the answer has the streams' addresses, the download starts from it without reading the video again.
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
        put("extractor", "youtube")
        put("channel_id", video["channelId"].text())
        put("description", video["shortDescription"].text())
        putAll(songFrom(video["shortDescription"].text()))
        put("subtitles", captions(data, automatic = false))
        put("automatic_captions", captions(data, automatic = true))
        video["thumbnail"].obj?.get("thumbnails")?.let { put("thumbnails", it) }
        put("formats", buildJsonArray { formats.forEach(::add) })
    }
}

/**
 * True when every stream in [info] has an address a download can start from. YouTube slows an address with
 * an "n" value to a crawl until its player's code has worked that value out, which is left to yt-dlp.
 */
fun hasAddresses(info: JsonObject): Boolean = info["formats"].array.orEmpty().map { it.obj?.get("url").text() }.let { urls ->
    urls.isNotEmpty() && urls.all { it.isNotEmpty() && !UNSOLVED.containsMatchIn(it) }
}

private val UNSOLVED = Regex("[?&]n=")

private val SONG = Regex("Provided to YouTube by [^\\n]+\\n+([^\u00b7\\n]+)\u00b7([^\\n]+)\\n+([^\\n]+)")

/** The song's own title, artist, and album, which YouTube writes into the description of a label's upload. */
private fun songFrom(description: String): JsonObject {
    val (track, artist, album) = SONG.find(description)?.destructured ?: return JsonObject(emptyMap())
    return buildJsonObject {
        put("track", track.trim())
        put("artist", artist.split('\u00b7').joinToString(", ") { it.trim() })
        put("album", album.trim())
    }
}

/** The video's captions by language, as yt-dlp lists them; those that need more than their address are left out. */
private fun captions(data: JsonObject, automatic: Boolean): JsonObject = buildJsonObject {
    data["captions"].obj?.get("playerCaptionsTracklistRenderer").obj?.get("captionTracks").array.orEmpty().mapNotNull { it.obj }
        .filter { (it["kind"].text() == "asr") == automatic && it["baseUrl"].text().startsWith("https://") && "exp=xpe" !in it["baseUrl"].text() }
        .groupBy { it["languageCode"].text() }.forEach { (language, tracks) ->
            put(language, buildJsonArray {
                tracks.forEach { track -> addJsonObject { put("url", "${track["baseUrl"].text()}&fmt=vtt"); put("ext", "vtt") } }
            })
        }
}

private fun kotlinx.serialization.json.JsonObjectBuilder.putAll(values: JsonObject) = values.forEach { (key, value) -> put(key, value) }

/** One of the service's formats as yt-dlp names its parts; null when it is neither video nor audio. */
private fun playerFormat(format: JsonObject): JsonObject? {
    val type = format["mimeType"].text()
    val codec = type.substringAfter("codecs=\"", "").substringBefore('"').substringBefore(',').trim()
    val video = type.startsWith("video/")
    if (codec.isEmpty() || (!video && !type.startsWith("audio/"))) return null
    return buildJsonObject {
        val track = format["audioTrack"].obj
        val language = track?.get("id").text().substringBefore('.')
        put("format_id", listOf(format["itag"].text(), if (format["isDrc"].truthy()) "drc" else "", language).filter { it.isNotEmpty() }.joinToString("-"))
        format["url"]?.let { put("url", it) }
        put("protocol", "https")
        put("ext", if (type.substringBefore(';').endsWith("/webm")) "webm" else if (video) "mp4" else "m4a")
        format["fps"]?.let { put("fps", it) }
        put("tbr", (format["averageBitrate"].number() ?: format["bitrate"].number() ?: 0.0) / 1000)
        if (language.isNotEmpty()) {
            put("language", language)
            put("language_preference", if (track?.get("audioIsDefault").truthy()) 10 else -1)
            put("format_note", track?.get("displayName").text())
        }
        put("vcodec", if (video) codec else "none")
        put("acodec", if (video) "none" else codec)
        format["width"]?.let { put("width", it) }
        format["height"]?.let { put("height", it) }
        val size = format["contentLength"].text().toLongOrNull()
        val seconds = (format["approxDurationMs"].text().toDoubleOrNull() ?: 0.0) / 1000
        if (size != null) put("filesize", size) else put("filesize_approx", (format["bitrate"].number() ?: 0.0) * seconds / 8)
    }
}
