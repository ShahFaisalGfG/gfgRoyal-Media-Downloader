package com.gfgroyal.mediadownloader.data

/**
 * The songs a play starts: the playable ones among [items] (songs saved on the phone, not in a vault),
 * in the order shown, once each, and where [start] sits among them (0 when it isn't one of them).
 */
fun playQueue(items: List<LibraryItem>, start: LibraryItem): Pair<List<LibraryItem>, Int> {
    val songs = items.filter { it.kind == "audio" && it.uri.isNotEmpty() }.distinctBy { it.id }
    val queue = if (songs.any { it.id == start.id } || start.kind != "audio" || start.uri.isEmpty()) songs else listOf(start) + songs
    return queue to queue.indexOfFirst { it.id == start.id }.coerceAtLeast(0)
}

/** The videos the video player steps through with next and previous: saved videos, newest first. */
fun videoQueue(items: List<LibraryItem>): List<LibraryItem> =
    items.filter { it.kind == "video" && it.uri.isNotEmpty() }.sortedWith(compareByDescending<LibraryItem> { it.createdAt }.thenByDescending { it.id })
