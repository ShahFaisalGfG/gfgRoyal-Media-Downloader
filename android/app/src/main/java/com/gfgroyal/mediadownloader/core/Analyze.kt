package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import kotlin.math.min

/*
 * A link's details before downloading (`gfgmd/core/analyze.py`): title, qualities, subtitles, audio
 * languages, chapters, and a playlist's entries, read from yt-dlp's --dump-single-json output.
 */

/** One video in a playlist or channel; [named] is false when the list gave no title, so it is a guess. */
data class Entry(
    val id: String, val title: String, val index: Int, val duration: Double = 0.0, val url: String = "",
    val liveStatus: String = "", val availability: String = "", val thumbnail: String = "", val named: Boolean = true,
)

/** One chapter of a video, as its creator marked it. */
data class Chapter(val title: String, val start: Double, val end: Double)

/** One audio language a video offers; sites such as YouTube add dubbed tracks to the original. */
data class AudioTrack(val code: String, val label: String, val original: Boolean = false)

/** What a link holds: kind is "video" or "playlist". */
data class Analysis(
    val kind: String,
    val title: String,
    val extractor: String,
    val webpageUrl: String,
    val uploader: String = "",
    val thumbnail: String = "",
    val duration: Double = 0.0,
    val liveStatus: String = "",
    val releaseTimestamp: Double = 0.0,
    val heights: List<Int> = emptyList(),
    val subtitleLangs: List<String> = emptyList(),
    val autoSubtitleLangs: List<String> = emptyList(),
    val language: String = "",
    val audioTracks: List<AudioTrack> = emptyList(),
    val artist: String = "",
    val track: String = "",
    val album: String = "",
    val entries: List<Entry> = emptyList(),
    val chapters: List<Chapter> = emptyList(),
    /** False when entries are themselves lists (a channel's tabs), which can't be picked one by one. */
    val selectable: Boolean = true,
    val sizeEstimate: Long = 0,
    /**
     * How many bytes each quality in [heights] takes, for the link sheet's list of qualities: the size of
     * the very streams a download of it takes ([chosenSize]); 0 where the site gives no sizes. Not in the
     * desktop's Analysis, which shows one estimate for the chosen quality.
     */
    val heightSizes: Map<Int, Long> = emptyMap(),
    /** How many pictures a post without a video holds; the phone saves them itself. */
    val pictures: Int = 0,
) {
    /** True for a live or scheduled stream. */
    val isLive: Boolean get() = liveStatus == "is_live" || liveStatus == "is_upcoming"
}

/** Turn yt-dlp's JSON into an Analysis. */
fun parseInfo(info: JsonObject, options: DownloadOptions = DownloadOptions()): Analysis {
    val playlist = info["_type"].text() in setOf("playlist", "multi_video") || "entries" in info
    val base = Analysis(
        kind = if (playlist) "playlist" else "video",
        title = info["title"].text().ifEmpty { info["id"].text() }.ifEmpty { "Untitled" },
        extractor = info["extractor_key"].text().ifEmpty { info["extractor"].text() },
        webpageUrl = info["webpage_url"].text().ifEmpty { info["original_url"].text() },
        uploader = info["uploader"].text().ifEmpty { info["channel"].text() }.ifEmpty { info["playlist_uploader"].text() },
        thumbnail = pickThumbnail(info),
        duration = info["duration"].number() ?: 0.0,
        liveStatus = info["live_status"].text(),
        releaseTimestamp = info["release_timestamp"].number() ?: 0.0,
    )
    if (playlist) {
        val entries = info["entries"].array.orEmpty().mapNotNull { it.obj }
        return base.copy(
            selectable = entries.none(::isContainer),
            entries = entries.mapIndexedNotNull { position, data -> entryFrom(data, position + 1) },
        )
    }
    val formats = info["formats"].array.orEmpty().mapNotNull { it.obj }
    val heights = formats.mapNotNull { format ->
        val height = format["height"].integer()
        val width = format["width"].integer()
        if (format["vcodec"].text() !in setOf("", "none") && height != null && height > 0) {
            (if (width != null && width > 0) min(height, width) else height).toInt()
        } else null
    }.toSet().sortedDescending()
    val tracks = audioTracks(formats)
    val original = tracks.firstOrNull { it.original }?.code.orEmpty()
    return base.copy(
        heights = heights,
        audioTracks = tracks,
        language = info["language"].text().ifEmpty { original },
        artist = info["artist"].text().ifEmpty { info["creator"].text() },
        track = info["track"].text(),
        album = info["album"].text(),
        subtitleLangs = info["subtitles"].obj?.keys.orEmpty().filter { it != "live_chat" }.sorted(),
        autoSubtitleLangs = info["automatic_captions"].obj?.keys.orEmpty().sorted(),
        sizeEstimate = estimateSize(formats, options),
        heightSizes = heights.associateWith { chosenSize(formats, it) },
        pictures = info[PICTURES].array.orEmpty().size,
        chapters = chaptersOf(info),
    )
}

