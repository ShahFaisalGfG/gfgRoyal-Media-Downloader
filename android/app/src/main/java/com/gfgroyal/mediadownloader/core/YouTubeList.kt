package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

/*
 * A YouTube playlist's videos from the service its own page reads them from, a hundred to a request. A
 * ticked video is downloaded by its place in the list, so the places must be yt-dlp's: unavailable videos
 * are asked for too, as yt-dlp does, and a list with anything unfamiliar in it is left to yt-dlp.
 */

const val LIST_URL = "https://www.youtube.com/youtubei/v1/browse?prettyPrint=false"
/** The web page's client, and its number for the header. */
const val LIST_CLIENT_ID = "1"
const val LIST_CLIENT_VERSION = "2.20260114.08.00"
/** The most requests one list takes (5,000 videos, YouTube's own limit); a longer one is left to yt-dlp. */
const val LIST_MAX_PAGES = 50

// The page's "Show unavailable videos".
private const val WITH_UNAVAILABLE = "wgYCCAA="
// Public playlists, a channel's uploads, and albums; mixes and an account's own lists need yt-dlp.
private val OPEN_LIST = Regex("^(?:PL|UU|OLAK5uy_)[A-Za-z0-9_-]+$")

/** The playlist a link is for when its videos can be read outright, else "". */
fun openListId(source: Source): String =
    if (source.site == "youtube" && source.kind == "playlist" && OPEN_LIST.matches(source.sourceId)) source.sourceId else ""

/** The request's body for a playlist's first page. */
fun listRequest(listId: String): String = listBody {
    put("browseId", "VL$listId")
    put("params", WITH_UNAVAILABLE)
}

/** The request's body for the page [next] names. */
fun nextListRequest(next: String): String = listBody { put("continuation", next) }

private fun listBody(fill: kotlinx.serialization.json.JsonObjectBuilder.() -> Unit): String = buildJsonObject {
    putJsonObject("context") {
        putJsonObject("client") {
            put("clientName", "WEB")
            put("clientVersion", LIST_CLIENT_VERSION)
            put("hl", "en")
        }
    }
    fill()
}.toString()

/** One page of a list: its videos as yt-dlp's entries, and what asks for the [next] page ("" for the last). */
class ListPage(val entries: List<JsonObject>, val next: String)

/** The first page's videos; null when the answer isn't a playlist this can read. */
fun firstListPage(data: JsonObject): ListPage? = data.at("contents", "twoColumnBrowseResultsRenderer", "tabs").first()
    .at("tabRenderer", "content", "sectionListRenderer", "contents").array.orEmpty()
    // The section after the list's own recommends other videos.
    .firstNotNullOfOrNull { it.at("itemSectionRenderer", "contents").array }?.let(::listPage)

/** A later page's videos; null when it isn't one. */
fun nextListPage(data: JsonObject): ListPage? = data["onResponseReceivedActions"].first()
    .at("appendContinuationItemsAction", "continuationItems").array?.let(::listPage)

/** The whole list as yt-dlp's details, for [parseInfo]: [first] is the first page's answer. */
fun infoFromList(first: JsonObject, listId: String, entries: List<JsonObject>): JsonObject = buildJsonObject {
    put("_type", "playlist")
    put("id", listId)
    put("title", first.at("metadata", "playlistMetadataRenderer", "title").text())
    val owner = first.at("header", "pageHeaderRenderer", "content", "pageHeaderViewModel", "metadata", "contentMetadataViewModel", "metadataRows")
        .first().at("metadataParts").first().at("avatarStack", "avatarStackViewModel", "text", "content").text()
    put("uploader", owner.removePrefix("by "))
    put("extractor_key", "YoutubeTab")
    put("webpage_url", "https://www.youtube.com/playlist?list=$listId")
    first.at("microformat", "microformatDataRenderer", "thumbnail", "thumbnails")?.let { put("thumbnails", it) }
    put("entries", buildJsonArray { entries.forEach(::add) })
}

private fun listPage(items: List<JsonElement>): ListPage? {
    val entries = mutableListOf<JsonObject>()
    var next = ""
    for (item in items) {
        val more = item.at("continuationItemViewModel", "continuationCommand", "innertubeCommand", "continuationCommand", "token").text()
        if (more.isNotEmpty()) next = more else entries.add(item.at("lockupViewModel").obj?.let(::listEntry) ?: return null)
    }
    return ListPage(entries, next)
}

/** A YouTube video's cover, small enough for a row of a list. */
internal fun youTubeCover(id: String) = "https://i.ytimg.com/vi/$id/mqdefault.jpg"

/** One listed video as yt-dlp's entry; null when it isn't a video. */
private fun listEntry(lockup: JsonObject): JsonObject? {
    val id = lockup["contentId"].text()
    if (id.isEmpty() || lockup["contentType"].text() != "LOCKUP_CONTENT_TYPE_VIDEO") return null
    val badges = lockup.at("contentImage", "thumbnailViewModel", "overlays").array.orEmpty()
        .flatMap { it.at("thumbnailBottomOverlayViewModel", "badges").array.orEmpty() }
    return buildJsonObject {
        put("id", id)
        put("title", lockup.at("metadata", "lockupMetadataViewModel", "title", "content").text())
        put("url", "https://www.youtube.com/watch?v=$id")
        put("thumbnail", youTubeCover(id))
        badges.firstNotNullOfOrNull { clockSeconds(it.at("thumbnailBadgeViewModel", "text").text()) }?.let { put("duration", it) }
    }
}

/** "1:27:41" in seconds; null for anything else ("LIVE"). */
internal fun clockSeconds(text: String): Int? {
    val parts = text.split(':').map { it.toIntOrNull() ?: return null }
    return if (parts.size in 2..3) parts.fold(0) { total, part -> total * 60 + part } else null
}

private fun JsonElement?.at(vararg path: String): JsonElement? = path.fold(this) { here, key -> here.obj?.get(key) }

private fun JsonElement?.first(): JsonElement? = array?.firstOrNull()
