package com.gfgroyal.mediadownloader.data

/**
 * Files another app opens in the built-in viewer and players, as Library items that aren't in the
 * Library: their ids are below zero, so nothing looks them up, and their place in the list is kept.
 */
class OutsideFiles(val items: List<LibraryItem>, val start: Int)

/** True for a file that came from another app, which can't be shared or deleted from here and isn't remembered. */
val LibraryItem.isOutside: Boolean get() = id < 0

/**
 * The files at [uris] named [names], starting at [opened]; null when [mime] isn't a picture, video, or
 * song. [opened] is always among them, whatever [uris] holds.
 */
fun outsideFiles(opened: String, mime: String, uris: List<String>, names: List<String>): OutsideFiles? {
    val kind = mime.substringBefore('/').takeIf { it in setOf("image", "video", "audio") } ?: return null
    val named = uris.size == names.size
    val all = if (opened in uris) uris else listOf(opened)
    val items = all.mapIndexed { index, uri ->
        val name = if (named && opened in uris) names[index] else uri.substringAfterLast('/').substringAfterLast("%2F")
        LibraryItem(
            id = -1L - index, jobId = -1, title = name.substringBeforeLast('.').ifEmpty { name }, uri = uri, displayName = name, folder = "",
            // The opened file's type is known; the others are of its kind, and the players find out the rest.
            mime = if (uri == opened) mime else "", size = -1, kind = kind,
        )
    }
    return OutsideFiles(items, all.indexOf(opened))
}
