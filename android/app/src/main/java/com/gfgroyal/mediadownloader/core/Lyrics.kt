package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import kotlin.math.abs
import kotlin.math.roundToLong

/*
 * Lyrics for audio downloads (`gfgmd/core/lyrics.py`): a timed "<song>.lrc" beside each file, and plain
 * lyrics in its tags. The site's own captions come first: they were timed against this very audio.
 * Without them LRCLIB (lrclib.net, a free and open lyrics database) is asked by artist, title, and album,
 * and its timed lyrics count only when the track length matches the file within LENGTH_TOLERANCE
 * seconds. Nothing here throws: a song without lyrics is still a finished download.
 */

const val LRCLIB_URL = "https://lrclib.net"
const val LENGTH_TOLERANCE = 2.0
const val MAX_LYRICS_RESPONSE_BYTES = 1024 * 1024
/** Longer lyrics stay in the .lrc file only. */
const val MAX_TAG_CHARS = 16000
/** The MP3 tag writer rewrites the whole file in memory; longer files keep their lyrics in the .lrc only. */
const val MAX_TAGGED_BYTES = 256L * 1024 * 1024
private val NOISE = Regex("\\s*[(\\[][^)\\]]*\\b(?:official|video|audio|lyrics?|visuali[sz]er|hd|hq|4k|mv|m/v|remaster(?:ed)?|release|" +
    "copyright)\\b[^)\\]]*[)\\]]", RegexOption.IGNORE_CASE)
// " | Progressive House | NCS - Copyright Free Music": labels uploaders append after the song.
private val SEGMENTS = Regex("\\s+[|\\uff5c]\\s+.*$")
// "(feat. Someone)": lyrics databases often list the song without it.
private val FEATURING = Regex("\\s*[(\\[]?\\b(?:feat|ft|featuring)\\.?\\s[^)\\]]*[)\\]]?", RegexOption.IGNORE_CASE)
private val ARTIST_NOISE = Regex("(?:\\s*-\\s*Topic|VEVO|\\s+Official)$", RegexOption.IGNORE_CASE)

/** Reads LRCLIB: the parsed JSON at an address, null for a 404; throws IOException when offline. */
typealias LyricsFetch = (String) -> JsonElement?

/** Puts plain lyrics in an M4A's or FLAC's tags (through FFmpeg); false when it couldn't. */
typealias LyricsTagger = (File, String) -> Boolean

/** What LRCLIB is asked about one audio file. */
data class Song(val title: String, val artist: String, val album: String = "", val length: Double = 0.0)

/** What the lyrics step did for one file: source is "site", "lrclib", or "" when none were found. */
data class LyricsResult(val source: String = "", val synced: Boolean = false, val path: File? = null, val embedded: Boolean = false)

/** The artist and title of a finished file, cleaned of " - Topic", "(Official Video)", and the like. */
fun songFromInfo(info: JsonObject, length: Double = 0.0): Song {
    var title = info["track"].text().ifEmpty { info["title"].text() }.trim()
    var artist = info["artist"].text().ifEmpty { info["creator"].text() }.trim()
    val named = artist.isNotEmpty() // the site named the artist, rather than only the uploading channel
    if (artist.isEmpty()) artist = ARTIST_NOISE.replace(info["uploader"].text().ifEmpty { info["channel"].text() }, "").trim()
    title = NOISE.replace(SEGMENTS.replace(title, ""), "").trim()
    if (" - " in title && !info["track"].truthy()) {
        // "Artist - Song" titles: the title names the artist better than a channel does, unless the site named it.
        val head = title.substringBefore(" - ").trim()
        val tail = title.substringAfter(" - ").trim()
        if (!named || head.lowercase() == artist.lowercase()) {
            artist = head
            title = tail
        }
    }
    return Song(title, artist, info["album"].text().trim(), if (length != 0.0) length else info["duration"].number() ?: 0.0)
}

/** The site's caption file for this song ("<song>.<lang>.lrc"), in the order of [languages]. */
fun pickSiteLyrics(audio: File, languages: String): File? {
    val stem = audio.nameWithoutExtension
    val found = audio.parentFile?.listFiles().orEmpty()
        .filter { it.isFile && it.extension.lowercase() == "lrc" && it.nameWithoutExtension.startsWith("$stem.") }
        .sortedBy { it.name }
    if (found.isEmpty()) return null
    val byLang = found.associateBy { it.nameWithoutExtension.substring(stem.length + 1) }
    for (pattern in languages.split(',').map { it.trim() }.filter { it.isNotEmpty() && !it.startsWith("-") }) {
        val regex = try {
            Regex(pattern)
        } catch (error: IllegalArgumentException) {
            break
        }
        byLang.keys.sorted().firstOrNull { regex.matches(it) }?.let { return byLang.getValue(it) }
    }
    return found.first()
}

