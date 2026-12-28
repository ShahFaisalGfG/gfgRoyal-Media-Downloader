package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.longOrNull
import java.math.BigDecimal
import java.math.MathContext
import kotlin.math.abs

private val LANGS = Regex("^[A-Za-z0-9_.*,-]{1,2000}$")
private val ITEMS = Regex("^[0-9:,\\- ]{1,500}$")
// A language code as sites report audio tracks: "en", "es-419", "pt-BR".
private val LANG_CODE = Regex("^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{1,8}){0,2}$")
const val MAX_AUDIO_TRACKS = 12
private val PROXY_SCHEMES = setOf("http", "https", "socks4", "socks4a", "socks5", "socks5h")
private val SPONSOR_CATEGORIES = FormatDefaults.SPONSORBLOCK_CATEGORIES.map { it.second }.toSet()
private val TIME_LEAD = Regex("^\\d{1,3}$")
private val TIME_SECONDS = Regex("^\\d{1,6}(?:\\.\\d{1,3})?$")
private const val TIME_HELP = "Type times as minutes and seconds, such as 1:30, or with hours, such as 1:02:30."

/** The message for a saved choice the app no longer offers (an old preset, a hand-edited file). */
private fun gone(choice: String) = "The $choice you chose isn't available any more. Pick another one."

/**
 * How one download is saved: the desktop app's `DownloadOptions`, field for field, so saved options
 * read the same on both. On Android, [savePhotos] has no effect (gallery-dl isn't part of the phone
 * app), [videosAtOnce] stays 1 (one video of a list downloads at a time), and [vault] / [vaultPin]
 * stay "" until saving into a gfgLock vault arrives with gfgLock's inbox.
 */
