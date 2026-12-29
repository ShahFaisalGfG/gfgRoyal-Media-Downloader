package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.io.File
import java.io.RandomAccessFile
import java.net.URLDecoder

/*
 * Turn yt-dlp's output lines into events, and events into one job's progress snapshot
 * (`gfgmd/core/progress.py`). The command builder asks yt-dlp to print lines that start with the run's
 * marker, a kind, and a JSON object; everything else is a log line, and "ERROR:" and "WARNING:" lines
 * are kept for the error classifier. The desktop's "turn" lines (a finishing step waiting for another
 * download's, to keep the PC responsive) have no counterpart: the phone runs one download at a time.
 */

private val BARE_NA = Regex("(?<=[:\\[,])\\s*NA\\s*(?=[,}\\]])")
private val ITEM_PREFIX = Regex("^\\[(?<extractor>[^\\]]+)] (?<id>[^:\\s]{1,128}): ")
private val PAGE = Regex("Downloading (?:API JSON )?page (\\d+)", RegexOption.IGNORE_CASE)
private val WAIT = Regex("\\[wait] Remaining time until next attempt: (\\d+):(\\d+):(\\d+)")
private val ITEM_OF = Regex("^\\[download] Downloading item (\\d+) of (\\d+)")
private const val ARCHIVED = "has already been recorded in the archive"
private val ARCHIVED_ID = Regex("^\\[download] (?<id>[^\\s:]{1,128}): (?:.+ )?has already been recorded in the archive")
private val LIST_WRITTEN = Regex("^\\[info] Writing playlist metadata as JSON to: (?<path>.+)$")
private const val GOT_ERROR = "[download] Got error:"
/** What the app's yt-dlp step ([STREAMS_STEP]) says about a file it splits: the file's exact size. */
private val SPLIT_FILE = Regex("^\\[GfgmdStreams] (?<id>\\S+): (?<size>\\d+) bytes, in pieces$")
private val PROGRESS_LOG = Regex(
    "^\\[download] (?:Downloading item|Destination:|Downloading playlist)|" +
        "^\\[info] [^:]+: Downloading \\d+ format|^(?:frame=\\s*\\d+|size=\\s*\\S+).*time=",
)
private const val AUDIO_CONVERSION = "ExtractAudio"
private val PP_STAGES = mapOf(
    "Merger" to "Putting the video together",
    "EmbedSubtitle" to "Adding subtitles",
    "EmbedThumbnail" to "Adding the cover",
    "Metadata" to "Adding the title and details",
    "VideoRemuxer" to "Preparing the file",
    "VideoConvertor" to "Preparing the file",
    "SubtitlesConvertor" to "Preparing subtitles",
    "ThumbnailsConvertor" to "Preparing the cover",
    "SponsorBlock" to "Checking for sponsor parts",
    "GfgmdStreams" to "Connecting",
    "ModifyChapters" to "Handling sponsor parts",
)
const val FINISHING = "Finishing up"
const val PHASE_DOWNLOAD = "download"
const val PHASE_POST = "post"
const val PHASE_WAIT = "wait"
/**
 * A size worked out from a bitrate is checked against the pieces that arrived, as lists often give a stream's
 * highest bitrate: from this share of the stream on. It may be off by [MAY_BE_OFF] of what is still to come,
 * so it holds still early on, when the pieces say little, and is right by the end.
 */
private const val CHECKED_FROM = 0.2
private const val MAY_BE_OFF = 0.3
/** Totals under this are yt-dlp's guess from the first small part of a download ("1.0 KB of 1.0 KB"). */
const val FIRST_GUESS_BYTES = 64 * 1024

/** The step a yt-dlp post-processor name stands for, in plain words. */
fun stageOf(postprocessor: String, convertLabel: String = ""): String {
    val name = postprocessor.removePrefix("FFmpeg")
    if (name == AUDIO_CONVERSION) return if (convertLabel.isNotEmpty()) "Converting to $convertLabel" else "Converting the sound"
    return PP_STAGES[name] ?: FINISHING
}

