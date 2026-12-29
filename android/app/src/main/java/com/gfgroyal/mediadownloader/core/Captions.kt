package com.gfgroyal.mediadownloader.core

import java.util.Locale

/*
 * Timed text (`gfgmd/core/captions.py`): SRT, WebVTT, and LRC parsed into cues, and LRC written. The
 * lyrics step turns a site's captions into a song's ".lrc" with them.
 */

/** How long the last lyric line (which has no next line to end it) stays current. */
private const val LAST_LINE_SECONDS = 6.0
private val TIMING = Regex("(?<start>(?:\\d+:)?\\d{1,2}:\\d{2}[.,]\\d{1,3})\\s*-->\\s*(?<end>(?:\\d+:)?\\d{1,2}:\\d{2}[.,]\\d{1,3})")
// Every "}" escaped: Android's regex engine (ICU) refuses a bare one.
private val TAG = Regex("<[^>]*>|\\{\\\\[^}]*\\}")
private val LRC_STAMP = Regex("^\\[(\\d{1,3}):(\\d{1,2}(?:[.:]\\d{1,3})?)]")
private val LRC_WORD = Regex("<\\d{1,3}:\\d{1,2}(?:[.:]\\d{1,3})?>")
private val LRC_OFFSET = Regex("^\\[offset:\\s*([+-]?\\d+)]", RegexOption.IGNORE_CASE)
private val BLOCKS = Regex("\\r?\\n\\s*\\r?\\n")
private val SPACES = Regex("[ \\t]+")
private val ENTITY = Regex("&(#[xX][0-9a-fA-F]+|#\\d+|[A-Za-z]+);")
private val NAMED = mapOf("amp" to "&", "lt" to "<", "gt" to ">", "quot" to "\"", "apos" to "'", "nbsp" to " ")

/** One caption or lyric line shown from [start] to [end] seconds. */
data class Cue(val start: Double, val end: Double, val text: String)

/** Seconds from "1:02:03.456", "02:03,456", or "2:03.4". */
fun clock(value: String): Double = value.replace(',', '.').split(':').fold(0.0) { seconds, part -> seconds * 60 + part.toDouble() }

/** HTML character references as text (the common ones; Python's html.unescape). */
internal fun unescape(text: String): String = ENTITY.replace(text) { match ->
    val body = match.groupValues[1]
    fun character(code: Int?) = code?.takeIf(Character::isValidCodePoint)?.let { String(Character.toChars(it)) }
    when {
        body.startsWith("#x") || body.startsWith("#X") -> character(body.drop(2).toIntOrNull(16))
        body.startsWith("#") -> character(body.drop(1).toIntOrNull())
        else -> NAMED[body]
    } ?: match.value
}

/** Caption text without markup, entities, or extra spaces. */
private fun cleanText(text: String): String = SPACES.replace(unescape(TAG.replace(text, "")), " ").trim()

/**
 * SRT or WebVTT cues: a "start --> end" line followed by text lines, blocks split by blank lines. Rolling
 * auto-captions repeat the previous line at the top of each block; such a block keeps only what is new.
 */
fun parseTimedBlocks(text: String): List<Cue> {
    val cues = mutableListOf<Cue>()
    for (block in BLOCKS.split(text.replace("\uFEFF", ""))) {
        val lines = block.lines()
        for ((position, line) in lines.withIndex()) {
            val match = TIMING.find(line) ?: continue
            var body = lines.drop(position + 1).map(::cleanText).filter { it.isNotEmpty() }
            if (cues.isNotEmpty() && body.isNotEmpty() && body[0] == cues.last().text.lines().last() && body.size > 1) body = body.drop(1)
            val words = body.joinToString("\n")
            if (words.isNotEmpty() && !(cues.isNotEmpty() && cues.last().text == words)) {
                cues.add(Cue(clock(match.groups["start"]!!.value), clock(match.groups["end"]!!.value), words))
            }
            break
        }
    }
    return cues.sortedBy { it.start }
}

/** LRC lyric lines; a line may carry several time stamps, and word timings are dropped. */
fun parseLrc(text: String): List<Cue> {
    var offset = 0.0
    val timed = mutableListOf<Pair<Double, String>>()
    for (raw in text.replace("\uFEFF", "").lines()) {
        var line = raw.trim()
        val shift = LRC_OFFSET.find(line)
        if (shift != null) {
            offset = shift.groupValues[1].toInt() / 1000.0
            continue
        }
        val stamps = mutableListOf<Double>()
        while (true) {
            val match = LRC_STAMP.find(line) ?: break
            stamps.add(match.groupValues[1].toInt() * 60 + match.groupValues[2].replace(':', '.').toDouble())
            line = line.substring(match.range.last + 1)
        }
        if (stamps.isEmpty()) continue // metadata such as [ar:Artist], or an untimed line
        val words = cleanText(LRC_WORD.replace(line, ""))
        stamps.forEach { timed.add(maxOf(0.0, it - offset) to words) }
    }
    timed.sortBy { it.first }
    return timed.mapIndexed { position, (start, words) ->
        Cue(start, if (position + 1 < timed.size) timed[position + 1].first else start + LAST_LINE_SECONDS, words)
    }
}

/** True when the text has at least one timed lyric line. */
fun isSyncedLrc(text: String): Boolean = text.lines().any { LRC_STAMP.containsMatchIn(it.trim()) }

private fun stamp(seconds: Double): String {
    val value = maxOf(0.0, seconds)
    val minutes = (value / 60).toInt()
    return String.format(Locale.US, "[%02d:%05.2f]", minutes, value - minutes * 60)
}

/** An LRC document: ID tags, then one timed line per cue (multi-line cues joined with " / "). */
fun toLrc(cues: List<Cue>, title: String = "", artist: String = "", album: String = "", length: Double = 0.0): String {
    val lines = mutableListOf<String>()
    for ((tag, value) in listOf("ti" to title, "ar" to artist, "al" to album)) {
        if (value.isNotEmpty()) lines.add("[$tag:${value.replace('[', '(').replace(']', ')')}]")
    }
    if (length > 0) lines.add(String.format(Locale.US, "[length:%02d:%02d]", length.toInt() / 60, length.toInt() % 60))
    cues.forEach { lines.add(stamp(it.start) + it.text.replace("\n", " / ")) }
    return lines.joinToString("\n") + "\n"
}

/** The cue text as plain lines, for an unsynced lyrics tag. */
fun plainText(cues: List<Cue>): String = cues.filter { it.text.isNotEmpty() }.joinToString("\n") { it.text }