/** Where a post's picture addresses are kept among its details; not one of yt-dlp's own fields. */
const val PICTURES = "gfgmd_pictures"

/** The video's chapters in order; ones without a title or a time are left out. */
fun chaptersOf(info: JsonObject): List<Chapter> = info["chapters"].array.orEmpty().mapNotNull { element ->
    val item = element.obj ?: return@mapNotNull null
    val start = item["start_time"].number()
    val end = item["end_time"].number()
    val title = item["title"].text().trim()
    if (title.isNotEmpty() && start != null && end != null && end > start) Chapter(title, start, end) else null
}

/** One listed video as an Entry ([position] is its place when yt-dlp doesn't number it); null without an ID. */
fun entryFrom(entry: JsonObject, position: Int): Entry? {
    if (!entry["id"].truthy()) return null
    val url = entry["url"].text().ifEmpty { entry["webpage_url"].text() }
    val id = entry["id"].text()
    return Entry(
        id = id,
        title = entry["title"].text().ifEmpty { titleFromUrl(url) }.ifEmpty { id },
        index = entry["playlist_index"].integer()?.toInt()?.takeIf { it != 0 } ?: position,
        duration = entry["duration"].number() ?: 0.0,
        url = url,
        liveStatus = entry["live_status"].text(),
        availability = entry["availability"].text(),
        thumbnail = pickThumbnail(entry),
        named = entry["title"].truthy(),
    )
}

// yt-dlp ranks the original audio track of a YouTube video at this language preference or higher.
private const val ORIGINAL_PREFERENCE = 10

/** The audio languages among the formats, original first; empty when there is only one. */
fun audioTracks(formats: List<JsonObject>): List<AudioTrack> {
    val found = linkedMapOf<String, AudioTrack>()
    for (format in formats) {
        val code = format["language"].text()
        // Only audio-only formats are tracks; a combined format also carries a language but isn't a dub.
        if (code.isEmpty() || format["acodec"].text() in setOf("", "none") || format["vcodec"].text() != "none") continue
        val note = format["format_note"].text()
        val preference = format["language_preference"].integer()
        val original = "original" in note.lowercase() || (preference != null && preference >= ORIGINAL_PREFERENCE)
        val label = note.substringBefore(',').replace("original", "").replace("(default)", "").trim().ifEmpty { code }
        val known = found[code]
        if (known == null || (original && !known.original)) found[code] = AudioTrack(code, label, original)
    }
    if (found.size < 2) return emptyList()
    return found.values.sortedWith(compareBy<AudioTrack>({ !it.original }, { it.label.lowercase() }))
}

