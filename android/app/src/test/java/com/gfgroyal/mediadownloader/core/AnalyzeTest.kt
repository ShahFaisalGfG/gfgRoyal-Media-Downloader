package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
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
        "height_sizes" to heightSizes.entries.associate { (height, size) -> "$height" to size.toDouble() },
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
    fun filesWithoutANamedCodecAreOfferedWithTheirSizes() {
        val read = parseInfo(STRICT_JSON.parseToJsonElement("""{"id": "a", "title": "A", "formats": [
            {"format_id": "480p", "height": 480, "ext": "mp4", "filesize": 90}, {"format_id": "1080p", "height": 1080, "vcodec": null, "filesize": 270},
            {"format_id": "sb0", "height": 90, "vcodec": "none", "acodec": "none"}]}""") as JsonObject)
        assertEquals(mapOf(1080 to 270L, 480 to 90L), read.heightSizes)
    }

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

    /** The frame rate and bitrate shown are the site's own; what it doesn't tell stays unknown. */
    @Test
    fun framesAndBitratesComeOnlyFromTheSite() {
        fun read(formats: String) = parseInfo(STRICT_JSON.parseToJsonElement("""{"id":"v","title":"V","duration":100,"formats":[$formats]}""") as JsonObject)
        val youtube = read("""{"format_id":"299","vcodec":"avc1","acodec":"none","height":1080,"fps":59.94},{"format_id":"399","vcodec":"av01","acodec":"none","height":1080,"fps":30},
            {"format_id":"135","vcodec":"avc1","acodec":"none","height":480},
            {"format_id":"140","vcodec":"none","acodec":"mp4a.40.2","abr":129.5,"filesize":1600},{"format_id":"251-drc","vcodec":"none","acodec":"opus","abr":300},
            {"format_id":"251","vcodec":"none","acodec":"opus","tbr":140.2}""")
        assertEquals("the stream a download takes decides", mapOf(1080 to 60), youtube.heightRates)
        assertEquals(AudioSource(140), youtube.audio["mp3"])
        assertEquals(AudioSource(130, kept = true, size = 1600), youtube.audio["m4a"])
        assertEquals(AudioSource(140, kept = true, size = 1_750_000), youtube.audio["opus"])
        assertEquals(AudioSource(140), youtube.audio["flac"])
        val plain = read("""{"format_id":"0","height":720,"ext":"mp4","tbr":2500}""")
        assertEquals(emptyMap<Int, Int>(), plain.heightRates)
        assertEquals("the video's bitrate isn't its sound's", 0, plain.audio["mp3"]?.kbps)
        assertEquals(emptyMap<String, AudioSource>(), read("""{"format_id":"1","vcodec":"avc1","acodec":"none","height":720}""").audio)
    }

    @Test
    fun chosenPositionsBecomeAPlaylistItemsValue() {
        for (case in vectors.getValue("items_spec").jsonArray.map { it.jsonObject }) {
            assertEquals(case.getValue("spec").string, itemsSpec(case.getValue("indices").jsonArray.map { it.jsonPrimitive.int }))
        }
    }

    /** The rules of the desktop's suggestsBrowser. */
    @Test
    fun theBrowserIsOfferedWhereItMayDoBetter() {
        val page = "https://site.test/watch/7"
        fun video(vararg heights: Int) = Analysis("video", "A", "Generic", "", heights = heights.toList())
        assertTrue("under the chosen limit", browserMayHaveBetter(page, "site.test", video(480, 360), 1080))
        assertFalse("as good as asked", browserMayHaveBetter(page, "site.test", video(1080), 1080))
        assertTrue("Best expects 720p of an unknown site", browserMayHaveBetter(page, "site.test", video(480), 0))
        assertFalse(browserMayHaveBetter(page, "site.test", video(720), 0))
        assertFalse("a known site gives its best", browserMayHaveBetter(page, "vimeo", video(480), 0))
        assertFalse("read whole", browserMayHaveBetter(page, "youtube", video(480), 1080))
        assertTrue("a file of unknown quality", browserMayHaveBetter(page, "site.test", video(), 0))
        assertFalse("which a known site doesn't give", browserMayHaveBetter(page, "vimeo", video(), 0))
        assertFalse("a file's own link has no page", browserMayHaveBetter("https://site.test/film.mp4", "site.test", video(), 0))
        assertFalse(browserMayHaveBetter(page, "site.test", video(480).copy(kind = "playlist"), 1080))
        assertTrue(browserMayHelp("site.test", "unsupported"))
        assertFalse(browserMayHelp("site.test", "network"))
        assertFalse(browserMayHelp("youtube", "bot_check"))
    }
}
