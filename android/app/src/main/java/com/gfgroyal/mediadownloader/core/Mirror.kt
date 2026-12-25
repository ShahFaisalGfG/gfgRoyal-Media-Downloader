package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/*
 * A video on an xHamster mirror (`gfgmd/core/public_pages.py`). yt-dlp doesn't know these sites, and finds only
 * the page's small fallback file; the page's own player reads a stream list, which the page preloads.
 */

private val HOSTS = setOf("allxh.blog", "www.allxh.blog", "xhopen.com", "www.xhopen.com")
private const val STREAM_HOST = "cdnsolutions.media"
private val VIDEO = Regex("/videos/([\\w-]+)/?")
private val PAGE_TAG = Regex("<(link|meta)\\b([^>]+)>", RegexOption.IGNORE_CASE)
private val ATTRIBUTE = Regex("([\\w:-]+)\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s\"'=<>]+))")
private val KEY_LINE = Regex("(?m)^#EXT-X-(?:SESSION-)?KEY:")

/** What a mirror's page says about its video: the stream list its player reads, its title, and its picture. */
data class MirrorPage(val playlist: String, val title: String, val picture: String)

/** The name of the video [url] shows; "" when it isn't a mirror's video page. */
fun mirrorVideo(url: String): String {
    val parts = urlSplit(url)
    if (parts.scheme != "https" || parts.hostname !in HOSTS) return ""
    return VIDEO.matchEntire(parts.path)?.groupValues?.get(1).orEmpty()
}

/** Read the page at [url]; null unless it preloads one stream list of the site's own. */
fun mirrorPage(url: String, html: String): MirrorPage? {
    val tags = PAGE_TAG.findAll(html).map { tag -> tag.groupValues[1].lowercase() to attributes(tag.groupValues[2]) }.toList()
    val playlist = tags.filter { (tag, values) ->
        tag == "link" && "preload" in values["rel"].orEmpty().lowercase().split(' ') && values["as"] == "fetch"
    }.mapNotNull { (_, values) -> values["href"]?.let { playlistAt(url, it) } }.distinct().singleOrNull() ?: return null
    fun about(name: String) = tags.firstOrNull { (tag, values) -> tag == "meta" && values["property"] == name }?.second?.get("content").orEmpty()
    return MirrorPage(playlist, about("og:title"), about("og:image"))
}

/** The video's details as yt-dlp's, from its [page] and the stream list there ([master]); null when the list is protected or names no sizes. */
fun infoFromMirror(url: String, page: MirrorPage, master: String): JsonObject? {
    if (!master.trimStart().startsWith("#EXTM3U") || KEY_LINE.containsMatchIn(master)) return null
    val formats = hlsFormats(master, page.playlist, 0.0)
    if (formats.none { "height" in it }) return null
    return buildJsonObject {
        put("id", mirrorVideo(url))
        put("title", page.title.ifEmpty { mirrorVideo(url) })
        put("thumbnail", page.picture)
        put("extractor", "generic")
        put("extractor_key", "Generic")
        put("webpage_url", url)
        put("formats", JsonArray(formats))
        put("http_headers", buildJsonObject { put("Referer", url) })
    }
}

private fun attributes(text: String): Map<String, String> = ATTRIBUTE.findAll(text).associate { found ->
    found.groupValues[1].lowercase() to unescape(found.groupValues.drop(2).firstOrNull(String::isNotEmpty).orEmpty()).trim()
}

private fun playlistAt(page: String, href: String): String? {
    val address = urlJoin(page, href)
    val parts = urlSplit(address)
    val ours = parts.hostname == STREAM_HOST || parts.hostname.endsWith(".$STREAM_HOST")
    return address.takeIf { ours && parts.scheme == "https" && '@' !in parts.netloc && parts.path.endsWith(".m3u8", ignoreCase = true) }
}
