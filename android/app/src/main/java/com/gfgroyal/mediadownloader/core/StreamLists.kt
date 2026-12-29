package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.w3c.dom.Element
import org.xml.sax.InputSource
import org.xml.sax.SAXException
import java.io.IOException
import java.io.StringReader
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.math.ceil

/*
 * The lists of streams a video site serves beside its videos, read as yt-dlp's formats
 * (`gfgmd/core/stream_lists.py`). Sites whose posts yt-dlp can't read without an account (Reddit, Vimeo)
 * still serve these to everyone, and the players of other sites ask for them in the Browser (see PageMedia.kt).
 */

private val LENGTH = Regex("mediaPresentationDuration=\"PT(?:(\\d+)H)?(?:(\\d+)M)?(?:([\\d.]+)S)?\"")
/** $Number$, $Number%05d$, $Time$, $RepresentationID$, $Bandwidth$, and $$ in a DASH address. */
private val PLACEHOLDER = Regex("\\$(?:(RepresentationID|Number|Time|Bandwidth)(?:%0(\\d+)d)?)?\\$")
/** A list that asks for more pieces than this (a day in two-second pieces) is refused rather than built. */
private const val MAX_PIECES = 50_000
// NAME="value, with commas" or NAME=value
private val TAG_VALUE = Regex("([A-Z0-9-]+)=(?:\"([^\"]*)\"|([^,]*))")

/** The length a DASH list gives its video, in seconds; 0 when it doesn't say. */
fun mpdSeconds(mpd: String): Double {
    val (hours, minutes, seconds) = LENGTH.find(mpd)?.destructured ?: return 0.0
    return numberIn(hours) * 3600 + numberIn(minutes) * 60 + numberIn(seconds)
}

/**
 * The streams of a DASH list read from [address]: video without sound, and sound. Each is a file of its
 * own, or comes in pieces that the list names or numbers.
 */
fun mpdFormats(mpd: String, address: String): List<JsonObject> {
    if ("<!DOCTYPE" in mpd) return emptyList() // no player's list has one, and its entities could grow without end
    val root = try {
        DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(InputSource(StringReader(mpd.removePrefix("\uFEFF")))).documentElement
    } catch (error: SAXException) {
        return emptyList()
    } catch (error: IOException) {
        return emptyList()
    }
    val seconds = mpdSeconds(mpd)
    val formats = LinkedHashMap<String, JsonObject>()
    for (period in root.named("Period")) for (group in period.named("AdaptationSet")) for (stream in group.named("Representation")) {
        val format = mpdStream(listOf(root, period, group, stream), address, seconds) ?: continue
        val id = format["format_id"].text()
        val known = formats[id]
        val pieces = known?.get("fragments").array
        val more = format["fragments"].array
        when {
            known == null -> formats[id] = format
            // The same stream goes on in the next period.
            pieces != null && more != null -> formats[id] = JsonObject(known + ("fragments" to JsonArray(pieces + more)))
        }
    }
    return formats.values.toList()
}

/**
 * One stream of a DASH list, given with the elements around it; null when it holds no video or sound, or
 * can't be downloaded.
 */
private fun mpdStream(path: List<Element>, address: String, seconds: Double): JsonObject? {
    val (group, stream) = path.takeLast(2)
    val has = group.values + stream.values
    val holds = has["contentType"] ?: has["mimeType"].orEmpty()
    if (listOf("text", "image", "application").any(holds::startsWith)) return null
    val base = path.mapNotNull { it.named("BaseURL").firstOrNull() }.fold(address) { from, named -> urlJoin(from, named.textContent.trim()) }
    val id = has["id"].orEmpty()
    val height = numberIn(has["height"]).toLong()
    val codec = has["codecs"].orEmpty()
    val pieces = mpdPieces(path, address, base, seconds, mapOf("RepresentationID" to id, "Bandwidth" to has["bandwidth"].orEmpty()))
    val file = if (pieces.isEmpty() && stream.named("BaseURL").isNotEmpty()) join(address, base) else null
    if (pieces.isEmpty() && file == null) return null
    return format(id.ifEmpty { base.substringAfterLast('/') }, file ?: address, if (file == null) "http_dash_segments" else "https",
        if (height > 0) "mp4" else "m4a") {
        if (file == null) put("fragments", JsonArray(pieces.map { url -> buildJsonObject { put("url", url) } }))
        put("vcodec", if (height > 0) codec.ifEmpty { "avc1" } else "none")
        put("acodec", if (height > 0) "none" else codec.ifEmpty { "mp4a" })
        if (height > 0) {
            put("height", height)
            numberIn(has["width"]).toLong().takeIf { it > 0 }?.let { put("width", it) }
            numberIn(has["frameRate"]).takeIf { it > 0 }?.let { put("fps", it) }
        } else {
            has["lang"]?.takeIf { it.isNotEmpty() }?.let { put("language", it) }
        }
        rate(numberIn(has["bandwidth"]), seconds)
    }
}

/** The addresses of a stream's pieces in order, its opening one first; empty when it doesn't come in pieces. */
private fun mpdPieces(path: List<Element>, address: String, base: String, seconds: Double, values: Map<String, String>): List<String> {
    val name = listOf("SegmentTemplate", "SegmentList").firstOrNull { name -> path.any { it.named(name).isNotEmpty() } } ?: return emptyList()
    // The attributes of the outer elements apply until an inner one changes them.
    val found = path.flatMap { it.named(name) }
    val has = found.map { it.values }.reduce { outer, inner -> outer + inner }
    val links = mutableListOf<String>()
    if (name == "SegmentList") {
        links += found.asReversed().firstNotNullOfOrNull { it.named("Initialization").firstOrNull() }?.getAttribute("sourceURL").orEmpty()
        links += found.last().named("SegmentURL").map { it.getAttribute("media") }
    } else {
        links += filled(has["initialization"].orEmpty(), values)
        val media = has["media"].orEmpty()
        if (media.isNotEmpty()) {
            for ((number, moment) in mpdNumbers(found, has, seconds)) {
                links += filled(media, values + mapOf("Number" to "$number", "Time" to "$moment"))
                if (links.size > MAX_PIECES) return emptyList()
            }
        }
    }
    val urls = links.filter { it.isNotEmpty() }.map { join(address, urlJoin(base, it)) ?: return emptyList() }
    return if (urls.size > 1) urls else emptyList()
}

