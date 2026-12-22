package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One YouTube video's qualities from the player service's answer. */
class YouTubePlayerTest {
    private fun answer(status: String = "OK", id: String = "dQw4w9WgXcQ", details: String = "", formats: String = FORMATS) =
        STRICT_JSON.parseToJsonElement("""{"playabilityStatus":{"status":"$status"},
            "videoDetails":{"videoId":"$id","title":"Song","author":"Singer","lengthSeconds":"213"$details,
              "thumbnail":{"thumbnails":[{"url":"https://i.ytimg.com/s.jpg","width":320,"height":180},{"url":"https://i.ytimg.com/l.jpg","width":1280,"height":720}]}},
            "streamingData":{"adaptiveFormats":[$formats]}}""") as JsonObject

    @Test
    fun aVideosQualitiesAndSizesAreRead() {
        val info = infoFromPlayer(answer(), "dQw4w9WgXcQ")
        assertNotNull(info)
        val result = parseInfo(info!!)
        assertEquals("video", result.kind)
        assertEquals("Song", result.title)
        assertEquals("Singer", result.uploader)
        assertEquals(213.0, result.duration, 0.0)
        assertEquals("https://i.ytimg.com/s.jpg", result.thumbnail)
        assertEquals(listOf(1080, 720), result.heights)
        // The best video at each height plus the best audio; a missing length is worked out from the bitrate.
        assertEquals(mapOf(1080 to 3500L, 720 to 1500L), result.heightSizes)
    }

    @Test
    fun anythingButAPlainAnswerIsLeftToYtDlp() {
        val id = "dQw4w9WgXcQ"
        assertNull("a sign-in check", infoFromPlayer(answer(status = "LOGIN_REQUIRED"), id))
        assertNull("another video in its place", infoFromPlayer(answer(id = "aQvGIIdgFDM"), id))
        assertNull("a live stream", infoFromPlayer(answer(details = ""","isLive":true"""), id))
        assertNull("no formats", infoFromPlayer(answer(formats = ""), id))
        assertNull("audio alone", infoFromPlayer(answer(formats = AUDIO), id))
        assertNull(infoFromPlayer(JsonObject(emptyMap()), id))
    }

    @Test
    fun onlyYouTubeVideosAndShortsAreAsked() {
        assertEquals("dQw4w9WgXcQ", playerVideoId(sourceFromUrl("https://youtu.be/dQw4w9WgXcQ?si=abc")))
        assertEquals("dQw4w9WgXcQ", playerVideoId(sourceFromUrl("https://www.youtube.com/shorts/dQw4w9WgXcQ")))
        assertEquals("", playerVideoId(sourceFromUrl("https://www.youtube.com/playlist?list=PL123")))
        assertEquals("", playerVideoId(sourceFromUrl("https://vimeo.com/123456")))
        assertTrue("\"videoId\":\"dQw4w9WgXcQ\"" in playerRequest("dQw4w9WgXcQ"))
    }

    @Test
    fun aSignInCheckNamesTheVisitorTheNextRequestIsFrom() {
        val refused = STRICT_JSON.parseToJsonElement("""{"responseContext":{"visitorData":"Cgt2aXNpdG9y"},"playabilityStatus":{"status":"LOGIN_REQUIRED"}}""") as JsonObject
        assertTrue(asksToSignIn(refused))
        assertEquals("Cgt2aXNpdG9y", visitorFrom(refused))
        assertTrue("\"visitorData\":\"Cgt2aXNpdG9y\"" in playerRequest("dQw4w9WgXcQ", visitorFrom(refused)))
        assertTrue("visitorData" !in playerRequest("dQw4w9WgXcQ"))
        assertTrue(!asksToSignIn(answer()))
        assertEquals("", visitorFrom(answer()))
    }

    @Test
    fun aVideosPageHoldsTheSameAnswer() {
        val page = "<script>var ytInitialPlayerResponse = ${answer(details = ""","shortDescription":"a } \" { b"""")};var meta = {};</script>"
        val info = infoFromPlayer(playerFromPage(page)!!, "dQw4w9WgXcQ")
        assertEquals(listOf(1080, 720), parseInfo(info!!).heights)
        assertNull("no answer in it", playerFromPage("<html>Before you continue</html>"))
        assertNull("cut short", playerFromPage(page.take(200)))
    }

    private companion object {
        const val AUDIO = """{"mimeType":"audio/mp4; codecs=\"mp4a.40.2\"","contentLength":"500"}"""
        const val FORMATS = """{"mimeType":"video/mp4; codecs=\"avc1.640028\"","width":1920,"height":1080,"contentLength":"3000"},
            {"mimeType":"video/webm; codecs=\"vp9\"","width":1280,"height":720,"bitrate":800,"approxDurationMs":"10000"},
            {"mimeType":"text/vtt","contentLength":"9"}, $AUDIO"""
    }
}