/** One parsed output line: kind is dl, pp, item, parts, file, entry, pl, error, warning, or log. */
data class Event(val kind: String, val data: JsonObject = JsonObject(emptyMap()), val text: String = "", val stream: String = "out") {
    /** The item an error or a file line names ("" when none). */
    val itemId: String get() = data["id"].text()
}

private fun loads(payload: String): JsonElement? =
    runCatching { STRICT_JSON.parseToJsonElement(payload) }.getOrNull()
        ?: runCatching { STRICT_JSON.parseToJsonElement(BARE_NA.replace(payload, "null")) }.getOrNull()

/** Classify one output line; only lines starting with this run's [marker] are the app's own. */
fun parseLine(stream: String, line: String, marker: String = MARKER): Event {
    val text = line.trim()
    if (text.startsWith(marker)) {
        val rest = text.substring(marker.length)
        val kind = rest.substringBefore(' ')
        val value = loads(rest.substringAfter(' ', ""))
        val data = when {
            kind == "parts" -> JsonObject(mapOf("parts" to (value as? JsonArray ?: JsonArray(emptyList()))))
            value is JsonObject -> value
            else -> JsonObject(emptyMap())
        }
        return Event(kind, data, text, stream)
    }
    if (text.startsWith("ERROR:")) return text.substring(6).trim().let { Event("error", itemOf(it), it, stream) }
    if (text.startsWith("WARNING:")) return text.substring(8).trim().let { Event("warning", itemOf(it), it, stream) }
    return Event("log", JsonObject(emptyMap()), text, stream)
}

/** The extractor and item ID an error names ("[youtube] abc123: Private video"). */
private fun itemOf(message: String): JsonObject {
    val match = ITEM_PREFIX.find(message) ?: return JsonObject(emptyMap())
    return JsonObject(mapOf("extractor" to JsonPrimitive(match.groups["extractor"]!!.value),
        "id" to JsonPrimitive(match.groups["id"]!!.value)))
}

/**
 * (seconds converted, speed as a multiple of real time) from ffmpeg's -progress file; null when the
 * file is missing or older than [sinceMillis] (the previous item's conversion).
 */
fun readConvertProgress(path: File, sinceMillis: Long): Pair<Double, Double>? {
    val tail = try {
        if (!path.isFile || path.lastModified() < sinceMillis - 1000) return null
        RandomAccessFile(path, "r").use { file ->
            val start = maxOf(0L, file.length() - 4096)
            file.seek(start)
            ByteArray((file.length() - start).toInt()).also(file::readFully).toString(Charsets.UTF_8)
        }
    } catch (error: java.io.IOException) {
        return null
    }
    var seconds: Double? = null
    var speed = 0.0
    for (line in tail.lines()) {
        val key = line.trim().substringBefore('=')
        val value = line.trim().substringAfter('=', "")
        if ((key == "out_time_us" || key == "out_time_ms") && value.isNotEmpty() && value.all { it.isDigit() }) {
            seconds = value.toLong() / 1_000_000.0 // both keys count microseconds
        } else if (key == "speed" && value.endsWith("x")) {
            speed = value.dropLast(1).toDoubleOrNull() ?: 0.0
        }
    }
    return seconds?.let { it to speed }
}

/** A medium-size thumbnail: about 320 pixels wide, or 180 high when the site lists only heights. */
fun pickThumbnail(info: JsonObject): String {
    val thumbs = info["thumbnails"].array.orEmpty().mapNotNull { it.obj }.filter { it["url"].truthy() }
    for ((side, target) in listOf("width" to 320L, "height" to 180L)) {
        val sized = thumbs.filter { it[side].integer() != null }
        if (sized.isNotEmpty()) return sized.minBy { kotlin.math.abs(it[side].integer()!! - target) }["url"].text()
    }
    if (thumbs.isNotEmpty()) return thumbs.last()["url"].text()
    return info["thumbnail"].text()
}

