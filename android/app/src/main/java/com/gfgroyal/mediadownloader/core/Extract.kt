package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.util.Base64

/*
 * The sound of a saved video as an audio file, made the way an audio download is
 * (`gfgmd/core/extract.py`): the format and bitrate from Settings, the video's thumbnail as the cover,
 * its tags with the artist cleaned up as audio downloads clean it, and lyrics added afterwards.
 */

/** FFmpeg's encoder for each audio format the app offers (yt-dlp's --audio-format names). */
val ENCODERS = mapOf("mp3" to "libmp3lame", "m4a" to "aac", "opus" to "libopus", "vorbis" to "libvorbis", "flac" to "flac",
    "wav" to "pcm_s16le")
private val EXTRACT_EXTENSIONS = mapOf("mp3" to "mp3", "m4a" to "m4a", "opus" to "opus", "vorbis" to "ogg", "flac" to "flac", "wav" to "wav")
/** Where "Original" keeps each codec; any other track is kept lossless as FLAC. */
val ORIGINAL_CONTAINERS = mapOf("aac" to "m4a", "alac" to "m4a", "mp3" to "mp3", "opus" to "opus", "vorbis" to "ogg", "flac" to "flac")
/** Tags carried over from the video; the technical ones (encoder, brands) are left behind. */
val KEPT_TAGS = listOf("title", "artist", "album_artist", "album", "date", "genre", "track", "composer", "comment",
    "description", "synopsis", "purl", "copyright", "language")
/** A cover larger than this isn't a thumbnail; the audio is saved without it. */
const val MAX_COVER_BYTES = 8L * 1024 * 1024
private val QUALITY_LABEL = Regex("\\s*\\(\\d{3,4}p\\)$")
// yt-dlp's Python pattern, matched from the start as re.match does; Java names groups without "_" or "P".
private val ARTIST_TITLE_REGEX = Regex("^" + ARTIST_TITLE.replace("?P<", "?<").replace("meta_artist", "metaartist").replace("meta_title", "metatitle"))
private val ARTIST_NOISE_REGEX = Regex(ARTIST_SUFFIX)
private val TITLE_NOISE_REGEX = Regex(MUSIC_TITLE_NOISE.removePrefix("(?i)"), RegexOption.IGNORE_CASE)
private val FFMETADATA_SPECIAL = Regex("([=;#\\\\\\n])")

/** What ffprobe reads from a video; stream indexes are -1 when there is none. */
data class VideoProbe(
    val duration: Double = 0.0,
    val audioStream: Int = -1,
    val audioCodec: String = "",
    val coverStream: Int = -1,
    val attachmentStream: Int = -1,
    val tags: Map<String, String> = emptyMap(),
)

/** The parts of ffprobe's JSON this step uses: the original audio track, the cover, and the tags kept. */
fun readProbe(data: JsonObject): VideoProbe {
    val streams = data["streams"].array.orEmpty().mapNotNull { it.obj }
    fun flag(stream: JsonObject, name: String) = stream["disposition"].obj?.get(name).truthy()
    val audio = streams.filter { it["codec_type"].text() == "audio" }
    // The default track is the original one; yt-dlp also puts the original first.
    val chosen = audio.firstOrNull { flag(it, "default") } ?: audio.firstOrNull()
    val cover = streams.firstOrNull { it["codec_type"].text() == "video" && flag(it, "attached_pic") }
    val attachment = streams.firstOrNull {
        it["codec_type"].text() == "attachment" && it["tags"].obj?.get("mimetype").text().startsWith("image/")
    }
    val container = data["format"].obj ?: JsonObject(emptyMap())
    val tags = container["tags"].obj.orEmpty().mapKeys { it.key.lowercase() }
        .filter { (key, value) -> key in KEPT_TAGS && value.text().isNotEmpty() }.mapValues { it.value.text() }
    fun index(stream: JsonObject?) = stream?.get("index").integer()?.toInt() ?: -1
    return VideoProbe(container["duration"].text().toDoubleOrNull() ?: 0.0, index(chosen), chosen?.get("codec_name").text(),
        index(cover), index(attachment), tags)
}

/** The file extension and FFmpeg's audio arguments for the chosen format and bitrate. */
fun audioEncoding(options: DownloadOptions, sourceCodec: String): Pair<String, List<String>> {
    var format = options.audioFormat
    if (format == "best") {
        ORIGINAL_CONTAINERS[sourceCodec]?.let { return it to listOf("-c:a", "copy") }
        format = "flac"
    }
    val args = mutableListOf("-c:a", ENCODERS.getValue(format))
    if (format == "vorbis") args += listOf("-q:a", "${FormatDefaults.VORBIS_LEVELS.getValue(options.audioQuality)}")
    else if (format !in FormatDefaults.LOSSLESS_AUDIO) args += listOf("-b:a", "${options.audioBitrate}k")
    return EXTRACT_EXTENSIONS.getValue(format) to args
}

