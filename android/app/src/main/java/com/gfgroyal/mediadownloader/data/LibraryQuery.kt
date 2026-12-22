package com.gfgroyal.mediadownloader.data

/** The Library's kind pill: everything, or one kind ("video", "audio", "image"). */
const val KIND_ALL = "all"

/** How the Library is ordered. */
enum class LibrarySort(val label: String) { Newest("Newest first"), Oldest("Oldest first"), Name("Name"), Size("Largest first") }

/**
 * The Library as shown: [items] of one [kind] (or all), whose title or file name holds [query], in
 * [sort] order. Ties keep the newer item first, so the order never jumps.
 */
fun libraryView(items: List<LibraryItem>, kind: String, sort: LibrarySort, query: String): List<LibraryItem> {
    val words = query.trim().lowercase()
    val kept = items.filter { item ->
        (kind == KIND_ALL || item.kind == kind) &&
            (words.isEmpty() || words in item.title.lowercase() || words in item.displayName.lowercase())
    }
    val newest = compareByDescending<LibraryItem> { it.createdAt }.thenByDescending { it.id }
    return when (sort) {
        LibrarySort.Newest -> kept.sortedWith(newest)
        LibrarySort.Oldest -> kept.sortedWith(compareBy<LibraryItem> { it.createdAt }.thenBy { it.id })
        LibrarySort.Name -> kept.sortedWith(compareBy<LibraryItem, String>(String.CASE_INSENSITIVE_ORDER) { it.title }.then(newest))
        LibrarySort.Size -> kept.sortedWith(compareByDescending<LibraryItem> { it.size }.then(newest))
    }
}