/**
 * (timed LRC, plain text) for the song from LRCLIB; ("", "") when it has none that fits. A result counts
 * only when its length is within LENGTH_TOLERANCE of the file's, or, when the file's length is unknown,
 * when artist and title match exactly. Throws IOException when LRCLIB can't be reached.
 */
fun lookupLrclib(song: Song, fetch: LyricsFetch, baseUrl: String = LRCLIB_URL): Pair<String, String> {
    if (song.title.isEmpty() || song.artist.isEmpty()) return "" to ""
    val candidates = mutableListOf<JsonObject>()
    if (song.album.isNotEmpty() && song.length != 0.0) {
        (fetch("$baseUrl/api/get?" + urlEncode(listOf("track_name" to song.title, "artist_name" to song.artist,
            "album_name" to song.album, "duration" to song.length.roundToLong().toString()))) as? JsonObject)?.let(candidates::add)
    }
    // The title without "(feat. ...)" first (how databases usually list a song), then as it is.
    for (title in listOf(FEATURING.replace(song.title, "").trim().ifEmpty { song.title }, song.title).distinct()) {
        if (candidates.any { fits(it, song) && it["syncedLyrics"].truthy() }) break
        (fetch("$baseUrl/api/search?" + urlEncode(listOf("track_name" to title, "artist_name" to song.artist))) as? JsonArray)
            ?.mapNotNull { it as? JsonObject }?.let(candidates::addAll)
    }
    val fitting = candidates.filter { fits(it, song) && !it["instrumental"].truthy() }
    val synced = fitting.firstOrNull { (it["syncedLyrics"] as? JsonPrimitive)?.isString == true && isSyncedLrc(it["syncedLyrics"].text()) }
    val plain = fitting.firstOrNull { (it["plainLyrics"] as? JsonPrimitive)?.isString == true && it["plainLyrics"].text().isNotBlank() }
    return (synced?.get("syncedLyrics").text()) to ((synced ?: plain)?.get("plainLyrics").text().trim())
}

private fun fits(entry: JsonObject, song: Song): Boolean {
    val length = entry["duration"].number()
    if (song.length != 0.0 && length != null) return abs(length - song.length) <= LENGTH_TOLERANCE
    return entry["trackName"].text().lowercase() == song.title.lowercase() && entry["artistName"].text().lowercase() == song.artist.lowercase()
}

/**
 * Put plain lyrics in an MP3's ID3v2.3 or v2.4 tag as its USLT frame (replacing an old one). Returns
 * false, leaving the file alone, for tags this writer doesn't handle or when it can't be rewritten.
 */
fun addUslt(path: File, text: String, language: String = "XXX"): Boolean {
    val data = try {
        if (path.length() > MAX_TAGGED_BYTES) return false // a long mix: the .lrc file carries its lyrics
        path.readBytes()
    } catch (error: IOException) {
        return false
    }
    val tagged = data.size >= 10 && data[0] == 'I'.code.toByte() && data[1] == 'D'.code.toByte() && data[2] == '3'.code.toByte()
    val major = if (tagged) data[3].toInt() else 4
    val frames = mutableListOf<ByteArray>()
    val audio: ByteArray
    if (tagged) {
        if (major !in 3..4 || data[5].toInt() and 0xD0 != 0) return false
        val tagEnd = 10 + syncsafe(data, 6)
        var position = 10
        while (position + 10 <= tagEnd && !(data[position].toInt() == 0 && data[position + 1].toInt() == 0 &&
                data[position + 2].toInt() == 0 && data[position + 3].toInt() == 0)) {
            val size = if (major == 4) syncsafe(data, position + 4) else bigEndian(data, position + 4)
            if (position + 10 + size > data.size) return false // a damaged tag
            val frame = data.copyOfRange(position, position + 10 + size)
            if (!(frame[0] == 'U'.code.toByte() && frame[1] == 'S'.code.toByte() && frame[2] == 'L'.code.toByte() && frame[3] == 'T'.code.toByte())) {
                frames.add(frame)
            }
            position += 10 + size
        }
        audio = data.copyOfRange(minOf(tagEnd, data.size), data.size)
    } else {
        audio = data
    }
    val lang = language.toByteArray(Charsets.US_ASCII).copyOf(3)
    val body = if (major == 4) {
        byteArrayOf(3) + lang + byteArrayOf(0) + text.toByteArray(Charsets.UTF_8)
    } else {
        byteArrayOf(1) + lang + byteArrayOf(0xFF.toByte(), 0xFE.toByte(), 0, 0) + byteArrayOf(0xFF.toByte(), 0xFE.toByte()) +
            text.toByteArray(Charsets.UTF_16LE)
    }
    val sizeBytes = if (major == 4) toSyncsafe(body.size) else byteArrayOf((body.size ushr 24).toByte(), (body.size ushr 16).toByte(),
        (body.size ushr 8).toByte(), body.size.toByte())
    frames.add("USLT".toByteArray() + sizeBytes + byteArrayOf(0, 0) + body)
    val content = ByteArrayOutputStream().apply { frames.forEach(::write); write(ByteArray(1024)) }.toByteArray()
    val header = "ID3".toByteArray() + byteArrayOf(major.toByte(), 0, 0) + toSyncsafe(content.size)
    return replace(path, header + content + audio)
}

