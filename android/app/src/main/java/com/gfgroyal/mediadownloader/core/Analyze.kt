package com.gfgroyal.mediadownloader.core

import kotlin.math.min
import kotlin.math.roundToInt
import kotlinx.serialization.json.JsonObject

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
    /** How many bytes a download of each quality in [heights] takes ([chosenSize]); 0 where the site gives no sizes. */
    val heightSizes: Map<Int, Long> = emptyMap(),
    /** The frames per second each quality in [heights] is downloaded with, where the site tells. */
    val heightRates: Map<Int, Int> = emptyMap(),
    /** The site's sound that each audio format is made from ([audioSources]). */
    val audio: Map<String, AudioSource> = emptyMap(),
    /** How many pictures a post without a video holds; the phone saves them itself. */
    val pictures: Int = 0,
) {
    /** True for a live or scheduled stream. */
    val isLive: Boolean get() = liveStatus == "is_live" || liveStatus == "is_upcoming"
}

/** Sites whose videos the app reads whole: their pages hold nothing better, and Spotify's hold no video. */
val READ_WHOLE = setOf("youtube", "spotify")
// Failures that a page opened in the Browser can get past, unlike a full phone or missing tools.
private val BROWSER_MAY_HELP = setOf("unsupported", "no_formats", "extractor_broken", "refused", "bot_check", "auth_required",
    "limited_or_private", "format", "reload", "unknown")
// What Best expects at least of a site the app doesn't know, whose link often gives only a small fallback file.
private const val BEST_AT_LEAST = 720

/** Whether a link's page may play what the link couldn't be read for ([failure] is the category's key). */
fun browserMayHelp(site: String, failure: String): Boolean = site !in READ_WHOLE && failure in BROWSER_MAY_HELP

/**
 * Whether the page at [url] may hold a better video than reading its link gave: less than Settings asks for
 * ([limit]). Of a site the app doesn't know, Best (0) expects 720p, and a file of unknown quality may be a
 * small stand-in for what the page plays.
 */
