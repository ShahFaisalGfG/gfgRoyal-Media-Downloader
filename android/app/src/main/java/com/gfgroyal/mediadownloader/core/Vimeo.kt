package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.addJsonObject
import kotlinx.serialization.json.putJsonObject

/*
 * A public Vimeo video without an account. yt-dlp reads vimeo.com only when signed in, but the page of the
 * player Vimeo makes for other sites describes the video to everyone its owner lets see it there.
 */

private val VIDEO = Regex("^/(?:video/|channels/[\\w-]+/|groups/[\\w-]+/videos/)?(\\d+)(?:/(\\w+))?/?$")

/** The player's page for the video [url] shows; "" when the link isn't one video. */
fun vimeoPlayer(url: String): String {
    val parts = urlSplit(url)
    val (id, hash) = VIDEO.find(parts.path)?.destructured ?: return ""
    // An unlisted video's link carries a key: vimeo.com/<video>/<key>, or ?h=<key> on the player's own.
    val key = hash.ifEmpty { parseQs(parts.query)["h"]?.firstOrNull().orEmpty() }
    return "https://player.vimeo.com/video/$id" + if (key.isEmpty()) "" else "?h=$key"
}

private val CONFIG = Regex("playerConfig\\s*=\\s*(?=\\{)")

/** The description of its video a player's page carries; null when it shows none. */
fun vimeoConfig(page: String): JsonObject? = jsonAfter(page, CONFIG)

/** True when the video is copy-protected. */
fun vimeoProtected(config: JsonObject): Boolean = config["request"].obj?.get("drm").truthy()

/** The video's plain files, with picture and sound together, where Vimeo offers them. */
fun vimeoFiles(config: JsonObject): List<JsonObject> =
    config["request"].obj?.get("files").obj?.get("progressive").array.orEmpty().mapNotNull { it.obj }
        .filter { it["url"].text().startsWith("https://") && it["height"].integer() != null }.map { file ->
            buildJsonObject {
                put("format_id", "http-${file["quality"].text()}")
                put("url", file["url"].text())
                put("protocol", "https")
                put("ext", "mp4")
                put("vcodec", "avc1")
                put("acodec", "mp4a")
                listOf("width", "height", "fps").forEach { key -> file[key]?.let { put(key, it) } }
            }
        }

/**
 * Which of a video's streams to offer: its plain [files] when they cover every quality its [pieces] have,
 * as they start at once and their size is known; else the pieces alone, since a download would take their
 * separate picture before a file of a higher quality.
 */
fun vimeoFormats(files: List<JsonObject>, pieces: List<JsonObject>): List<JsonObject> {
    val heights = files.map { it["height"].integer() }.toSet()
    return if (files.isNotEmpty() && pieces.all { it["height"].integer().let { height -> height == null || height in heights } }) files else pieces.ifEmpty { files }
}

/** Where the player's description says the video's HLS list is; "" when it has none. */
fun vimeoStreams(config: JsonObject): String {
    val hls = config["request"].obj?.get("files").obj?.get("hls").obj ?: return ""
    val servers = hls["cdns"].obj ?: return ""
    val server = (servers[hls["default_cdn"].text()] ?: servers.values.firstOrNull()).obj ?: return ""
    return server["avc_url"].text().ifEmpty { server["url"].text() }
}

/** The video's details as yt-dlp's, with the [formats] its list holds. */
fun infoFromVimeo(config: JsonObject, formats: List<JsonObject>): JsonObject? {
    val video = config["video"].obj ?: return null
    val id = video["id"].text()
    if (id.isEmpty() || formats.isEmpty()) return null
    return buildJsonObject {
        put("id", id)
        put("title", video["title"].text())
        put("uploader", video["owner"].obj?.get("name").text())
        put("extractor", "vimeo")
        put("extractor_key", "Vimeo")
        put("webpage_url", video["share_url"].text().ifEmpty { "https://vimeo.com/$id" })
        put("duration", video["duration"].number() ?: 0.0)
        put("thumbnail", video["thumbnail_url"].text())
        put("formats", buildJsonArray { formats.forEach(::add) })
        putJsonObject("subtitles") {
            config["request"].obj?.get("text_tracks").array.orEmpty().mapNotNull { it.obj }.groupBy { it["lang"].text() }.forEach { (language, tracks) ->
                if (language.isNotEmpty()) putJsonArray(language) {
                    tracks.forEach { track ->
                        addJsonObject {
                            put("url", track["url"].text())
                            put("ext", "vtt")
                        }
                    }
                }
            }
        }
    }
}