private fun syncsafe(data: ByteArray, at: Int): Int =
    (data[at].toInt() and 0x7F shl 21) or (data[at + 1].toInt() and 0x7F shl 14) or (data[at + 2].toInt() and 0x7F shl 7) or (data[at + 3].toInt() and 0x7F)

private fun bigEndian(data: ByteArray, at: Int): Int =
    (data[at].toInt() and 0xFF shl 24) or (data[at + 1].toInt() and 0xFF shl 16) or (data[at + 2].toInt() and 0xFF shl 8) or (data[at + 3].toInt() and 0xFF)

private fun toSyncsafe(value: Int): ByteArray =
    byteArrayOf((value shr 21 and 0x7F).toByte(), (value shr 14 and 0x7F).toByte(), (value shr 7 and 0x7F).toByte(), (value and 0x7F).toByte())

private fun replace(path: File, content: ByteArray): Boolean {
    val temporary = File(path.parentFile, path.name + ".lyrics-tmp")
    return try {
        temporary.writeBytes(content)
        Files.move(temporary.toPath(), path.toPath(), StandardCopyOption.REPLACE_EXISTING)
        true
    } catch (error: IOException) {
        temporary.delete()
        false
    }
}

/**
 * Save "<song>.lrc" beside [audio] and embed plain lyrics where its format allows; never throws.
 * [length] is the file's own length in seconds (0 when unknown); [tagger] embeds into M4A and FLAC.
 */
fun addLyrics(audio: File, info: JsonObject, languages: String, online: Boolean, length: Double,
              fetch: LyricsFetch, tagger: LyricsTagger, baseUrl: String = LRCLIB_URL): LyricsResult {
    val song = songFromInfo(info, length)
    val lrcPath = File(audio.parentFile, audio.nameWithoutExtension + ".lrc")
    var source = ""
    var syncedText = ""
    var plain = ""
    pickSiteLyrics(audio, languages)?.let { site ->
        val cues = runCatching { parseLrc(site.readText().removePrefix("\uFEFF")) }.getOrDefault(emptyList())
        if (cues.isNotEmpty()) {
            source = "site"
            syncedText = toLrc(cues, song.title, song.artist, song.album, song.length)
            plain = plainText(cues)
        }
    }
    if (source.isEmpty() && online) {
        try {
            // Untimed lyrics from LRCLIB (no synced version fits) still go in the tag.
            val (synced, text) = lookupLrclib(song, fetch, baseUrl)
            syncedText = synced
            plain = text
        } catch (error: IOException) {
            syncedText = ""
            plain = "" // offline or LRCLIB unreachable: the download still counts
        } catch (error: IllegalArgumentException) {
            syncedText = ""
            plain = "" // LRCLIB answered something that isn't JSON
        }
        source = if (syncedText.isNotEmpty() || plain.isNotEmpty()) "lrclib" else ""
    }
    removeLanguageFiles(audio)
    var path: File? = null
    if (syncedText.isNotEmpty()) {
        path = runCatching { lrcPath.writeText(if (syncedText.endsWith("\n")) syncedText else "$syncedText\n"); lrcPath }.getOrNull()
        if (plain.isEmpty()) plain = plainText(parseLrc(syncedText))
    }
    var embedded = false
    if (plain.isNotEmpty() && plain.length <= MAX_TAG_CHARS) {
        embedded = when (audio.extension.lowercase()) {
            "mp3" -> addUslt(audio, plain)
            "m4a", "flac" -> tagger(audio, plain)
            else -> false // Opus and OGG keep their covers in a tag FFmpeg can't copy back; WAV has no lyrics tag
        }
    }
    return LyricsResult(source, path != null, path, embedded)
}

/** Delete the per-language caption files yt-dlp saved; the chosen one became "<song>.lrc". */
private fun removeLanguageFiles(audio: File) {
    val stem = audio.nameWithoutExtension
    audio.parentFile?.listFiles().orEmpty()
        .filter { it.extension.lowercase() == "lrc" && it.nameWithoutExtension.startsWith("$stem.") }
        .forEach { it.delete() }
}
