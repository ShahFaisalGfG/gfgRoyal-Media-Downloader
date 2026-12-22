package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject

/*
 * Search YouTube or YouTube Music (`gfgmd/core/search.py`): the yt-dlp command, and its results as they
 * arrive. Videos come from YouTube's own search (title, channel, length, views, thumbnail); songs come
 * from YouTube Music's song results, which give only a title, so the thumbnail is the video's own.
 */

/** Results on the first search, and after "More results". */
const val FIRST_RESULTS = 20
const val MORE_RESULTS = 50
const val MAX_QUERY = 200

/** One video or song a search found. */
data class SearchResult(
    val id: String,
    val title: String,
    val url: String,
    val thumbnail: String,
    val channel: String = "",
    val duration: Double = 0.0,
    val views: Long = 0,
    val liveStatus: String = "",
)

/** The words as searched: single spaces, at most [MAX_QUERY] characters. */
fun cleanQuery(query: String): String = query.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ").take(MAX_QUERY)

/** What yt-dlp is given: "ytsearchN:words" for videos, YouTube Music's song search for songs. */
fun searchTarget(query: String, music: Boolean, limit: Int): String {
    val words = cleanQuery(query)
    return if (music) "https://music.youtube.com/search?q=${quotePlus(words)}#songs" else "ytsearch$limit:$words"
}

/** Read the first [limit] results flat, one marked line each, as a list read does (see [listCommand]). */
fun searchCommand(query: String, music: Boolean, limit: Int, tools: ToolSet, cacheDir: String,
                  options: DownloadOptions? = null, marker: String = MARKER): List<String> {
    val command = listCommand(searchTarget(query, music, limit), tools, cacheDir, null, options, marker)
    val split = command.indexOf("--")
    return command.take(split) + listOf("--playlist-items", "1:$limit") + command.drop(split)
}

/** One listed entry as a result; null for one without an ID (a channel or a playlist row). */
fun resultFrom(data: JsonObject, music: Boolean): SearchResult? {
    val id = data["id"].text()
    if (id.isEmpty() || data["_type"].text().ifEmpty { "url" } !in setOf("url", "video")) return null
    val site = if (music) "https://music.youtube.com" else "https://www.youtube.com"
    return SearchResult(
        id = id,
        title = data["title"].text().ifEmpty { "Untitled" },
        url = "$site/watch?v=$id",
        thumbnail = pickThumbnail(data).ifEmpty { "https://i.ytimg.com/vi/$id/hqdefault.jpg" },
        channel = data["channel"].text().ifEmpty { data["uploader"].text() },
        duration = data["duration"].number() ?: 0.0,
        views = data["view_count"].integer() ?: 0,
        liveStatus = data["live_status"].text(),
    )
}

/** True when the box holds words to search rather than a link to read. */
fun isSearch(text: String): Boolean = text.isNotBlank() && findLink(text).isEmpty()
