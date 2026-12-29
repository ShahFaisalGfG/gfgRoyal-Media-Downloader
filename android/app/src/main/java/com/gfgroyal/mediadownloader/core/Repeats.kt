package com.gfgroyal.mediadownloader.core

/*
 * A link downloaded before: whether the file it left is the one asked for now (`gfgmd/core/repeats.py`).
 * The Library keeps no quality, so a video's is read from its file's name.
 */

private val QUALITY_IN_NAME = Regex("""\((\d{3,4})p\)""")

/** The quality a video's file is named with ("Talk (720p).mp4"); 0 for none. */
fun qualityIn(fileName: String): Int = QUALITY_IN_NAME.find(fileName)?.groupValues?.get(1)?.toInt() ?: 0

/**
 * True when downloading with [options] would give the file [name] of this [kind] again. [madeWith] are the choices
 * its own download was made with (null once that is off the list), and [offered] the qualities the link has, when known.
 */
fun sameFile(kind: String, name: String, options: DownloadOptions, madeWith: DownloadOptions?, offered: List<Int> = emptyList()): Boolean {
    if (options.vault.isNotEmpty() || kind != options.kind) return false
    if (madeWith != null && options.sameChoices(madeWith)) return true
    val parts = options.hasSection || options.splitChapters || madeWith?.hasSection == true || madeWith?.splitChapters == true
    if (parts || options.extension.isEmpty() || name.substringAfterLast('.', "").lowercase() != options.extension) return false
    if (kind == "audio") return madeWith == null // its quality isn't known any more
    val height = heightOf(options.maxHeight, offered)
    return height > 0 && qualityIn(name) == height
}

/** The quality a video would be saved in; 0 when it isn't known. */
private fun heightOf(limit: Int, offered: List<Int>): Int =
    if (offered.isEmpty()) limit else offered.filter { limit == 0 || it <= limit }.maxOrNull() ?: offered.min()

/** What the file is, after "Already downloaded": "in 720p MP4", "as MP3". */
fun savedAs(kind: String, name: String): String {
    val form = name.substringAfterLast('.', "").uppercase()
    val height = qualityIn(name)
    return if (kind == "video" && height > 0) "in ${height}p $form" else "as $form"
}