@Serializable
data class DownloadOptions(
    val kind: String = "video",
    val vault: String = "",
    @SerialName("vault_pin") val vaultPin: String = "",
    @SerialName("max_height") val maxHeight: Int = 1080,
    val container: String = "mp4",
    @SerialName("codec_profile") val codecProfile: String = "balanced",
    @SerialName("audio_tracks") val audioTracks: String = "original",
    @SerialName("audio_langs") val audioLangs: List<String> = emptyList(),
    @SerialName("audio_format") val audioFormat: String = "mp3",
    @SerialName("audio_quality") val audioQuality: Int = FormatDefaults.DEFAULT_AUDIO_QUALITY,
    val cover: String = "square",
    val subtitles: String = "none",
    @SerialName("subtitle_format") val subtitleFormat: String = "srt",
    @SerialName("subtitle_langs") val subtitleLangs: String = "en.*",
    @SerialName("auto_subtitles") val autoSubtitles: Boolean = false,
    val lyrics: Boolean = true,
    @SerialName("lyrics_online") val lyricsOnline: Boolean = true,
    @SerialName("embed_thumbnail") val embedThumbnail: Boolean = false,
    @SerialName("embed_metadata") val embedMetadata: Boolean = false,
    @SerialName("embed_chapters") val embedChapters: Boolean = false,
    val sponsorblock: String = "off",
    @SerialName("sponsorblock_categories") val sponsorblockCategories: List<String> = listOf("sponsor", "selfpromo", "interaction"),
    @SerialName("filename_style") val filenameStyle: String = "title-quality",
    val fragments: Int = DownloadDefaults.AUTO_FRAGMENTS,
    @SerialName("limit_rate") val limitRate: Int = 0,
    val proxy: String = "",
    @SerialName("force_ipv4") val forceIpv4: Boolean = false,
    val items: String = "",
    @SerialName("live_from_start") val liveFromStart: Boolean = false,
    @SerialName("wait_for_video") val waitForVideo: Boolean = false,
    @SerialName("ignore_archive") val ignoreArchive: Boolean = false,
    @SerialName("section_start") val sectionStart: String = "",
    @SerialName("section_end") val sectionEnd: String = "",
    @SerialName("exact_cut") val exactCut: Boolean = false,
    @SerialName("split_chapters") val splitChapters: Boolean = false,
    @SerialName("save_photos") val savePhotos: Boolean = true,
    @SerialName("videos_at_once") val videosAtOnce: Int = 1,
    /** The very videos to download, for a mix: YouTube makes another one each time, so places in it mean nothing. */
    @SerialName("list_urls") val listUrls: List<String> = emptyList(),
) {
    /** Return this, or throw IllegalArgumentException naming the first value that can't be used. */
    fun validate(): DownloadOptions {
        require(kind in setOf("video", "audio", "photo")) { "Choose Video or Audio only as the type." }
        require(maxHeight in 0..10000) { gone("quality") }
        require(container in FormatDefaults.CONTAINERS) { gone("file type") }
        require(codecProfile in FormatDefaults.CODEC_PROFILES) { gone("compatibility setting") }
        require(audioFormat in FormatDefaults.AUDIO_FORMATS) { gone("audio format") }
        require(audioQuality in FormatDefaults.AUDIO_QUALITIES) { gone("audio quality") }
        require(cover in FormatDefaults.COVER_SHAPES) { gone("cover shape") }
        require(audioTracks in FormatDefaults.AUDIO_TRACK_MODES) { gone("audio track setting") }
        if (kind == "video" && audioTracks != "original") {
            require(audioLangs.isNotEmpty()) {
                "Choose at least one more audio language, or keep the original language only."
            }
            require(audioLangs.size <= MAX_AUDIO_TRACKS) { "Choose at most $MAX_AUDIO_TRACKS audio languages." }
            val bad = audioLangs.firstOrNull { !LANG_CODE.matches(it) }
            require(bad == null) {
                "\"$bad\" isn't a language code. Type short codes that look like es or pt-BR, separated by commas."
            }
            require(container in setOf("mp4", "mkv")) { "To keep more than one language, choose MP4 or MKV as the file type." }
        }
        require(subtitleFormat in FormatDefaults.SUBTITLE_FORMATS) { gone("subtitle file type") }
        require(subtitles in FormatDefaults.SUBTITLE_MODES) { gone("subtitle setting") }
        require(subtitles == "none" || LANGS.matches(subtitleLangs)) {
            "Type subtitle languages as short codes separated by commas, without spaces, such as en.*,ur."
        }
        require(sponsorblock in FormatDefaults.SPONSORBLOCK_MODES) { gone("SponsorBlock setting") }
        if (sponsorblock != "off") {
            require(sponsorblockCategories.isNotEmpty() && sponsorblockCategories.all { it in SPONSOR_CATEGORIES }) {
                "Pick at least one kind of part for SponsorBlock to mark or cut."
            }
        }
        require(filenameStyle in DownloadDefaults.FILENAME_STYLES) { gone("file name style") }
        require(fragments in 1..DownloadDefaults.MAX_FRAGMENTS) {
            "Parts at once must be from 1 to ${DownloadDefaults.MAX_FRAGMENTS}."
        }
        require(videosAtOnce in 1..DownloadDefaults.MAX_VIDEOS_AT_ONCE) {
            "Videos at once must be from 1 to ${DownloadDefaults.MAX_VIDEOS_AT_ONCE}."
        }
        require(limitRate >= 0) { "The speed limit can't be below zero." }
        if (proxy.isNotEmpty()) checkProxy(proxy)
        require(items.isEmpty() || ITEMS.matches(items)) {
            "Type the numbers of the videos to download, such as 1:5,8 (1 to 5, and 8)."
        }
        if (hasSection) {
            val (start, end) = section
            require(end == null || end > start) { "The part has to end after it starts." }
            require(!splitChapters) { "Download a part, or split the video into chapters, but not both at once." }
            require(!liveFromStart) { "A live stream can't be downloaded in part. Download it whole." }
        }
        return this
    }

    /** True when only part of the video downloads. */
    val hasSection: Boolean get() = sectionStart.isNotEmpty() || sectionEnd.isNotEmpty()

    /** The part's start and end in seconds; the end is null when it runs to the end of the video. */
    val section: Pair<Double, Double?>
        get() = (if (sectionStart.isNotEmpty()) parseTime(sectionStart) else 0.0) to
            (if (sectionEnd.isNotEmpty()) parseTime(sectionEnd) else null)

    /** The part as its file name says it: "1m23s-4m05s", or "1m23s-end". */
    val sectionLabel: String
        get() {
            val (start, end) = section
            return "${clockLabel(start)}-${if (end != null) clockLabel(end) else "end"}"
        }

    /** True when a video keeps dubbed audio tracks next to the original. */
    val multiAudio: Boolean get() = kind == "video" && audioTracks != "original" && audioLangs.isNotEmpty()

    /** True when the audio format has no bitrate to choose (FLAC, WAV, or the original stream). */
    val losslessAudio: Boolean get() = audioFormat in FormatDefaults.LOSSLESS_AUDIO

    /** The bitrate to encode with, in kbps: the one chosen, or the most every sound can have in this format. */
    val audioBitrate: Int get() = if (audioFormat == "opus") minOf(audioQuality, FormatDefaults.OPUS_MAX_QUALITY) else audioQuality

    /** True when both save the same file of a video to the same place. */
    fun sameChoices(other: DownloadOptions): Boolean =
        kind == other.kind && profile == other.profile && sectionStart == other.sectionStart && sectionEnd == other.sectionEnd && vault == other.vault

    /**
     * The archive suffix: "1080p" or "best" for MP4 video, "best-mkv" or "720p-webm" for the other file
     * types, "audio-mp3-320k" or "audio-flac" for audio; a part ends in "-part" and chapters in "-ch".
     */
    val profile: String
        get() {
            if (kind == "photo") return "photos"
            val base = if (kind == "audio") {
                if (losslessAudio) "audio-$audioFormat" else "audio-$audioFormat-${audioQuality}k"
            } else {
                val quality = if (maxHeight != 0) "${maxHeight}p" else "best"
                if (container == "mp4") quality else "$quality-$container"
            }
            return base + if (hasSection) "-part" else if (splitChapters) "-ch" else ""
        }

    /** The extension a download with these options ends in ("" when the site decides: Original audio). */
    val extension: String
        get() = when (kind) {
            "audio" -> mapOf("vorbis" to "ogg", "best" to "").getOrElse(audioFormat) { audioFormat }
            "photo" -> ""
            else -> container
        }

    /** A copy with some values replaced, validated. */
    fun withChanges(change: DownloadOptions.() -> DownloadOptions): DownloadOptions = change(this).validate()

    /** The options as JSON, as the desktop app's `to_dict` writes them. */
    fun toJson(): String = OPTIONS_JSON.encodeToString(serializer(), this)

    companion object {
        private val OPTIONS_JSON = Json { encodeDefaults = true; ignoreUnknownKeys = true }

        /**
         * Options from saved data: unknown keys are ignored, missing ones keep their defaults, and a value
         * of the wrong type is dropped (the desktop app's `from_dict`). Throws when a value can't be used.
         */
        fun fromJson(text: String): DownloadOptions {
            val data = runCatching { OPTIONS_JSON.parseToJsonElement(text) }.getOrNull() as? JsonObject ?: JsonObject(emptyMap())
            val defaults = OPTIONS_JSON.encodeToJsonElement(DownloadOptions()) as JsonObject
            val kept = data.filter { (key, value) -> defaults[key]?.let { sameType(it, value) } == true }
            return OPTIONS_JSON.decodeFromJsonElement<DownloadOptions>(JsonObject(defaults + kept)).validate()
        }

        private fun sameType(default: JsonElement, value: JsonElement): Boolean = when {
            default is JsonArray -> value is JsonArray && value.all { it is JsonPrimitive && it.isString }
            default !is JsonPrimitive || value !is JsonPrimitive -> false
            default.isString -> value.isString
            default.booleanOrNull != null -> !value.isString && value.booleanOrNull != null
            else -> !value.isString && value.booleanOrNull == null && value.longOrNull != null
        }
    }
}

