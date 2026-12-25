package com.gfgroyal.mediadownloader.engine

import com.gfgroyal.mediadownloader.core.CATEGORIES
import com.gfgroyal.mediadownloader.core.Failure
import com.gfgroyal.mediadownloader.core.OEMBED_MAX_BYTES
import com.gfgroyal.mediadownloader.core.PLAYER_AGENT
import com.gfgroyal.mediadownloader.core.QuickInfo
import com.gfgroyal.mediadownloader.core.RedditLink
import com.gfgroyal.mediadownloader.core.RedditPost
import com.gfgroyal.mediadownloader.core.STRICT_JSON
import com.gfgroyal.mediadownloader.core.Source
import com.gfgroyal.mediadownloader.core.hlsFormats
import com.gfgroyal.mediadownloader.core.infoFromMirror
import com.gfgroyal.mediadownloader.core.infoFromReddit
import com.gfgroyal.mediadownloader.core.infoFromVimeo
import com.gfgroyal.mediadownloader.core.mirrorPage
import com.gfgroyal.mediadownloader.core.mirrorVideo
import com.gfgroyal.mediadownloader.core.mpdFormats
import com.gfgroyal.mediadownloader.core.mpdSeconds
import com.gfgroyal.mediadownloader.core.quickInfoFrom
import com.gfgroyal.mediadownloader.core.redditEmbed
import com.gfgroyal.mediadownloader.core.redditLink
import com.gfgroyal.mediadownloader.core.redditOembed
import com.gfgroyal.mediadownloader.core.redditPost
import com.gfgroyal.mediadownloader.core.redditStreams
import com.gfgroyal.mediadownloader.core.text
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.core.vimeoConfig
import com.gfgroyal.mediadownloader.core.vimeoFiles
import com.gfgroyal.mediadownloader.core.vimeoFormats
import com.gfgroyal.mediadownloader.core.vimeoPlayer
import com.gfgroyal.mediadownloader.core.vimeoProtected
import com.gfgroyal.mediadownloader.core.vimeoStreams
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.io.IOException

/** What a site's public pages say about a link: its details as yt-dlp's ([info]), or the other site's link it holds ([elsewhere]). */
class SiteRead(val info: JsonObject? = null, val elsewhere: String = "")

/**
 * Reads video metadata and stream lists from public pages. It sends no cookies and leaves a post
 * its site shows only to some people to a sign-in.
 */
class SiteReader {
    /** True when this reads [source]'s site. */
    fun covers(source: Source): Boolean =
        source.site == "reddit" || source.site == "vimeo" || mirrorVideo(source.sourceId).isNotEmpty()

    /** Read [url]; null when it isn't one post. Throws AnalyzeError when the site says no, IOException when it can't be reached. */
    suspend fun read(source: Source, url: String): SiteRead? = withContext(Dispatchers.IO) {
        when (source.site) {
            "reddit" -> reddit(url)
            "vimeo" -> vimeo(url)
            else -> mirror(url)
        }
    }

    private suspend fun reddit(url: String): SiteRead? = coroutineScope {
        // A share link leads to its post; Reddit says where without being asked to open it.
        val link = redditLink(url) ?: Http.redirect(url, PLAYER_AGENT)?.let(::redditLink) ?: return@coroutineScope null
        if (link.id.isEmpty()) return@coroutineScope SiteRead(video(link, RedditPost("", link.video), null))
        val about = async { about(link) }
        var post = page(redditEmbed(link.id, link.community))?.let(::redditPost)
            ?: throw AnalyzeError(Failure(CATEGORIES.getValue("removed"), "Reddit shows no post ${link.id}"))
        if (post.gallery && post.pictures.isEmpty()) {
            // The gallery's pictures are only on the page asked for by the community's own name.
            val community = redditLink(post.page)?.community.orEmpty()
            if (community.isNotEmpty()) post = page(redditEmbed(link.id, community))?.let(::redditPost) ?: post
        }
        when {
            post.link.isNotEmpty() -> SiteRead(elsewhere = post.link)
            post.video.isNotEmpty() -> SiteRead(video(link, post, about.await()))
            post.pictures.isNotEmpty() -> SiteRead(infoFromReddit(link, post, about.await(), emptyList(), 0.0, ""))
            else -> throw AnalyzeError(Failure(CATEGORIES.getValue("text_only"), "the post ${link.id} holds no media"))
        }
    }

    private suspend fun video(link: RedditLink, post: RedditPost, about: QuickInfo?): JsonObject = coroutineScope {
        val address = redditStreams(post.video)
        val list = page(address) ?: throw AnalyzeError(Failure(CATEGORIES.getValue("removed"), "no streams at $address"))
        val formats = mpdFormats(list, address).map { format -> async { sized(format) } }.awaitAll()
        if (formats.isEmpty()) throw AnalyzeError(Failure(CATEGORIES.getValue("no_formats"), "no streams in $address"))
        infoFromReddit(link, post, about, formats, mpdSeconds(list), about?.thumbnail.orEmpty())
    }

    private fun about(link: RedditLink): QuickInfo? = try {
        page(redditOembed(link.id, link.community), OEMBED_MAX_BYTES)?.let(::json)?.let(::quickInfoFrom)
    } catch (error: IOException) {
        null // the post is readable without its title
    }

    private suspend fun vimeo(url: String): SiteRead? = coroutineScope {
        val address = vimeoPlayer(url).ifEmpty { return@coroutineScope null }
        val config = page(address)?.let(::vimeoConfig) ?: return@coroutineScope null
        if (vimeoProtected(config)) throw AnalyzeError(Failure(CATEGORIES.getValue("drm"), "$address is copy-protected"))
        val files = vimeoFiles(config).map { file -> async { sized(file) } }
        val streams = vimeoStreams(config)
        val seconds = (config["video"] as? JsonObject)?.get("duration").text().toDoubleOrNull() ?: 0.0
        val pieces = if (streams.isEmpty()) emptyList() else page(streams)?.let { hlsFormats(it, streams, seconds) }.orEmpty()
        infoFromVimeo(config, vimeoFormats(files.awaitAll(), pieces))?.let { SiteRead(it) }
    }

    private fun mirror(url: String): SiteRead? {
        val about = page(url)?.let { mirrorPage(url, it) } ?: return null
        val master = try {
            page(about.playlist)
        } catch (error: IOException) {
            null // yt-dlp can still read the page's fallback file
        }
        return master?.let { infoFromMirror(url, about, it) }?.let { SiteRead(it) }
    }

    /** [format] with its file's exact size, which the server knows. */
    private fun sized(format: JsonObject): JsonObject =
        Http.size(format["url"].text(), PLAYER_AGENT)?.let { JsonObject(format + ("filesize" to JsonPrimitive(it))) } ?: format

    private fun json(text: String): JsonObject? = runCatching { STRICT_JSON.parseToJsonElement(text) }.getOrNull() as? JsonObject

    /** A page's text; null when the site answers that there is none (or refuses it). */
    private fun page(address: String, limit: Int = MAX_BYTES): String? = try {
        Http.get(address, PLAYER_AGENT, { urlSplit(it).scheme == "https" }, timeoutMs = TIMEOUT_MS).use { response ->
            if (response.code != 200) return@use null
            response.readLimited(limit).takeIf { it.size <= limit }?.toString(Charsets.UTF_8)
        }
    } catch (error: HttpRefused) {
        null
    }

    private companion object {
        const val MAX_BYTES = 8 * 1024 * 1024
        const val TIMEOUT_MS = 10_000
    }
}
