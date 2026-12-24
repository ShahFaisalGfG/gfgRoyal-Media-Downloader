package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.io.File
import java.io.RandomAccessFile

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
    "ModifyChapters" to "Handling sponsor parts",
)
const val FINISHING = "Finishing up"
const val PHASE_DOWNLOAD = "download"
const val PHASE_POST = "post"
const val PHASE_WAIT = "wait"
/** Totals under this are yt-dlp's guess from the first small part of a download ("1.0 KB of 1.0 KB"). */
const val FIRST_GUESS_BYTES = 64 * 1024

/** An estimate within this share of the size held for a part leaves it alone, so the total steps instead of wandering. */
const val ESTIMATE_SLACK = 0.10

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

/** One video a playlist file lists. */
data class ListedEntry(val id: String, val title: String, val index: Int, val duration: Double, val url: String, val thumbnail: String)

/** The videos a playlist file lists, in order; lists inside it (a channel's tabs) are left out. */
fun listedEntries(info: JsonObject, offset: Int = 0): List<ListedEntry> {
    val entries = info["entries"] as? JsonArray ?: return emptyList()
    val places = (info["requested_entries"] as? JsonArray)?.takeIf { it.size == entries.size }
    return entries.mapIndexedNotNull { position, element ->
        val entry = element.obj ?: return@mapIndexedNotNull null
        if (isContainer(entry) || !entry["id"].truthy()) return@mapIndexedNotNull null
        val place = places?.get(position).integer()?.toInt() ?: (position + 1)
        ListedEntry(
            id = entry["id"].text(),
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
    /** True while the total includes an estimate (a bitrate guess or yt-dlp's running estimate). */
    var sizeApprox: Boolean = false,
    /** How far a stream in pieces is by its pieces, when the site doesn't say how large it is; else -1. */
    var piecesFraction: Double = -1.0,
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
    // The parts whose size is exact (from the format list or yt-dlp's download), and those still a guess.
    private var listedParts = mutableSetOf<String>()
    private var guessedParts = mutableSetOf<String>()
    // The guessed parts whose size came with the list, worked out from the stream's rate.
    private var roughParts = mutableSetOf<String>()
    private var doneParts = mutableMapOf<String, Long>()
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
            "parts" -> {
                parts = mutableMapOf()
                listedParts = mutableSetOf()
                guessedParts = mutableSetOf()
                roughParts = mutableSetOf()
                for (part in data["parts"].array.orEmpty().mapNotNull { it.obj }) {
                    val exact = part["filesize"].number()?.takeIf { it != 0.0 }
                    val size = exact ?: part["filesize_approx"].number() ?: 0.0
                    val id = part["format_id"].pythonStr()
                    parts[id] = size.toLong()
                    // A listed exact size holds; filesize_approx is a guess from the bitrate, often far off.
                    if (exact != null) listedParts.add(id) else guessedParts.add(id)
                    if (exact == null && size > 0) roughParts.add(id)
                }
            }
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
        snap.piecesFraction = -1.0
        parts = mutableMapOf()
        listedParts = mutableSetOf()
        guessedParts = mutableSetOf()
        roughParts = mutableSetOf()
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
        val exact = progress["total_bytes"].number()?.takeIf { it != 0.0 }?.toLong()
        val total = exact ?: (progress["total_bytes_estimate"].number() ?: 0.0).toLong()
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
        if (status == "finished") {
            doneParts[formatId] = maxOf(total, downloaded)
            return
        }
        snap.speed = progress["speed"].number() ?: 0.0
        snap.eta = progress["eta"].number()?.toInt() ?: -1
        snap.fragment = if (index != null && count != null) "$index/$count" else ""
        snap.stage = if (snap.isLive) "Recording" else "Downloading"
        // A listed size holds from start to end, exact or not: it is the one shown beside the quality that
        // was picked. yt-dlp's running estimate for a stream that comes in pieces changes with every piece,
        // so it stands in only for a part the list gave no size, and only once it moves by more than
        // ESTIMATE_SLACK; while any part is a guess the card marks the total with "~". Such an estimate still
        // wanders (145 MB, 282 MB, 146 MB for one video), so the phone shows how many pieces are in instead.
        if (formatId.isNotEmpty() && total != 0L) {
            if (exact != null) {
                parts[formatId] = exact
                listedParts.add(formatId)
                guessedParts.remove(formatId)
            } else if (formatId !in listedParts && formatId !in roughParts) {
                val held = parts[formatId] ?: 0L
                if (held == 0L || kotlin.math.abs(total - held) > held * ESTIMATE_SLACK) parts[formatId] = total
                guessedParts.add(formatId)
            }
        }
        val inPieces = index != null && count != null && count > 0
        val unlisted = inPieces && exact == null && formatId !in listedParts && formatId !in roughParts
        val streams = maxOf(parts.size, doneParts.size + 1)
        snap.piecesFraction = if (unlisted) minOf((doneParts.size + index!!.toDouble() / count!!) / streams, 0.999) else -1.0
        snap.sizeApprox = guessedParts.isNotEmpty() || (formatId.isEmpty() && exact == null)
        val doneBytes = doneParts.values.sum()
        val expectedBytes = parts.values.sum().takeIf { it != 0L } ?: total
        snap.downloaded = doneBytes + downloaded
        snap.total = if (expectedBytes != 0L) maxOf(expectedBytes, snap.downloaded) else 0
        snap.itemFraction = when {
            // A rough size can be well off, so how far a stream in pieces is comes from its pieces.
            formatId in roughParts && index != null && count != null && count > 0 && snap.total != 0L ->
                minOf((doneBytes + parts.getValue(formatId) * (index.toDouble() / count)) / snap.total, 0.999)
            snap.total != 0L -> minOf(snap.downloaded.toDouble() / snap.total, 0.999)
            index != null && count != null && count > 0 -> minOf(index.toDouble() / count, 0.999)
            else -> 0.0
        }
    }

    private fun applyLog(text: String) {
        if (PROGRESS_LOG.containsMatchIn(text)) moved()
        LIST_WRITTEN.find(text)?.let {
            pendingList = it.groups["path"]!!.value.trim()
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

/** Python's `str(value)` for a format ID, where null reads "None" as the desktop keys it. */
private fun JsonElement?.pythonStr(): String = when {
    this == null || this is kotlinx.serialization.json.JsonNull -> "None"
    this is JsonPrimitive -> content
    else -> toString()
}