/** Roughly how many bytes the chosen quality takes: the best fitting video plus the best audio. */
fun estimateSize(formats: List<JsonObject>, options: DownloadOptions): Long {
    fun size(format: JsonObject): Long =
        (format["filesize"].number()?.takeIf { it != 0.0 } ?: format["filesize_approx"].number() ?: 0.0).toLong()
    fun shorter(format: JsonObject): Long {
        val height = format["height"].integer()!!
        val width = format["width"].integer()?.takeIf { it != 0L } ?: height
        return min(height, width)
    }
    val bestAudio = formats.filter { it["vcodec"].text() == "none" && it["acodec"].text() !in setOf("", "none") }
        .maxOfOrNull(::size) ?: 0L
    if (options.kind == "audio") return bestAudio
    val cap = if (options.maxHeight != 0) options.maxHeight.toLong() else 100_000L
    val fitting = formats.filter { it["vcodec"].text() !in setOf("", "none") && it["height"].integer() != null }
        .filter { shorter(it) <= cap }
    if (fitting.isEmpty()) return bestAudio
    val bestHeight = fitting.maxOf(::shorter)
    return (fitting.filter { shorter(it) == bestHeight }.maxOfOrNull(::size) ?: 0L) + bestAudio
}

// The order a download picks a quality's video in (the "balanced" profile): what every phone plays first.
private val VIDEO_ORDER = listOf("avc", "h264", "hev", "hvc", "h265", "vp9", "vp09", "av01")

/**
 * How many bytes a download of the [height] quality takes, by the rule the download itself follows
 * ([formatSelector], [formatSort]): the best picture-only stream up to that height with the sound that goes
 * with it, or, where a site has none, the best file that holds both. Among equals a plain file comes
 * before pieces, then H.264, the smoothest, and the largest.
 */
fun chosenSize(formats: List<JsonObject>, height: Int): Long {
    fun size(format: JsonObject): Long = (format["filesize"].number()?.takeIf { it != 0.0 } ?: format["filesize_approx"].number() ?: 0.0).toLong()
    fun pieces(format: JsonObject): Boolean = format["protocol"].text().startsWith("m3u8")
    fun shorter(format: JsonObject): Long = listOfNotNull(format["height"].integer(), format["width"].integer()?.takeIf { it > 0 }).minOrNull() ?: 0
    fun silent(format: JsonObject): Boolean = format["acodec"].text() == "none"
    fun codec(format: JsonObject): Int = VIDEO_ORDER.indexOfFirst { format["vcodec"].text().startsWith(it) }.let { if (it < 0) VIDEO_ORDER.size else it }
    val fitting = formats.filter { it["vcodec"].text() !in setOf("", "none") && shorter(it) in 1..height }
    val video = fitting.filter(::silent).ifEmpty { fitting }.minWithOrNull(
        compareByDescending(::shorter).thenBy(::pieces).thenBy(::codec).thenByDescending { it["fps"].number() ?: 0.0 }.thenByDescending(::size)) ?: return 0
    if (!silent(video)) return size(video)
    val sound = formats.filter { it["vcodec"].text() == "none" && it["acodec"].text() !in setOf("", "none") && !it["format_id"].text().endsWith("-drc") }
        .minWithOrNull(compareBy(::pieces).thenBy { !it["acodec"].text().startsWith("mp4a") }.thenByDescending(::size))
    return size(video).let { if (it == 0L) 0 else it + (sound?.let(::size) ?: 0) }
}

/**
 * Roughly how many bytes [seconds] of audio take once converted at [kbps]; 0 when the length is unknown.
 * Lossless and original audio have no fixed rate, so their size can't be told ahead.
 */
fun audioSize(seconds: Double, kbps: Int): Long = if (seconds > 0 && kbps > 0) (seconds * kbps * 1000 / 8).toLong() else 0

/** A --playlist-items value for the chosen positions: [1, 2, 3, 5] -> "1:3,5". */
fun itemsSpec(indices: Iterable<Int>): String {
    val ordered = indices.filter { it > 0 }.toSortedSet()
    val parts = mutableListOf<String>()
    var start: Int? = null
    var previous: Int? = null
    for (index in ordered) {
        if (start == null) {
            start = index; previous = index
        } else if (index == previous!! + 1) {
            previous = index
        } else {
            parts.add(if (start != previous) "$start:$previous" else "$start")
            start = index; previous = index
        }
    }
    if (start != null) parts.add(if (start != previous) "$start:$previous" else "$start")
    return parts.joinToString(",")
}
