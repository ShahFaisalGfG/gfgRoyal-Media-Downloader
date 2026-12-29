package com.gfgroyal.mediadownloader.core

/** The choices a download offers, as `gfgmd/config/defaults.py` lists them (label, value). */
object FormatDefaults {
    val HEIGHT_OPTIONS = listOf(
        "Best" to 0, "2160p (4K)" to 2160, "1440p" to 1440, "1080p" to 1080,
        "720p" to 720, "480p" to 480, "360p" to 360,
    )
    val CONTAINER_OPTIONS = listOf(
        "MP4" to "mp4", "MKV" to "mkv", "WebM" to "webm",
    )
    val CONTAINERS = CONTAINER_OPTIONS.map { it.second }
    val CODEC_OPTIONS = listOf(
        "Plays everywhere (older devices too)" to "compatible",
        "Balanced (highest resolution first)" to "balanced",
        "Best quality (not for older devices)" to "best",
    )
    val CODEC_PROFILES = CODEC_OPTIONS.map { it.second }
    val AUDIO_TRACK_MODES = listOf("original", "languages", "all")
    val AUDIO_OPTIONS = listOf(
        "MP3" to "mp3", "M4A" to "m4a", "Opus" to "opus", "OGG" to "vorbis",
        "FLAC" to "flac", "WAV" to "wav",
        "Original" to "best",
    )
    val AUDIO_FORMATS = AUDIO_OPTIONS.map { it.second }
    /** Formats where a bitrate means nothing: lossless ones, and the site's own stream. */
    val LOSSLESS_AUDIO = setOf("flac", "wav", "best")
    val AUDIO_QUALITY_OPTIONS = listOf(
        "320 kbps" to 320, "256 kbps" to 256, "192 kbps" to 192, "160 kbps" to 160,
        "128 kbps" to 128, "96 kbps" to 96, "64 kbps" to 64,
    )
    val AUDIO_QUALITIES = AUDIO_QUALITY_OPTIONS.map { it.second }

    // Sound with one channel can't have as high a bitrate: the Opus encoder refuses one above this,
    // and Vorbis is asked for these quality levels, about the same bitrates in stereo.
    const val OPUS_MAX_QUALITY = 256
    val VORBIS_LEVELS = mapOf(320 to 9, 256 to 8, 192 to 6, 160 to 5, 128 to 4, 96 to 2, 64 to 0)

    const val DEFAULT_AUDIO_QUALITY = 320
    val COVER_SHAPES = listOf("square", "original")
    val SUBTITLE_OPTIONS = listOf(
        "Off" to "none", "Inside the video" to "embed", "As separate files" to "sidecar",
        "Inside the video and as files" to "both",
    )
    val SUBTITLE_MODES = SUBTITLE_OPTIONS.map { it.second }
    val SUBTITLE_FORMATS = listOf("srt", "vtt")
    val SPONSORBLOCK_MODES = listOf("off", "mark", "remove")
    val SPONSORBLOCK_CATEGORIES = listOf(
        "Sponsor" to "sponsor", "Self promotion" to "selfpromo", "Interaction reminder" to "interaction",
        "Intro" to "intro", "Outro" to "outro", "Preview or recap" to "preview", "Filler" to "filler",
        "Non-music section" to "music_offtopic",
    )
}

/** Queue, speed, and retry defaults (`DownloadDefaults` in the desktop app). */
/** The app's colours, as `gfgmd/config/defaults.py` ThemeDefaults offers them; "system" follows the phone. */
object ThemeDefaults {
    const val DEFAULT_THEME = "system"
    val OPTIONS = listOf("System (follow the phone)" to "system", "Light" to "light", "Dark" to "dark")
    val SUPPORTED_THEMES = OPTIONS.map { it.second }
}

object DownloadDefaults {
    const val AUTO_FRAGMENTS = 8
    const val MAX_FRAGMENTS = 16
    const val MAX_VIDEOS_AT_ONCE = 4
    const val RETRY_DELAY = 10
    const val MAX_RETRY_DELAY = 300
    val FILENAME_STYLES = listOf("title-quality", "title", "date-title", "index-title")
}
