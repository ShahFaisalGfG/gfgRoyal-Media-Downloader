package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Search from the link box (test_search.py): the target, the command, and the results it reads. */
class SearchTest {
    private val tools = ToolSet("/lib/libffmpeg.so", "/lib/libqjs.so")

    private fun json(text: String) = STRICT_JSON.parseToJsonElement(text) as JsonObject

    @Test
    fun videosSearchYoutubeAndSongsYoutubeMusic() {
        assertEquals("ytsearch20:never gonna", searchTarget("  never   gonna ", false, 20))
        assertEquals("https://music.youtube.com/search?q=pasoori+ali+sethi#songs", searchTarget("pasoori ali sethi", true, 20))
        assertTrue(cleanQuery("x ".repeat(500)).length <= MAX_QUERY)
    }

    @Test
    fun theCommandReadsOnlyTheFirstResultsFlat() {
        val command = searchCommand("lofi", true, 20, tools, "/cache")
        assertTrue("--flat-playlist" in command)
        assertEquals("1:20", command[command.indexOf("--playlist-items") + 1])
        assertEquals(listOf("--", "https://music.youtube.com/search?q=lofi#songs"), command.takeLast(2))
    }

    @Test
    fun resultsCarryTheirDetails() {
        val video = resultFrom(json("""{"id":"sssssssss01","title":"First","channel":"Some Channel","duration":245,
            "view_count":1200000,"_type":"url","thumbnails":[{"url":"https://i.ytimg.com/vi/x/hq720.jpg","width":336}]}"""), false)!!
        assertEquals(listOf("Some Channel", "https://www.youtube.com/watch?v=sssssssss01"), listOf(video.channel, video.url))
        assertEquals(245.0, video.duration, 0.0)
        assertEquals(1_200_000L, video.views)
        assertTrue(video.thumbnail.endsWith("hq720.jpg"))
    }

    @Test
    fun songsLinkToYoutubeMusicAndGetTheVideosThumbnail() {
        val song = resultFrom(json("""{"id":"vKb9xwSRrsU","title":"Pasoori","_type":"url"}"""), music = true)!!
        assertEquals("https://music.youtube.com/watch?v=vKb9xwSRrsU", song.url)
        assertEquals("https://i.ytimg.com/vi/vKb9xwSRrsU/hqdefault.jpg", song.thumbnail)
        assertEquals("", song.channel)
        assertNull(resultFrom(json("""{"title":"No ID"}"""), music = false))
        assertNull(resultFrom(json("""{"id":"UCabc","_type":"playlist"}"""), music = false))
    }

    @Test
    fun wordsSearchAndLinksRead() {
        assertTrue(isSearch("pasoori ali sethi"))
        assertFalse(isSearch("https://youtu.be/jNQXAC9IVRw"))
        assertFalse(isSearch("youtu.be/jNQXAC9IVRw"))
        assertFalse(isSearch("   "))
    }
}