/** The audio's name: the video's, without its quality label or what it says about the video. */
fun audioStem(videoName: String): String {
    val stem = videoName.substringBeforeLast('.')
    val unlabelled = QUALITY_LABEL.replace(stem, "").ifEmpty { stem }
    return TITLE_NOISE_REGEX.replace(unlabelled, "").trim().ifEmpty { unlabelled }
}

/**
 * The audio's tags: the video's own, with the artist cleaned up as audio downloads clean it. An
 * "Artist - Song | labels" title names the artist and the song when the site named no artist of its own.
 */
fun songTags(probe: VideoProbe, title: String, uploader: String, url: String): Map<String, String> {
    val tags = LinkedHashMap(probe.tags)
    val channel = uploader.trim()
    val artist = tags["artist"].orEmpty().trim()
    val named = artist.isNotEmpty() && artist.lowercase() !in setOf(channel.lowercase(), ARTIST_NOISE_REGEX.replace(channel, "").lowercase())
    val rawTitle = tags["title"].orEmpty().ifEmpty { title }
    tags["title"] = TITLE_NOISE_REGEX.replace(rawTitle, "").trim().ifEmpty { rawTitle }
    tags["artist"] = ARTIST_NOISE_REGEX.replace(artist.ifEmpty { channel }, "").trim()
    if (!named) {
        ARTIST_TITLE_REGEX.find(tags.getValue("title"))?.let {
            tags["artist"] = it.groups["metaartist"]!!.value.trim()
            tags["title"] = it.groups["metatitle"]!!.value.trim()
        }
    }
    if (url.isNotEmpty()) {
        tags.putIfAbsent("purl", url)
        tags.putIfAbsent("comment", url)
    }
    return tags.filterValues { it.isNotEmpty() }
}

/** A front cover as a FLAC picture block in base64, the way Ogg and Opus files carry one. */
fun pictureBlock(image: ByteArray, mime: String = "image/jpeg"): String {
    val kind = mime.toByteArray(Charsets.US_ASCII)
    val out = ByteArrayOutputStream()
    fun int(value: Int) = out.write(ByteBuffer.allocate(4).putInt(value).array())
    int(3); int(kind.size); out.write(kind); int(0)
    int(0); int(0); int(0); int(0); int(image.size); out.write(image)
    return Base64.getEncoder().encodeToString(out.toByteArray())
}

/** Tags in FFmpeg's metadata file format (read with -f ffmetadata), which has no length limit. */
fun ffmetadata(tags: Map<String, String>): String = buildString {
    append(";FFMETADATA1\n")
    for ((key, value) in tags) append(escapeMeta(key)).append('=').append(escapeMeta(value)).append('\n')
}

private fun escapeMeta(text: String) = FFMETADATA_SPECIAL.replace(text) { "\\" + it.value }

/** The FFmpeg command that writes the audio with its tags (from [metadata]), chapters, and cover. */
fun extractCommand(video: String, probe: VideoProbe, options: DownloadOptions, metadata: String?, cover: String?,
                   target: String, codecArgs: List<String>): List<String> = buildList {
    val extension = target.substringAfterLast('.').lowercase()
    val embedsCover = cover != null && extension in setOf("mp3", "m4a", "flac")
    addAll(listOf("-hide_banner", "-nostdin", "-v", "error", "-y", "-progress", "pipe:1", "-nostats", "-i", video))
    if (metadata != null) addAll(listOf("-f", "ffmetadata", "-i", metadata))
    if (embedsCover) addAll(listOf("-i", cover!!))
    addAll(listOf("-map", "0:${probe.audioStream}"))
    if (embedsCover) {
        addAll(listOf("-map", "${if (metadata != null) 2 else 1}:0", "-c:v", "copy", "-disposition:v:0", "attached_pic"))
        if (extension == "mp3") addAll(listOf("-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"))
    }
    addAll(listOf("-map_metadata", if (metadata != null) "1" else "-1",
        "-map_chapters", if (options.embedChapters && extension != "wav") "0" else "-1"))
    addAll(codecArgs)
    if (extension == "mp3") addAll(listOf("-id3v2_version", "3")) // what yt-dlp writes for an MP3 with a cover
    add(target)
}

/** The FFmpeg command that makes the cover JPEG (square when chosen) from [source] input arguments. */
fun coverCommand(source: List<String>, square: Boolean, target: String): List<String> =
    listOf("-v", "error", "-y") + source + listOf("-frames:v", "1") + (if (square) listOf("-vf", SQUARE_CROP) else emptyList()) +
        listOf("-c:v", "mjpeg", "-qmin", "1", "-q:v", "1", target)
