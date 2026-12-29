package com.gfgroyal.mediadownloader.ui

import com.gfgroyal.kit.DOT
import com.gfgroyal.mediadownloader.core.PHASE_DOWNLOAD
import com.gfgroyal.mediadownloader.core.PHASE_WAIT
import com.gfgroyal.mediadownloader.core.Snapshot
import java.util.Locale
import kotlin.math.roundToInt

/** A size in bytes as people read it: "820 KB", "3.4 MB", "1.2 GB". */
fun formatBytes(bytes: Long): String {
    if (bytes < 1024) return "$bytes B"
    val units = listOf("KB", "MB", "GB", "TB")
    var value = bytes / 1024.0
    var unit = 0
    while (value >= 1024 && unit < units.lastIndex) {
        value /= 1024
        unit++
    }
    return if (value >= 100 || unit == 0) "${value.roundToInt()} ${units[unit]}" else String.format(Locale.US, "%.1f %s", value, units[unit])
}

/** A length of time: "45 s", "3:07", "1:02:03". */
fun formatDuration(seconds: Double): String {
    val whole = seconds.roundToInt().coerceAtLeast(0)
    val hours = whole / 3600
    val minutes = whole % 3600 / 60
    val secs = whole % 60
    return when {
        hours > 0 -> String.format(Locale.US, "%d:%02d:%02d", hours, minutes, secs)
        minutes > 0 -> String.format(Locale.US, "%d:%02d", minutes, secs)
        else -> "$secs s"
    }
}

/**
 * How far the step a download is on has got, from 0 to 1: the conversion while FFmpeg works, else the
 * file being downloaded; null while that isn't known. The card's bar and its line both show this one
 * value, so they never disagree.
 */
fun Snapshot.shownFraction(): Double? = when {
    phase == PHASE_WAIT || waitsForBytes -> null
    convertFraction >= 0 -> convertFraction
    phase == PHASE_DOWNLOAD && measured -> itemFraction
    else -> null
}

/** True from a download's start until its first bytes arrive: it is "Starting", whatever yt-dlp calls it. */
private val Snapshot.waitsForBytes: Boolean get() = phase == PHASE_DOWNLOAD && downloaded == 0L && stage == "Downloading"

/** True once it is known how far the file is: by its size, or by its pieces when the site doesn't give one. */
private val Snapshot.measured: Boolean get() = if (total > 0) !sizeGuessed else fragment.isNotEmpty()

/** "205 of 606 MB", or "205 MB downloaded" when the whole size isn't known. */
private fun Snapshot.sizes(): String =
    if (total > 0 && !sizeGuessed) bytesOf(downloaded, total, approx = sizeApprox) else "${formatBytes(downloaded)} downloaded"

/** [fraction] as the whole percent people read: "34". */
fun percentOf(fraction: Double): Int = (fraction.coerceIn(0.0, 1.0) * 100).roundToInt()

/**
 * One line on how a download is going, for its row and the notification: "2 of 4 • Downloading
 * 45% • 3.2 MB of 7.1 MB • 1.2 MB/s • 12 s left", "Converting to MP3 • 40%", or a wait and its reason.
 */
fun Snapshot?.describe(): String {
    if (this == null) return "Starting"
    val parts = mutableListOf<String>()
    if (itemCount > 1 && itemIndex > 0) parts += "$itemIndex of $itemCount"
    when {
        waitsForBytes -> parts += "Starting"
        phase == PHASE_WAIT -> {
            parts += stage
            if (reason.isNotEmpty()) parts += reason
        }
        convertFraction >= 0 -> parts += "$stage ${percentOf(convertFraction)}%"
        phase == PHASE_DOWNLOAD && measured -> {
            parts += "$stage ${percentOf(itemFraction)}%"
            parts += sizes()
            if (speed > 0) parts += "${formatBytes(speed.toLong())}/s"
            if (eta >= 0) parts += "${formatDuration(eta.toDouble())} left"
        }
        phase == PHASE_DOWNLOAD && downloaded > 0 -> {
            parts += stage
            parts += sizes()
            if (speed > 0) parts += "${formatBytes(speed.toLong())}/s"
        }
        else -> parts += stage
    }
    return parts.joinToString(DOT)
}

/** Two sizes as one: "205 of 606 MB" when they share a unit, else "820 KB of 1.2 GB"; "~606 MB" when the total is an estimate. */
fun bytesOf(done: Long, total: Long, approx: Boolean = false): String {
    val a = formatBytes(done)
    val b = (if (approx) "~" else "") + formatBytes(total)
    val unit = b.substringAfterLast(' ')
    return if (a.substringAfterLast(' ') == unit) "${a.substringBeforeLast(' ')} of $b" else "$a of $b"
}

/**
 * The download card's status, numbers first (its bar says it is
 * downloading): "34% • 205 of 606 MB • 12.9 MB/s • 30 s left", "2 of 4 • 34% • ...", "40% • Converting
 * to MP3", or a wait and its reason. The percent is [shownFraction], the same value as the bar.
 */
fun Snapshot.cardLine(): String {
    val parts = mutableListOf<String>()
    if (itemCount > 1 && itemIndex > 0) parts += "$itemIndex of $itemCount"
    val fraction = shownFraction()
    when {
        waitsForBytes -> parts += "Starting"
        phase == PHASE_WAIT -> {
            parts += stage
            if (reason.isNotEmpty()) parts += reason
        }
        convertFraction >= 0 -> {
            parts += "${percentOf(convertFraction)}%"
            parts += stage
        }
        fraction != null -> {
            parts += "${percentOf(fraction)}%"
            parts += sizes()
            if (speed > 0) parts += "${formatBytes(speed.toLong())}/s"
            if (eta >= 0) parts += "${formatDuration(eta.toDouble())} left"
        }
        phase == PHASE_DOWNLOAD && downloaded > 0 -> {
            parts += sizes()
            if (speed > 0) parts += "${formatBytes(speed.toLong())}/s"
        }
        else -> parts += stage
    }
    return parts.joinToString(DOT)
}