/**
 * Seconds from a time typed as seconds ("90"), minutes and seconds ("1:30"), or with hours ("1:02:30");
 * the seconds may have a fraction ("1:30.5"). Throws IllegalArgumentException with what to type.
 */
fun parseTime(text: String): Double {
    val parts = text.trim().split(":")
    require(parts.size in 1..3 && TIME_SECONDS.matches(parts.last()) && parts.dropLast(1).all { TIME_LEAD.matches(it) }) {
        TIME_HELP
    }
    val numbers = parts.map { it.toDouble() }
    require(numbers.drop(1).none { it >= 60 }) { TIME_HELP }
    return numbers.fold(0.0) { seconds, number -> seconds * 60 + number }
}

/** A time for a file name, without colons: "45s", "1m23s", "1h02m03s". */
fun clockLabel(seconds: Double): String {
    val whole = seconds.toLong()
    val hours = whole / 3600
    val minutes = whole % 3600 / 60
    val secs = whole % 60
    return when {
        hours > 0 -> "${hours}h${"%02d".format(minutes)}m${"%02d".format(secs)}s"
        minutes > 0 -> "${minutes}m${"%02d".format(secs)}s"
        else -> "${secs}s"
    }
}

private val PROXY = Regex("^([A-Za-z][A-Za-z0-9+.-]*)://(?:[^@/?#]*@)?(\\[[^\\]]*]|[^:/?#]*)(?::([^/?#]*))?")

/** Return a proxy address yt-dlp accepts, or throw IllegalArgumentException. */
fun checkProxy(proxy: String): String {
    val match = PROXY.find(proxy)
    val scheme = match?.groupValues?.get(1)?.lowercase().orEmpty()
    val host = match?.groupValues?.get(2).orEmpty()
    require(scheme in PROXY_SCHEMES && host.isNotEmpty()) {
        "Type the proxy address with its port, such as http://proxy:8080 or socks5://proxy:1080."
    }
    val port = match!!.groupValues[3]
    require(port.isEmpty() || (port.all { it.isDigit() } && port.length <= 5 && port.toInt() <= 65535)) {
        "The proxy's port must be a number, such as 8080."
    }
    return proxy
}

/** A number as Python's "%g" writes it (six significant digits, no trailing zeros): 90.0 -> "90". */
fun pythonG(value: Double): String {
    if (value == 0.0) return "0"
    if (value.isInfinite()) return if (value > 0) "inf" else "-inf"
    val rounded = BigDecimal(value).round(MathContext(6))
    val exponent = rounded.precision() - rounded.scale() - 1
    if (exponent < -4 || exponent >= 6) {
        val mantissa = rounded.movePointLeft(exponent).stripTrailingZeros().toPlainString()
        val sign = if (exponent < 0) "-" else "+"
        return "${mantissa}e$sign${"%02d".format(abs(exponent))}"
    }
    return rounded.stripTrailingZeros().toPlainString()
}
