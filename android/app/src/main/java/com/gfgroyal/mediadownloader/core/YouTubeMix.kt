package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

/*
 * A YouTube mix: the endless list YouTube makes up from a video or song. It gives about 25 videos to a
 * request, going on from the last one, and makes a different mix each time it is asked from the start. So
 * the app goes on from where it stopped, and a download takes the listed videos themselves, not places in
 * a mix that would by then be another one.
 */

const val MIX_URL = "https://www.youtube.com/youtubei/v1/next?prettyPrint=false"
/** The most requests one batch takes: a mix repeats itself more the longer it goes on. */
const val MIX_MAX_PAGES = 10

// "RD<video>", "RDMM<video>" (My Mix), and "RDAMVM<video>" (YouTube Music) name the video they start from.
private val MIX_VIDEO = Regex("^RD(?:MM|AMVM)?([A-Za-z0-9_-]{11})$")

/** Where in a mix to go on from: YouTube's own link to one of its videos. */
data class MixPlace(val video: String, val index: Long = 0, val params: String = "", val playerParams: String = "")

/** The start of a mix; null when its link names no video to start from. */
fun mixStart(source: Source): MixPlace? =
    source.videoId.ifEmpty { MIX_VIDEO.find(source.sourceId)?.groupValues?.get(1) }?.let { MixPlace(it) }

/** The request's body for the mix [listId] from [place] on. */
fun mixRequest(listId: String, place: MixPlace): String = buildJsonObject {
    putJsonObject("context") {
        putJsonObject("client") {
            put("clientName", "WEB")
            put("clientVersion", LIST_CLIENT_VERSION)
            put("hl", "en")
        }
    }
    put("playlistId", listId)
    put("videoId", place.video)
    if (place.index > 0) put("playlistIndex", place.index)
    if (place.params.isNotEmpty()) put("params", place.params)
    if (place.playerParams.isNotEmpty()) put("playerParams", place.playerParams)
}.toString()

/** Some of a mix's videos as yt-dlp's entries, the mix's [title], and where its [next] ones follow. */
class MixPage(val title: String, val entries: List<JsonObject>, val next: MixPlace?)

/** The videos an answer lists; null when it isn't a mix. */
fun mixPage(data: JsonObject): MixPage? {
    val panel = data["contents"].obj?.get("twoColumnWatchNextResults").obj?.get("playlist").obj?.get("playlist").obj ?: return null
    val videos = panel["contents"].array.orEmpty().mapNotNull { it.obj?.get("playlistPanelVideoRenderer").obj }.filter { it["videoId"].truthy() }
    val last = videos.lastOrNull()?.get("navigationEndpoint").obj?.get("watchEndpoint").obj
    return MixPage(
        title = panel["title"].text(),
        entries = videos.map { video ->
            val id = video["videoId"].text()
            buildJsonObject {
                put("id", id)
                put("title", video["title"].obj?.get("simpleText").text())
                put("url", "https://www.youtube.com/watch?v=$id")
                put("thumbnail", youTubeCover(id))
                clockSeconds(video["lengthText"].obj?.get("simpleText").text())?.let { put("duration", it) }
            }
        },
        next = last?.let { MixPlace(it["videoId"].text(), it["index"].integer() ?: 0, it["params"].text(), it["playerParams"].text()) },
    )
}

/** The mix as yt-dlp's details, for [parseInfo]. */
fun infoFromMix(listId: String, title: String, entries: List<JsonObject>): JsonObject = buildJsonObject {
    put("_type", "playlist")
    put("id", listId)
    put("title", title)
    put("extractor_key", "YoutubeTab")
    put("webpage_url", "https://www.youtube.com/playlist?list=$listId")
    entries.firstOrNull()?.let { put("thumbnail", youTubeCover(it["id"].text())) }
    put("entries", buildJsonArray { entries.forEach(::add) })
}
