package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** A YouTube link's quick title from oEmbed (test_quick_info.py); no site is contacted. */
class QuickInfoTest {
    private val video = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

    private fun json(text: String) = STRICT_JSON.parseToJsonElement(text) as JsonObject

    @Test
    fun aYoutubeVideoOrPlaylistGetsItsTitleAndThumbnail() {
        val asked = oembedUrl(sourceFromUrl(video), video)
        assertTrue(asked.startsWith("$OEMBED_URL?"))
        assertEquals(listOf(video), parseQs(urlSplit(asked).query)["url"])
        assertEquals(
            QuickInfo("Never Gonna Give You Up", "Rick Astley", "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"),
            quickInfoFrom(json("""{"title":" Never Gonna Give You Up ","author_name":"Rick Astley",
                "thumbnail_url":"https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"}""")),
        )
        val playlist = "https://www.youtube.com/playlist?list=PLtest123"
        assertTrue(oembedUrl(sourceFromUrl(playlist), playlist).isNotEmpty())
    }

    @Test
    fun otherLinksAndOddAnswersWaitForYtDlp() {
        assertNull(quickInfoFrom(json("""{"title":"","thumbnail_url":"http://insecure"}""")))
        assertEquals("", quickInfoFrom(json("""{"title":"Clip","thumbnail_url":"http://x/y.jpg"}"""))!!.thumbnail)
        val channel = "https://www.youtube.com/channel/UCBR8-60-B28hp2BmDPdntcQ"
        assertEquals("", oembedUrl(sourceFromUrl(channel), channel))
        assertNull(channelTitle(sourceFromUrl(channel)))
        val vimeo = "https://vimeo.com/76979871"
        assertEquals("", oembedUrl(sourceFromUrl(vimeo), vimeo))
    }

    @Test
    fun aChannelsHandleAndTabComeFromItsLink() {
        assertEquals(QuickInfo("@YouTube · Videos", "", ""), channelTitle(sourceFromUrl("https://www.youtube.com/@YouTube/videos")))
        assertEquals(QuickInfo("@YouTube", "", ""), channelTitle(sourceFromUrl("https://www.youtube.com/@YouTube")))
    }
}