private val PATH_WORDS = setOf("watch", "video", "videos", "embed", "status", "shorts", "reel", "reels", "p", "tv", "details",
    "play", "track", "tracks", "clip", "clips", "media", "item", "v", "w", "post", "posts", "view")

/** A readable title from a link's last part when a list names none ("world-on-fire-1" -> "World on fire 1"). */
fun titleFromUrl(url: String): String {
    val last = if (url.isEmpty()) "" else urlSplit(url).path.trimEnd('/').substringAfterLast('/')
    if (last.lowercase() in PATH_WORDS) return ""
    val words = Regex("[-_+.]+").replace(unquote(last), " ").trim()
    if (!Regex("\\p{L}{3}").containsMatchIn(words) || (' ' !in words && Regex("\\p{Nd}").containsMatchIn(words))) return ""
    return words.take(1).uppercase() + words.drop(1)
}

/** True for an entry that is itself a list (a channel's Videos or Shorts tab), not one video. */
fun isContainer(entry: JsonObject): Boolean = entry["_type"].text() == "playlist" || entry["ie_key"].text().endsWith("Tab")

private const val HIDDEN_IN_LINK = "#__youtubedl_smuggle="

/**
 * A listed video's ID. A podcast's or another feed's list names none: yt-dlp puts the one it will give the file
 * in the link, and without that the link itself tells the entries apart. "" when there is no link either.
 */
fun entryId(entry: JsonObject): String {
    if (entry["id"].truthy()) return entry["id"].text()
    val url = entry["url"].text()
    val hidden = runCatching {
        STRICT_JSON.parseToJsonElement(URLDecoder.decode(url.substringAfter(HIDDEN_IN_LINK, "").substringBefore('&'), "UTF-8")).obj
    }.getOrNull()
    return hidden?.get("force_videoid").text().ifEmpty { url }
}

/** One video a playlist file lists. */
data class ListedEntry(val id: String, val title: String, val index: Int, val duration: Double, val url: String, val thumbnail: String)

/** The videos a playlist file lists, in order; lists inside it (a channel's tabs) are left out. */
fun listedEntries(info: JsonObject, offset: Int = 0): List<ListedEntry> {
    val entries = info["entries"] as? JsonArray ?: return emptyList()
    val places = (info["requested_entries"] as? JsonArray)?.takeIf { it.size == entries.size }
    return entries.mapIndexedNotNull { position, element ->
        val entry = element.obj ?: return@mapIndexedNotNull null
        if (isContainer(entry) || entryId(entry).isEmpty()) return@mapIndexedNotNull null
        val place = places?.get(position).integer()?.toInt() ?: (position + 1)
        ListedEntry(
            id = entryId(entry),
            title = entry["title"].text().ifEmpty { titleFromUrl(entry["url"].text()) },
            index = offset + place,
            duration = entry["duration"].number() ?: 0.0,
            url = entry["webpage_url"].text().ifEmpty { entry["url"].text() },
            thumbnail = pickThumbnail(entry),
        )
    }
}

/** What the UI shows for a running job; a plain copy, so it can cross threads. */
data class Snapshot(
    var stage: String = "Starting",
    var title: String = "",
    var playlistTitle: String = "",
    var thumbnail: String = "",
    var itemId: String = "",
    var itemIndex: Int = 0,
    var itemCount: Int = 0,
    var itemsDone: Int = 0,
    var archived: Int = 0,
    var downloaded: Long = 0,
    var total: Long = 0,
    var speed: Double = 0.0,
    var eta: Int = -1,
    /** "3/9" for a stream that comes in pieces: how far it is where the site doesn't give its size; never shown. */
    var fragment: String = "",
    var itemFraction: Double = 0.0,
    var overall: Double = 0.0,
    var isLive: Boolean = false,
    var page: Int = 0,
    var waitSeconds: Int = -1,
    var updated: Long = 0,
    var duration: Double = 0.0,
    var convertFraction: Double = -1.0,
    var phase: String = "",
    var reason: String = "",
    /** True while the total includes a size worked out from a stream's bitrate, or misses a stream's: "~606 MB". */
    var sizeApprox: Boolean = false,
) {
    /** True while the total is yt-dlp's opening guess from one small part. */
    val sizeGuessed: Boolean get() = total in 1 until FIRST_GUESS_BYTES
}

