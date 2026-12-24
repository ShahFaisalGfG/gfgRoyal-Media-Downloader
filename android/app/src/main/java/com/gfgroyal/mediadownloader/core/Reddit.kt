package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/*
 * A public Reddit post without an account. Reddit answers yt-dlp's request for a post with "blocked"
 * unless it is signed in, but its embed page, which it makes for other sites to show a post, says what the
 * post holds, and its video and picture servers are open to everyone.
 */

private val POST_PATH = Regex("^/(?:(?:r|u|user)/([\\w-]+)/)?comments/(\\w+)")
private val SHORT_PATH = Regex("^/(?:gallery/)?(\\w+)/?$")
private val VIDEO_PATH = Regex("^/(\\w+)")
private val POST_DATA = Regex("\\{\"post\":(\\{[^{}]*\\})")
private val PERMALINK = Regex("https://www\\.reddit\\.com(/(?:r|user)/[\\w-]+/comments/\\w+/[^\"'?&<\\s]*)")
private val PICTURE = Regex("https://(?:i|preview)\\.redd\\.it/([\\w-]+\\.(?:jpe?g|png|gif|webp))", RegexOption.IGNORE_CASE)
private val PICTURE_NAME = Regex("[A-Za-z0-9]+\\.\\w+$")

/** A Reddit link: a post ([id], in [community] when the link names it), or a video on its own ([video]). */
data class RedditLink(val id: String = "", val community: String = "", val video: String = "")

/** What [url] names on Reddit; null for a share link ("/r/x/s/..."), which only Reddit can turn into its post. */
fun redditLink(url: String): RedditLink? {
    val parts = urlSplit(url)
    val host = parts.hostname
    if (host == "v.redd.it") return VIDEO_PATH.find(parts.path)?.let { RedditLink(video = it.groupValues[1]) }
    POST_PATH.find(parts.path)?.let { return RedditLink(it.groupValues[2], it.groupValues[1]) }
    if (host == "redd.it" || parts.path.startsWith("/gallery/")) return SHORT_PATH.find(parts.path)?.let { RedditLink(it.groupValues[1]) }
    return null
}

/** The page Reddit serves for showing a post on another site. It takes any community's name. */
fun redditEmbed(id: String, community: String): String = "https://embed.reddit.com/r/${community.ifEmpty { "reddit" }}/comments/$id/?embed=true"

/** Reddit's oEmbed answer for a post: its title and who posted it. */
fun redditOembed(id: String, community: String): String =
    "https://www.reddit.com/oembed?url=https://www.reddit.com/r/${community.ifEmpty { "reddit" }}/comments/$id/"

/** Where a video hosted by Reddit lists its streams. */
fun redditStreams(video: String): String = "https://v.redd.it/$video/DASHPlaylist.mpd"

/**
 * What a post holds: a [video] on v.redd.it, [pictures], or a [link] to another site. [page] is the post's
 * own address, whose community the embed page needs before it shows a gallery.
 */
data class RedditPost(val page: String, val video: String = "", val pictures: List<String> = emptyList(), val link: String = "", val gallery: Boolean = false)

/** The post an embed page shows; null when it shows none (it was removed, or its community is private). */
fun redditPost(html: String): RedditPost? {
    val text = html.replace("&quot;", "\"").replace("&amp;", "&")
    val post = POST_DATA.find(text)?.let { runCatching { STRICT_JSON.parseToJsonElement(it.groupValues[1]) }.getOrNull().obj } ?: return null
    val url = post["url"].text()
    val page = PERMALINK.find(text)?.let { "https://www.reddit.com${it.groupValues[1]}" }.orEmpty()
    val parts = urlSplit(url)
    return when {
        parts.hostname == "v.redd.it" -> RedditPost(page, video = parts.path.trim('/').substringBefore('/'))
        parts.hostname == "i.redd.it" -> RedditPost(page, pictures = listOf(url))
        post["type"].text() == "gallery" -> RedditPost(page, gallery = true, pictures = PICTURE.findAll(text)
            // "a-title-v0-<name>.png" is a smaller copy of <name>.png.
            .mapNotNull { PICTURE_NAME.find(it.groupValues[1])?.value }.distinct().map { "https://i.redd.it/$it" }.toList())
        parts.hostname.endsWith("reddit.com") || parts.hostname.isEmpty() -> RedditPost(page)
        else -> RedditPost(page, link = url)
    }
}

/** A post's details as yt-dlp's, for [parseInfo] and for downloading without reading the post again. */
fun infoFromReddit(link: RedditLink, post: RedditPost, about: QuickInfo?, formats: List<JsonObject>, seconds: Double, thumbnail: String): JsonObject = buildJsonObject {
    val id = post.video.ifEmpty { link.id }
    put("id", id)
    put("title", about?.title?.ifEmpty { null } ?: titleOf(post.page).ifEmpty { "Reddit $id" })
    put("uploader", about?.uploader.orEmpty())
    put("extractor", "reddit")
    put("extractor_key", "Reddit")
    put("webpage_url", post.page.ifEmpty { "https://v.redd.it/$id" })
    if (seconds > 0) put("duration", seconds)
    (thumbnail.ifEmpty { post.pictures.firstOrNull() })?.let { put("thumbnail", it) }
    if (post.pictures.isNotEmpty()) put(PICTURES, JsonArray(post.pictures.map(::JsonPrimitive))) else put("formats", JsonArray(formats))
}

/** "/r/x/comments/1a2b/a_cat_asleep/" -> "A cat asleep". */
private fun titleOf(page: String): String = page.trimEnd('/').substringAfterLast('/').takeIf { "/comments/" in page && !page.trimEnd('/').endsWith("/comments/$it") }
    .orEmpty().replace('_', ' ').replaceFirstChar { it.uppercase() }
