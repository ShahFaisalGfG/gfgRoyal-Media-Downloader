package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.net.URI

/*
 * The lists of streams a video site serves beside its videos, read as yt-dlp's formats. Sites whose posts
 * yt-dlp can't read without an account (Reddit, Vimeo) still serve these to everyone.
 */

private val REPRESENTATION = Regex("<Representation\\b([^>]*)>(.*?)</Representation>", RegexOption.DOT_MATCHES_ALL)
private val ATTRIBUTE = Regex("([\\w:]+)=\"([^\"]*)\"")
private val BASE_URL = Regex("<BaseURL[^>]*>([^<]+)</BaseURL>")
private val LENGTH = Regex("mediaPresentationDuration=\"PT(?:(\\d+)H)?(?:(\\d+)M)?(?:([\\d.]+)S)?\"")
// NAME="value, with commas" or NAME=value
private val TAG_VALUE = Regex("([A-Z0-9-]+)=(?:\"([^\"]*)\"|([^,]*))")

/** The length a DASH list gives its video, in seconds; 0 when it doesn't say. */
fun mpdSeconds(mpd: String): Double {
    val (hours, minutes, seconds) = LENGTH.find(mpd)?.destructured ?: return 0.0
    return (hours.toDoubleOrNull() ?: 0.0) * 3600 + (minutes.toDoubleOrNull() ?: 0.0) * 60 + (seconds.toDoubleOrNull() ?: 0.0)
}

/** The streams of a DASH list read from [address], each a file of its own: video without sound, and sound. */
fun mpdFormats(mpd: String, address: String): List<JsonObject> {
    val seconds = mpdSeconds(mpd)
    return REPRESENTATION.findAll(mpd).mapNotNull { match ->
        val has = ATTRIBUTE.findAll(match.groupValues[1]).associate { it.groupValues[1] to it.groupValues[2] }
        val file = BASE_URL.find(match.groupValues[2])?.groupValues?.get(1)?.trim()?.replace("&amp;", "&") ?: return@mapNotNull null
        val height = has["height"]?.toLongOrNull()
        val rate = has["bandwidth"]?.toDoubleOrNull() ?: 0.0
        val codec = has["codecs"].orEmpty()
        format(has["id"] ?: file, join(address, file) ?: return@mapNotNull null, "https", if (height != null) "mp4" else "m4a") {
            put("vcodec", if (height != null) codec.ifEmpty { "avc1" } else "none")
            put("acodec", if (height != null) "none" else codec.ifEmpty { "mp4a" })
            has["width"]?.toLongOrNull()?.let { put("width", it) }
            height?.let { put("height", it) }
            has["frameRate"]?.toDoubleOrNull()?.let { put("fps", it) }
            put("tbr", rate / 1000)
            if (rate > 0 && seconds > 0) put("filesize_approx", rate * seconds / 8)
        }
    }.toList()
}

/** The streams of an HLS master list read from [address]; [seconds] is the video's length, for their sizes. */
fun hlsFormats(master: String, address: String, seconds: Double): List<JsonObject> {
    val lines = master.lines().map { it.trim() }.filter { it.isNotEmpty() }
    val sound = lines.filter { it.startsWith("#EXT-X-MEDIA:") }.map(::tagValues)
        .filter { it["TYPE"] == "AUDIO" && !it["URI"].isNullOrEmpty() }
    val formats = sound.mapNotNull { track ->
        val url = join(address, track.getValue("URI")) ?: return@mapNotNull null
        format("hls-${track["GROUP-ID"].orEmpty()}", url, "m3u8_native", "mp4") {
            put("vcodec", "none")
            put("acodec", "mp4a")
            track["LANGUAGE"]?.let { put("language", it) }
        }
    }.toMutableList()
    lines.zipWithNext { line, next -> if (line.startsWith("#EXT-X-STREAM-INF:") && !next.startsWith("#")) line to next else null }
        .filterNotNull().forEach { (line, next) ->
            val has = tagValues(line)
            val (width, height) = has["RESOLUTION"].orEmpty().split('x').mapNotNull { it.toLongOrNull() }.takeIf { it.size == 2 } ?: return@forEach
            val url = join(address, next) ?: return@forEach
            val rate = (has["AVERAGE-BANDWIDTH"] ?: has["BANDWIDTH"])?.toDoubleOrNull() ?: 0.0
            val codecs = has["CODECS"].orEmpty().split(',').map { it.trim() }
            formats += format("hls-${height}p-${(rate / 1000).toInt()}", url, "m3u8_native", "mp4") {
                put("vcodec", codecs.firstOrNull { !it.startsWith("mp4a") && it != "opus" }?.ifEmpty { null } ?: "avc1")
                // Sound listed on its own is left out of the picture's stream.
                put("acodec", if (sound.any { it["GROUP-ID"] == has["AUDIO"] }) "none" else codecs.firstOrNull { it.startsWith("mp4a") } ?: "mp4a")
                put("width", width)
                put("height", height)
                has["FRAME-RATE"]?.toDoubleOrNull()?.let { put("fps", it) }
                put("tbr", rate / 1000)
                if (rate > 0 && seconds > 0) put("filesize_approx", rate * seconds / 8)
            }
        }
    return formats
}

private fun tagValues(line: String): Map<String, String> = TAG_VALUE.findAll(line.substringAfter(':'))
    .associate { it.groupValues[1] to it.groupValues[2].ifEmpty { it.groupValues[3] } }

private fun format(id: String, url: String, protocol: String, ext: String, fill: JsonObjectBuilder.() -> Unit): JsonObject = buildJsonObject {
    put("format_id", id)
    put("url", url)
    put("protocol", protocol)
    put("ext", ext)
    fill()
}

/** [link] as a page at [address] means it; null when it isn't a web address. */
private fun join(address: String, link: String): String? = runCatching { URI(address).resolve(link).toString() }.getOrNull()?.takeIf { it.startsWith("https://") }