fun browserMayHaveBetter(url: String, site: String, read: Analysis, limit: Int): Boolean {
    if (site in READ_WHOLE || read.kind != "video" || read.pictures > 0) return false
    val known = siteByKey(site) != null
    if (read.heights.isEmpty()) return !known && streamKind(url) == null // a link to the file itself has no page
    return read.heights.first() < if (limit > 0) limit else if (known) 0 else BEST_AT_LEAST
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
    val alone = info["extractor"].text() == "html5" && info["id"].text().endsWith("-1")
    val formats = info["formats"].array.orEmpty().mapNotNull { it.obj }
    val heights = formats.mapNotNull { format ->
        val height = format["height"].integer()
        val width = format["width"].integer()
        // Some sites (PeerTube's) name no codec: like yt-dlp, take a file for video unless it says it has none.
        if (format["vcodec"].text() != "none" && height != null && height > 0) {
            (if (width != null && width > 0) min(height, width) else height).toInt()
        } else null
    }.toSet().sortedDescending()
    val tracks = audioTracks(formats)
    val original = tracks.firstOrNull { it.original }?.code.orEmpty()
    return base.copy(
        title = if (alone) base.title.removeSuffix(" (1)") else base.title,
        heights = heights,
        audioTracks = tracks,
        language = info["language"].text().ifEmpty { original },
        artist = info["artist"].text().ifEmpty { info["creator"].text() },
        track = info["track"].text(),
        album = info["album"].text(),
        subtitleLangs = info["subtitles"].obj?.keys.orEmpty().filter { it != "live_chat" }.sorted(),
        autoSubtitleLangs = info["automatic_captions"].obj?.keys.orEmpty().sorted(),
        sizeEstimate = estimateSize(formats, options),
        heightSizes = heights.associateWith { chosenSize(formats, it, options.codecProfile) },
        heightRates = heights.associateWith { frameRate(formats, it, options.codecProfile) }.filterValues { it > 0 },
        audio = audioSources(formats, base.duration),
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

/** One listed video as an Entry ([position] is its place when yt-dlp doesn't number it); null when nothing tells it from the others. */
fun entryFrom(entry: JsonObject, position: Int): Entry? {
    val id = entryId(entry).ifEmpty { return null }
    val url = entry["url"].text().ifEmpty { entry["webpage_url"].text() }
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

/** Estimate the chosen download size from the available formats. */
fun estimateSize(formats: List<JsonObject>, options: DownloadOptions): Long {
    if (options.kind == "video") {
        return chosenSize(formats, options.maxHeight.takeIf { it != 0 } ?: 100_000, options.codecProfile)
    }
    fun size(format: JsonObject): Long =
        (format["filesize"].number()?.takeIf { it != 0.0 } ?: format["filesize_approx"].number() ?: 0.0).toLong()
    return formats.filter { it["vcodec"].text() == "none" && it["acodec"].text() !in setOf("", "none") }
        .maxOfOrNull(::size) ?: 0L
}

/** The order each choice of video format takes a quality's streams in ([SORT_PROFILES]). */
private val CODEC_ORDER = mapOf(
    "balanced" to listOf("avc", "h264", "hev", "hvc", "h265", "vp9", "vp09", "av01"),
    "compatible" to listOf("avc", "h264", "hev", "hvc", "h265", "vp9", "vp09", "av01"),
    "best" to listOf("av01", "vp9.2", "vp09.02", "hev", "hvc", "h265", "vp9", "vp09", "avc", "h264"),
)

/**
 * How many bytes a download of the [height] quality takes, by the rule the download itself follows
 * ([formatSelector], [formatSort]): rank all fitting video, including files with audio. Prefer
 * picture-only streams at the same resolution and add the audio size when the chosen video needs it.
 */
fun chosenSize(formats: List<JsonObject>, height: Int, profile: String = "balanced"): Long {
    val (video, sound) = chosenStreams(formats, height, profile) ?: return 0
    if (!silent(video)) return sizeOf(video)
    return sizeOf(video).let { if (it == 0L) 0 else it + (sound?.let(::sizeOf) ?: 0) }
}

/** The frames per second of a download of the [height] quality; 0 where the site doesn't tell. */
fun frameRate(formats: List<JsonObject>, height: Int, profile: String = "balanced"): Int =
    chosenStreams(formats, height, profile)?.first?.get("fps").number()?.roundToInt() ?: 0

private fun sizeOf(format: JsonObject): Long = (format["filesize"].number()?.takeIf { it != 0.0 } ?: format["filesize_approx"].number() ?: 0.0).toLong()

private fun silent(format: JsonObject): Boolean = format["acodec"].text() == "none"

private fun soundOnly(format: JsonObject): Boolean = format["vcodec"].text() == "none" && format["acodec"].text() !in setOf("", "none")

/** The video a download of the [height] quality takes, and the sound that joins one without its own. */
private fun chosenStreams(formats: List<JsonObject>, height: Int, profile: String): Pair<JsonObject, JsonObject?>? {
    val order = CODEC_ORDER.getValue(profile)
    fun pieces(format: JsonObject): Boolean = format["protocol"].text().startsWith("m3u8")
    fun shorter(format: JsonObject): Long = listOfNotNull(format["height"].integer(), format["width"].integer()?.takeIf { it > 0 }).minOrNull() ?: 0
    fun codec(format: JsonObject): Int = order.indexOfFirst { format["vcodec"].text().startsWith(it) }.let { if (it < 0) order.size else it }
    val sound = formats.filter(::soundOnly)
        .minWithOrNull(compareBy<JsonObject> { "drc" in it["format_id"].text() }.thenBy(::pieces)
            .thenBy { !it["acodec"].text().startsWith("mp4a") }.thenByDescending(::sizeOf))
    val fitting = formats.filter { it["vcodec"].text() != "none" && shorter(it) in 1..height }
    val candidates = if (sound == null) fitting.filterNot(::silent).ifEmpty { fitting } else fitting
    val video = candidates.minWithOrNull(
        compareByDescending(::shorter).thenByDescending(::silent).thenBy(::pieces).thenBy(::codec)
            .thenByDescending { it["fps"].number() ?: 0.0 }.thenByDescending(::sizeOf)) ?: return null
    return video to sound
}

/**
 * The site's sound an audio download starts from: its bitrate in [kbps] (0 where the site doesn't tell), and
 * whether it is [kept] as it is, which leaves the file [size] bytes, rather than converted.
 */
data class AudioSource(val kbps: Int, val kept: Boolean = false, val size: Long = 0)

// The codecs yt-dlp copies into each format instead of converting them.
private val KEPT_CODECS = mapOf("mp3" to listOf("mp3"), "m4a" to listOf("mp4a", "aac"), "opus" to listOf("opus"))

/** Which of the site's sound each audio format is made from, by the rule the download follows ([formatSelector]). */
fun audioSources(formats: List<JsonObject>, seconds: Double): Map<String, AudioSource> {
    fun kbps(format: JsonObject): Double = format["abr"].number()?.takeIf { it > 0 } ?: format["tbr"].number()?.takeIf { soundOnly(format) } ?: 0.0
    val sounds = formats.filter(::soundOnly).sortedWith(compareByDescending<JsonObject> { it["language_preference"].number() ?: -1.0 }
        .thenByDescending(::kbps).thenByDescending { it["asr"].number() ?: 0.0 })
    val full = sounds.filter { "drc" !in it["format_id"].text() }
    val combined = formats.filter { it["vcodec"].text() != "none" && !silent(it) }.maxByOrNull(::kbps)
    return listOf("mp3", "m4a", "opus", "flac").mapNotNull { name ->
        val codecs = KEPT_CODECS[name].orEmpty()
        fun fits(format: JsonObject) = codecs.any { format["acodec"].text().startsWith(it) }
        val source = full.firstOrNull(::fits) ?: sounds.firstOrNull(::fits) ?: full.firstOrNull() ?: sounds.firstOrNull() ?: combined
            ?: return@mapNotNull null
        val rate = kbps(source).roundToInt()
        val kept = fits(source)
        val size = if (kept && soundOnly(source)) sizeOf(source).takeIf { it > 0 } ?: audioSize(seconds, rate) else 0
        name to AudioSource(rate, kept, size)
    }.toMap()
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
