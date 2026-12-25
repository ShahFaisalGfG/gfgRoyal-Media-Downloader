package com.gfgroyal.mediadownloader.core

import kotlin.math.roundToInt

/*
 * The players' decisions that need no Android: which lyric line is current, where a video resumes,
 * how high its picture is above the queue, and the volume a swipe sets and shows.
 */

/**
 * The lyric line to show at [seconds] into the song: the last line that has started, or -1 before the
 * first. Lines that share a time (a translation under its line) count as one, so the first of them is
 * current; the .lrc's [offset:] tag is already applied by [parseLrc].
 */
fun currentLine(cues: List<Cue>, seconds: Double): Int {
    var low = 0
    var high = cues.size - 1
    var found = -1
    while (low <= high) {
        val middle = (low + high) / 2
        if (cues[middle].start <= seconds) {
            found = middle
            low = middle + 1
        } else {
            high = middle - 1
        }
    }
    while (found > 0 && cues[found - 1].start == cues[found].start) found--
    return found
}

/** A video watched for less than this starts over rather than resuming. */
const val RESUME_MIN_MS = 5_000L

/** A video stopped this close to its end counts as watched, and starts over next time. */
const val RESUME_END_MS = 10_000L

/**
 * Where a video starts: at [savedMs] (where it was left), unless that was right at the start or close to
 * the end of its [durationMs] (0 when not known yet), when it starts from the beginning.
 */
fun resumeFrom(savedMs: Long, durationMs: Long): Long = when {
    savedMs < RESUME_MIN_MS -> 0
    durationMs > 0 && savedMs > durationMs - RESUME_END_MS -> 0
    else -> savedMs
}

/** Whether a position is worth keeping when the player stops: the same rule as [resumeFrom]. */
fun keepPosition(positionMs: Long, durationMs: Long): Boolean = resumeFrom(positionMs, durationMs) > 0

/** The most of the window's height a tall video takes while the queue shows under it. */
private const val TALL_PICTURE = 0.55f

/**
 * How high the picture above the queue is, [width] across in a window [height] high, for a video of
 * [aspect] (its width over its height; 0 when not known yet): never lower than 16:9, so a wider video
 * keeps its bars, and with a tall one there is still room for the queue.
 */
fun pictureHeight(width: Float, height: Float, aspect: Float): Float {
    val lowest = width * 9 / 16
    val own = if (aspect > 0) width / aspect else lowest
    return own.coerceIn(lowest, maxOf(lowest, height * TALL_PICTURE)).coerceAtMost(height)
}

/**
 * Whether a phone turned [degrees] clockwise is held upright (true) or on its side (false); null
 * between the two, upside down, or lying flat (below zero).
 */
fun heldUpright(degrees: Int): Boolean? = when (degrees) {
    in 0..30, in 330..359 -> true
    in 60..120, in 240..300 -> false
    else -> null
}

/** The language choices for the video player: the phone's own, or a fixed one (ISO 639-1 codes). */
const val LANGUAGE_PHONE = "phone"

/** The audio choice that leaves the video's own (default) track playing. */
const val LANGUAGE_ORIGINAL = ""

val PLAYER_LANGUAGES = listOf(
    "en" to "English", "ar" to "Arabic", "zh" to "Chinese", "fr" to "French", "de" to "German", "hi" to "Hindi",
    "id" to "Indonesian", "it" to "Italian", "ja" to "Japanese", "ko" to "Korean", "pt" to "Portuguese",
    "ru" to "Russian", "es" to "Spanish", "tr" to "Turkish", "ur" to "Urdu",
)

/**
 * What the video player picks when a video has more than one audio or subtitle track: the audio in
 * [audioLanguage] (null keeps the video's own), subtitles in [subtitleLanguage] (null: the first saved
 * ones), and whether subtitles show at all.
 */
data class TrackPreference(val audioLanguage: String?, val subtitleLanguage: String?, val subtitlesOn: Boolean)

/**
 * The player's track choice from the Settings values: [subtitles] "on" or "off", and each language
 * [LANGUAGE_PHONE] (the phone's [phoneLanguage]), [LANGUAGE_ORIGINAL] (no preference), or a code.
 */
fun trackPreference(subtitles: String, subtitleLanguage: String, audioLanguage: String, phoneLanguage: String): TrackPreference {
    fun resolve(choice: String): String? = when (choice) {
        LANGUAGE_ORIGINAL -> null
        LANGUAGE_PHONE -> phoneLanguage.lowercase().ifEmpty { null }
        else -> choice
    }
    return TrackPreference(resolve(audioLanguage), resolve(subtitleLanguage), subtitles != "off")
}

/** The phone's volume step nearest to [level], where a swipe has got to: phones have few steps, often 15. */
fun volumeStep(level: Float, max: Int): Int = level.roundToInt().coerceIn(0, max)

/** The phone's volume step as the percentage of its [max] that the player shows. */
fun volumePercent(step: Int, max: Int): Int = if (max <= 0) 0 else (step * 100f / max).roundToInt()