/** Each numbered piece's number and start time, from the list's timeline or its pieces' one length. */
private fun mpdNumbers(found: List<Element>, has: Map<String, String>, seconds: Double): Sequence<Pair<Long, Long>> = sequence {
    val scale = numberIn(has["timescale"]).toLong().takeIf { it > 0 } ?: 1L
    var number = numberIn(has["startNumber"] ?: "1").toLong()
    val end = ceil(seconds * scale).toLong()
    val timeline = found.asReversed().firstNotNullOfOrNull { it.named("SegmentTimeline").firstOrNull() }
    if (timeline == null) {
        val length = numberIn(has["duration"]).toLong()
        if (length > 0) for (index in 0 until ceilDiv(end, length)) yield(number + index to index * length)
        return@sequence
    }
    var moment = 0L
    for (run in timeline.named("S")) {
        val length = numberIn(run.getAttribute("d")).toLong()
        run.getAttribute("t").takeIf { it.isNotEmpty() }?.let { moment = numberIn(it).toLong() }
        if (length <= 0) return@sequence
        var repeats = numberIn(run.getAttribute("r")).toLong()
        if (repeats < 0) repeats = maxOf(ceilDiv(end - moment, length) - 1, 0) // this length repeats to the end
        for (again in 0..repeats) {
            yield(number++ to moment)
            moment += length
        }
    }
}

private fun ceilDiv(whole: Long, part: Long): Long = -Math.floorDiv(-whole, part)

/** A DASH address with its placeholders filled in. */
private fun filled(address: String, values: Map<String, String>): String = PLACEHOLDER.replace(address) { found ->
    val (name, width) = found.destructured
    if (name.isEmpty()) "$" else values[name].orEmpty().padStart(width.toIntOrNull() ?: 0, '0')
}

/** An element's direct children of one name, whatever namespace the list declares. */
private fun Element.named(name: String): List<Element> = (0 until childNodes.length).mapNotNull { childNodes.item(it) as? Element }
    .filter { it.nodeName.substringAfter(':') == name }

private val Element.values: Map<String, String>
    get() = (0 until attributes.length).associate { attributes.item(it).run { nodeName to nodeValue } }

/**
 * The streams of an HLS master list read from [address]; [seconds] is the video's length, for their sizes.
 * [unsized] also takes streams whose resolution the list doesn't give.
 */
fun hlsFormats(master: String, address: String, seconds: Double, unsized: Boolean = false): List<JsonObject> {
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
    val apart = sound.map { it["GROUP-ID"] }.toSet()
    lines.zipWithNext().filter { (line, next) -> line.startsWith("#EXT-X-STREAM-INF:") && !next.startsWith("#") }.forEach { (line, next) ->
        val has = tagValues(line)
        val size = has["RESOLUTION"].orEmpty().split('x', limit = 2).mapNotNull { it.toLongOrNull() }.takeIf { it.size == 2 }
        val url = join(address, next)
        if (url == null || (size == null && !unsized)) return@forEach
        val rate = numberIn(has["AVERAGE-BANDWIDTH"]?.ifEmpty { null } ?: has["BANDWIDTH"])
        val codecs = has["CODECS"].orEmpty().split(',').map { it.trim() }.filter { it.isNotEmpty() }
        val thousands = (rate / 1000).toLong()
        formats += format(if (size != null) "hls-${size[1]}p-$thousands" else "hls-$thousands", url, "m3u8_native", "mp4") {
            put("vcodec", codecs.firstOrNull { !it.startsWith("mp4a") && !it.startsWith("opus") } ?: "avc1")
            // Sound listed on its own is left out of the picture's stream.
            put("acodec", if (has["AUDIO"] in apart) "none" else codecs.firstOrNull { it.startsWith("mp4a") } ?: "mp4a")
            size?.let { (width, height) -> put("width", width); put("height", height) }
            numberIn(has["FRAME-RATE"]).takeIf { it > 0 }?.let { put("fps", it) }
            rate(rate, seconds)
        }
    }
    return formats
}

/** A stream's bitrate, and the size it makes of the video's length. */
private fun JsonObjectBuilder.rate(bits: Double, seconds: Double) {
    if (bits <= 0) return
    put("tbr", bits / 1000)
    if (seconds > 0) put("filesize_approx", bits * seconds / 8)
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

/**
 * [link] as a page at [address] means it; null when that isn't an HTTPS address (or HTTP, in a list that
 * came over HTTP itself).
 */
private fun join(address: String, link: String): String? = urlJoin(address, link)
    .takeIf { it.startsWith("https://") || (it.startsWith("http://") && !address.startsWith("https://")) }

/** The number in an attribute, which a frame rate can give as "30000/1001"; 0 when there is none. */
private fun numberIn(value: String?): Double {
    val whole = value.orEmpty().substringBefore('/').toDoubleOrNull() ?: return 0.0
    val part = if ('/' in value.orEmpty()) value.orEmpty().substringAfter('/').toDoubleOrNull() ?: return 0.0 else 1.0
    return (whole / part).takeIf { it.isFinite() } ?: 0.0
}