/**
 * Fold a job's events into a snapshot; thread-safe, so the reader feeds while the UI polls. Besides the
 * snapshot it keeps the files saved, the errors, the playlist file yt-dlp wrote, and when the download
 * last moved, so a stalled video can be noticed ([stalled]). [clock] gives monotonic milliseconds.
 */
class ProgressTracker(
    private val expected: Int = 0,
    private val convertLabel: String = "",
    private val marker: String = MARKER,
    private val clock: () -> Long = { System.nanoTime() / 1_000_000 },
) {
    private val lock = Any()
    private val snap = Snapshot(itemCount = expected)
    private var parts = mutableMapOf<String, Long>()
    // The parts whose size is exact (from the format list or yt-dlp's download), and those worked out from
    // the stream's bitrate.
    private var listedParts = mutableSetOf<String>()
    private var guessedParts = mutableSetOf<String>()
    private var doneParts = mutableMapOf<String, Long>()
    /** Only a part of the video is downloaded, and the sizes listed are the whole one's. */
    private var cut = false
    private val seenItems = mutableSetOf<String>()
    val files = mutableListOf<JsonObject>()
    val errors = mutableListOf<Event>()
    val warnings = mutableListOf<Event>()
    val entries = mutableListOf<JsonObject>()
    var playlist: JsonObject = JsonObject(emptyMap())
        private set
    /** Partial files yt-dlp reported writing, so a cancelled download can remove them. */
    val partials = mutableSetOf<String>()
    /** IDs of the videos the archive skipped, when yt-dlp named them. */
    val archivedIds = mutableListOf<String>()
    /** When the current audio conversion started (wall clock milliseconds; 0 when none is running). */
    var convertingSince = 0L
        private set
    /** When the download last moved on ([clock] milliseconds). */
    var lastActivity = clock()
        private set
    private var lastBytes = -1L to -1L
    /** Whether any stream got further than where it began, resumed or not. */
    var received = false
        private set
    private val firstBytes = mutableMapOf<String, Long>()
    private var pendingList = ""
    private var listFile = ""
    private var updates = mutableListOf<Pair<String, List<String>>>()
    private var blankError = ""

    /** Parse a line, update the snapshot, and return the event. */
    fun feed(stream: String, line: String): Event = synchronized(lock) {
        val event = parseLine(stream, line, marker)
        if (pendingList.isNotEmpty() && stream == "out") {
            // yt-dlp writes the file between announcing it and its next line on the same stream.
            listFile = pendingList
            pendingList = ""
        }
        val applied = apply(event)
        snap.updated = clock()
        applied
    }

    /** A copy of the files saved so far, safe to read while lines are still being fed. */
    fun savedFiles(): List<JsonObject> = synchronized(lock) { files.toList() }

    /** The playlist file yt-dlp has just written, once ("" when there is none new). */
    fun popListFile(): String = synchronized(lock) { listFile.also { listFile = "" } }

    /** A copy of the current snapshot. */
    fun snapshot(): Snapshot = synchronized(lock) { snap.copy() }

    /** Set the stage from outside ("Trying again in 20 seconds", and why); a wait clears the last video's sizes. */
    fun markStage(stage: String, phase: String = "", reason: String = "") = synchronized(lock) {
        snap.stage = stage
        snap.reason = reason
        if (phase.isNotEmpty()) snap.phase = phase
        if (phase == PHASE_WAIT) {
            snap.downloaded = 0; snap.total = 0; snap.speed = 0.0; snap.eta = -1; snap.fragment = ""
        }
    }

    /** What happened to a list's videos since the last call: ("state", [id, "archived", ""]) or ("titled", [id, title]). */
    fun takeUpdates(): List<Pair<String, List<String>>> = synchronized(lock) { updates.also { updates = mutableListOf() } }

    /** The video that has been downloading without moving for [millis], or "". */
    fun stalled(millis: Long): String = synchronized(lock) {
        if (snap.phase != PHASE_DOWNLOAD || snap.isLive || snap.itemId.isEmpty()) return ""
        if (clock() - lastActivity > millis) snap.itemId else ""
    }

    private fun moved() {
        lastActivity = clock()
    }

    /** An error that names no video, said while a video downloads or is put together, is that video's. */
    private fun ownVideo(event: Event): Event {
        if (event.itemId.isNotEmpty() || snap.itemId.isEmpty() || snap.phase !in setOf(PHASE_DOWNLOAD, PHASE_POST)) return event
        return event.copy(data = JsonObject(event.data + ("id" to JsonPrimitive(snap.itemId))))
    }

    private fun apply(event: Event): Event {
        var result = event
        val data = event.data
        when (event.kind) {
            "item" -> applyItem(data)
            // None for a stream with picture and sound in one: its item line has the size.
            "parts" -> data["parts"].array.orEmpty().mapNotNull { it.obj }.let { if (it.isNotEmpty()) listParts(it) }
            "dl" -> applyDownload(data)
            "pp" -> {
                val progress = data["p"].obj
                val name = progress?.get("postprocessor").text()
                moved()
                if (progress?.get("status").text() == "started") {
                    snap.stage = stageOf(name, convertLabel)
                    // Steps before the download (preparing the cover) leave it in the download phase.
                    if (doneParts.isNotEmpty()) snap.phase = PHASE_POST
                    snap.speed = 0.0
                    snap.eta = -1
                    convertingSince = if (name.removePrefix("FFmpeg") == AUDIO_CONVERSION) System.currentTimeMillis() else 0L
                }
            }
            "file" -> {
                convertingSince = 0L
                files.add(data)
                snap.itemsDone += 1
                snap.itemFraction = 1.0
                snap.stage = "Saved"
                snap.phase = ""
                moved()
            }
            "entry" -> entries.add(data)
            "pl" -> playlist = data
            "error" -> if (event.text.isNotEmpty()) {
                result = ownVideo(event)
                errors.add(result)
                snap.phase = "" // the video gave up; what comes next is the next one
            } else {
                blankError = event.stream
            }
            "warning" -> warnings.add(event)
            "log" -> if (blankError.isNotEmpty() && blankError == event.stream) {
                // "ERROR: \r[download] Got error: ... Giving up after 10 retries" arrives as two lines.
                blankError = ""
                errors.add(ownVideo(Event("error", itemOf(event.text), event.text, event.stream)))
                snap.phase = ""
            } else {
                applyLog(event.text)
            }
        }
        snap.overall = overall()
        return result
    }

    private fun applyItem(data: JsonObject) {
        val itemId = data["id"].text()
        if (itemId.isNotEmpty() && seenItems.add(itemId)) snap.itemIndex = maxOf(snap.itemIndex, seenItems.size)
        snap.itemId = itemId
        snap.title = data["title"].text().ifEmpty { snap.title }
        if (itemId.isNotEmpty() && data["title"].truthy()) updates.add("titled" to listOf(itemId, data["title"].text()))
        snap.playlistTitle = data["playlist_title"].text().ifEmpty { snap.playlistTitle }
        snap.thumbnail = data["thumbnail"].text().ifEmpty { snap.thumbnail }
        val count = data["n_entries"].integer()
        if (count != null && count > 0 && expected == 0) snap.itemCount = count.toInt()
        snap.isLive = data["live_status"].text() == "is_live"
        snap.stage = if (snap.isLive) "Recording" else "Starting"
        snap.phase = PHASE_DOWNLOAD
        snap.duration = data["duration"].number() ?: 0.0
        convertingSince = 0L
        snap.itemFraction = 0.0
        snap.downloaded = 0
        snap.total = 0
        snap.speed = 0.0
        snap.eta = -1
        snap.fragment = ""
        snap.sizeApprox = false
        cut = data["section_start"].number() != null || data["section_end"].number() != null
        listParts(listOf(data))
        doneParts = mutableMapOf()
        lastBytes = -1L to -1L
        moved()
    }

    private fun applyDownload(data: JsonObject) {
        val progress = data["p"].obj ?: JsonObject(emptyMap())
        val info = data["i"].obj ?: JsonObject(emptyMap())
        val status = progress["status"].text()
        for (key in listOf("tmpfilename", "filename")) {
            val path = progress[key]
            if (path is JsonPrimitive && path.isString && path.content.isNotEmpty()) partials.add(path.content)
        }
        val formatId = info["format_id"].text()
        val downloaded = (progress["downloaded_bytes"].number() ?: 0.0).toLong()
        val exact = (progress["total_bytes"].number() ?: 0.0).toLong()
        snap.isLive = info["is_live"].truthy() || snap.isLive
        snap.phase = PHASE_DOWNLOAD
        val index = progress["fragment_index"].integer()
        val count = progress["fragment_count"].integer()
        val position = downloaded to (index ?: -1L)
        if (status == "finished" || position != lastBytes) {
            // yt-dlp repeats the same line while it retries; only new bytes or a new part count.
            lastBytes = position
            moved()
        }
        if (downloaded > firstBytes.getOrPut(formatId) { downloaded }) received = true
        if (status == "finished") {
            val size = maxOf(exact, downloaded)
            doneParts[formatId] = size
            if (formatId.isNotEmpty()) { // subtitles and lyrics have none
                listExact(formatId, size)
                showSizes(formatId, 0, 0, null)
            }
            return
        }
        snap.speed = progress["speed"].number() ?: 0.0
        snap.eta = progress["eta"].number()?.toInt() ?: -1
        snap.fragment = if (index != null && count != null) "$index/$count" else ""
        snap.stage = if (snap.isLive) "Recording" else "Downloading"
        // A listed size holds from start to end, exact or not (then marked "~"): it is the one shown beside
        // the quality that was picked. yt-dlp's running estimate for a stream that comes in pieces changes
        // with every piece (145 MB, 282 MB, 146 MB for one video), so it is never shown: a stream without a
        // size or a bitrate has no total, only how many of its pieces are in.
        if (formatId.isNotEmpty() && exact != 0L) listExact(formatId, exact)
        val inPieces = index != null && count != null && count > 0
        if (inPieces && formatId in guessedParts) checkGuess(formatId, downloaded, index!!, count!!)
        showSizes(formatId, downloaded, exact, if (inPieces) index!!.toDouble() / count!! else null)
    }

    /**
     * Set the video's bytes, total, and share done from its streams: those finished, and the one downloading
     * now with its bytes, its [exact] size (0: not known), and the share of its [pieces].
     */
    private fun showSizes(formatId: String, downloaded: Long, exact: Long, pieces: Double?) {
        val doneBytes = doneParts.values.sum()
        snap.downloaded = doneBytes + downloaded
        val unsized = (parts.keys + formatId).any { it !in listedParts && it !in guessedParts && it !in doneParts }
        snap.sizeApprox = guessedParts.isNotEmpty() || unsized
        val expectedBytes = if (unsized && exact == 0L) 0L else parts.values.sum().takeIf { it != 0L } ?: exact
        snap.total = if (expectedBytes != 0L) maxOf(expectedBytes, snap.downloaded) else 0
        snap.itemFraction = when {
            // A total worked out from the bitrate may be corrected on the way; the share done never goes back for it.
            snap.total != 0L -> maxOf(if (guessedParts.isEmpty()) 0.0 else snap.itemFraction, minOf(snap.downloaded.toDouble() / snap.total, 0.999))
            pieces != null || formatId in doneParts ->
                minOf((doneParts.size + (pieces ?: 0.0)) / maxOf(parts.size, doneParts.size + if (pieces != null) 1 else 0), 0.999)
            else -> 0.0
        }
    }

    /** Note the streams a video is made of, each with its size: exact, worked out from its bitrate, or 0. */
    private fun listParts(streams: List<JsonObject>) {
        parts = mutableMapOf()
        listedParts = mutableSetOf()
        guessedParts = mutableSetOf()
        for (stream in streams) {
            val id = stream["format_id"].text().ifEmpty { null } ?: continue
            val exact = if (cut) 0.0 else stream["filesize"].number() ?: 0.0
            val rough = if (cut) 0.0 else stream["filesize_approx"].number()?.takeIf { it != 0.0 }
                ?: ((stream["tbr"].number() ?: 0.0) * 125 * snap.duration)
            val size = (if (exact != 0.0) exact else rough).toLong()
            parts[id] = size
            if (size != 0L) (if (exact != 0.0) listedParts else guessedParts).add(id)
        }
    }

    /** Correct a size worked out from the bitrate when the pieces that arrived show it is far off. */
    private fun checkGuess(formatId: String, downloaded: Long, index: Long, count: Long) {
        val atOnce = DownloadDefaults.AUTO_FRAGMENTS
        // The bytes include those of the pieces still arriving, on average half of each.
        val arriving = minOf(atOnce.toLong(), count - index) / 2.0
        val share = (index + arriving) / count
        val told = downloaded / share
        val guess = parts.getValue(formatId)
        val checked = index >= maxOf(count * CHECKED_FROM, 2.0 * atOnce)
        val mayBeOff = MAY_BE_OFF * (1 - share) + arriving / (index + arriving)
        if (downloaded > guess || (checked && kotlin.math.abs(told - guess) > guess * mayBeOff)) {
            parts[formatId] = maxOf(told.toLong(), downloaded)
        }
    }

    /** Note a stream's exact size. */
    private fun listExact(formatId: String, size: Long) {
        parts[formatId] = size
        listedParts.add(formatId)
        guessedParts.remove(formatId)
    }

    private fun applyLog(text: String) {
        if (PROGRESS_LOG.containsMatchIn(text)) moved()
        LIST_WRITTEN.find(text)?.let {
            pendingList = it.groups["path"]!!.value.trim()
            return
        }
        SPLIT_FILE.find(text)?.let {
            listExact(it.groups["id"]!!.value, it.groups["size"]!!.value.toLong())
            return
        }
        if (text.startsWith(GOT_ERROR)) {
            if (snap.phase == PHASE_DOWNLOAD) snap.stage = "Connection trouble, trying again"
            return
        }
        ITEM_OF.find(text)?.let {
            snap.itemIndex = it.groupValues[1].toInt()
            snap.itemCount = it.groupValues[2].toInt()
            snap.phase = "" // until the video's details are read and its download starts
            return
        }
        if (ARCHIVED in text) {
            snap.itemsDone += 1
            snap.archived += 1
            snap.phase = ""
            moved()
            ARCHIVED_ID.find(text)?.let {
                val id = it.groups["id"]!!.value
                archivedIds.add(id)
                updates.add("state" to listOf(id, "archived", ""))
            }
            return
        }
        PAGE.find(text)?.let {
            snap.page = it.groupValues[1].toInt()
            snap.stage = "Reading the playlist"
            moved()
            return
        }
        WAIT.find(text)?.let {
            val (hours, minutes, seconds) = it.destructured
            snap.waitSeconds = hours.toInt() * 3600 + minutes.toInt() * 60 + seconds.toInt()
            snap.stage = "Waiting for the stream to start"
            snap.phase = PHASE_WAIT
            return
        }
        if (text.startsWith("[wait]") || "Waiting for video" in text) {
            snap.stage = "Waiting for the stream to start"
            snap.phase = PHASE_WAIT
        }
    }

    private fun overall(): Double {
        val count = if (snap.itemCount != 0) snap.itemCount else expected
        if (count <= 1) return if (snap.itemsDone != 0) 1.0 else snap.itemFraction
        val current = if (snap.itemFraction >= 1.0) 0.0 else snap.itemFraction
        return minOf((snap.itemsDone + current) / count, 1.0)
    }
}
