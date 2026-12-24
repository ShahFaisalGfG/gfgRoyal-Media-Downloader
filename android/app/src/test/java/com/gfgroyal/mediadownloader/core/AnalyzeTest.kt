package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Test

/** Reading a link's details, checked against the desktop's parse of its test fixtures (analyze.json). */
class AnalyzeTest {
    private val vectors = Vectors.load("analyze.json").jsonObject

    private fun Analysis.asMap(): Map<String, Any?> = mapOf(
        "kind" to kind, "title" to title, "extractor" to extractor, "webpage_url" to webpageUrl, "uploader" to uploader,
        "thumbnail" to thumbnail, "duration" to duration, "live_status" to liveStatus, "release_timestamp" to releaseTimestamp,
        "heights" to heights.map { it.toDouble() }, "subtitle_langs" to subtitleLangs, "auto_subtitle_langs" to autoSubtitleLangs,
        "language" to language, "artist" to artist, "track" to track, "album" to album, "selectable" to selectable,
        "size_estimate" to sizeEstimate.toDouble(),
        "audio_tracks" to audioTracks.map { mapOf("code" to it.code, "label" to it.label, "original" to it.original) },
        "chapters" to chapters.map { mapOf("title" to it.title, "start" to it.start, "end" to it.end) },
        "entries" to entries.map {
            mapOf("id" to it.id, "title" to it.title, "index" to it.index.toDouble(), "duration" to it.duration, "url" to it.url,
                "live_status" to it.liveStatus, "availability" to it.availability, "thumbnail" to it.thumbnail, "named" to it.named)
        },
    )

    @Test
    fun linksAreReadAsOnTheDesktop() {
        for (case in vectors.getValue("parse").jsonArray.map { it.jsonObject }) {
            val options = DownloadOptions.fromJson(case.getValue("options").toString())
            val result = parseInfo(case.getValue("info") as JsonObject, options).asMap()
            val expected = plain(case.getValue("result")) as Map<*, *>
            for ((key, value) in expected) assertEquals("${case["info"]}: $key", value, result[key])
        }
    }

    @Test
    fun eachQualityHasItsOwnSize() {
        val info = STRICT_JSON.parseToJsonElement("""{"id":"v","title":"V","duration":30,"formats":[
            {"format_id":"137","vcodec":"avc1","acodec":"none","width":1920,"height":1080,"filesize":3000},
            {"format_id":"136","vcodec":"avc1","acodec":"none","width":1280,"height":720,"filesize_approx":2000},
            {"format_id":"140","vcodec":"none","acodec":"mp4a","filesize":500}]}""") as JsonObject
        val result = parseInfo(info)
        assertEquals(listOf(1080, 720), result.heights)
        assertEquals(mapOf(1080 to 3500L, 720 to 2500L), result.heightSizes)
        assertEquals(1_200_000L, audioSize(30.0, 320))
        assertEquals(0L, audioSize(0.0, 320))
    }

    /** The size beside a quality is that of the streams a download of it takes, not the largest there are. */
    @Test
    fun theSizeShownFollowsTheDownloadsOwnRule() {
        fun size(formats: String, height: Int) = chosenSize((STRICT_JSON.parseToJsonElement("[$formats]").array!!).map { it as JsonObject }, height)
        val youtube = """{"vcodec":"avc1.4d401f","acodec":"none","height":720,"protocol":"https","filesize":26},{"vcodec":"av01","acodec":"none","height":720,"protocol":"https","filesize":40},
            {"vcodec":"avc1.4d401f","acodec":"none","height":720,"protocol":"m3u8_native","filesize_approx":90},{"vcodec":"none","acodec":"mp4a.40.2","protocol":"https","filesize":3},{"vcodec":"none","acodec":"opus","protocol":"https","filesize":4}"""
        assertEquals("the plain H.264 file with AAC", 29L, size(youtube, 720))
        assertEquals("a quality it doesn't have takes the one below", 29L, size(youtube, 1080))
        val both = """{"vcodec":"avc1","acodec":"mp4a","height":720,"filesize":50},{"vcodec":"avc1","acodec":"mp4a","height":360,"filesize":20}"""
        assertEquals(listOf(50L, 20L), listOf(size(both, 720), size(both, 360)))
        assertEquals("a separate picture comes before a file with both", 33L, size("$both,{\"vcodec\":\"avc1\",\"acodec\":\"none\",\"height\":720,\"filesize\":30},{\"vcodec\":\"none\",\"acodec\":\"mp4a\",\"filesize\":3}", 720))
        assertEquals("no size is no guess", 0L, size("""{"vcodec":"avc1","acodec":"none","height":720},{"vcodec":"none","acodec":"mp4a","filesize":3}""", 720))
    }

    @Test
    fun chosenPositionsBecomeAPlaylistItemsValue() {
        for (case in vectors.getValue("items_spec").jsonArray.map { it.jsonObject }) {
            assertEquals(case.getValue("spec").string, itemsSpec(case.getValue("indices").jsonArray.map { it.jsonPrimitive.int }))
        }
    }
}
