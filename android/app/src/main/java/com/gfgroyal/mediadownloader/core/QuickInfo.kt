package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject

/*
 * A YouTube link's title, channel, and thumbnail in about a second, from YouTube's oEmbed page
 * (`gfgmd/core/quick_info.py`). The link sheet shows them, and can download, while yt-dlp reads the
 * qualities and entries, which takes several seconds. Other sites wait for yt-dlp.
 */

const val OEMBED_URL = "https://www.youtube.com/oembed"
const val OEMBED_MAX_BYTES = 64 * 1024

/** What a link is, before its details are read. */
data class QuickInfo(val title: String, val uploader: String, val thumbnail: String)

/** The oEmbed address to ask about [url], or "" when oEmbed doesn't cover it (a channel, another site). */
fun oembedUrl(source: Source, url: String): String =
    if (source.site == "youtube" && source.kind in setOf("video", "short", "playlist")) {
        "$OEMBED_URL?${urlEncode(listOf("url" to url, "format" to "json"))}"
    } else {
        ""
    }

/** The quick details in oEmbed's answer; null when it names no title. */
fun quickInfoFrom(data: JsonObject): QuickInfo? {
    val title = data["title"].text().trim()
    if (title.isEmpty()) return null
    val thumbnail = data["thumbnail_url"].text()
    return QuickInfo(title, data["author_name"].text().trim(), if (thumbnail.startsWith("https://")) thumbnail else "")
}

/** "@name · Videos" from a channel link, which oEmbed doesn't cover; null for a channel named only by ID. */
fun channelTitle(source: Source): QuickInfo? {
    if (source.site != "youtube" || source.kind != "channel") return null
    val handle = source.sourceId.substringBefore('/')
    if (!handle.startsWith("@")) return null
    val tab = CHANNEL_TABS[source.tab].orEmpty()
    return QuickInfo(if (tab.isNotEmpty()) "$handle · $tab" else handle, "", "")
}
