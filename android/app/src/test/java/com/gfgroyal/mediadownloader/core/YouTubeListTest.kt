package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** A YouTube playlist's videos from its own page's service. */
class YouTubeListTest {
    private fun json(text: String) = STRICT_JSON.parseToJsonElement(text) as JsonObject

    private fun video(id: String, title: String, length: String, type: String = "VIDEO") = """{"lockupViewModel":{"contentId":"$id",
        "contentType":"LOCKUP_CONTENT_TYPE_$type","metadata":{"lockupMetadataViewModel":{"title":{"content":"$title"}}},
        "contentImage":{"thumbnailViewModel":{"overlays":[{"thumbnailBottomOverlayViewModel":{"badges":[{"thumbnailBadgeViewModel":{"text":"$length"}}]}},
          {"thumbnailHoverOverlayToggleActionsViewModel":{}}]}}}}"""

    private fun more(token: String) = """{"continuationItemViewModel":{"continuationCommand":{"innertubeCommand":{"continuationCommand":{"token":"$token"}}}}}"""

    private fun first(vararg items: String) = json("""{"contents":{"twoColumnBrowseResultsRenderer":{"tabs":[{"tabRenderer":{"content":
        {"sectionListRenderer":{"contents":[{"itemSectionRenderer":{"contents":[${items.joinToString(",")}]}}, ${more("recommended")}]}}}}]}},
        "metadata":{"playlistMetadataRenderer":{"title":"Road trip"}},
        "header":{"pageHeaderRenderer":{"content":{"pageHeaderViewModel":{"metadata":{"contentMetadataViewModel":{"metadataRows":
          [{"metadataParts":[{"avatarStack":{"avatarStackViewModel":{"text":{"content":"by Singer"}}}}]}]}}}}}},
        "microformat":{"microformatDataRenderer":{"thumbnail":{"thumbnails":[{"url":"https://i.ytimg.com/a.jpg","width":480,"height":270}]}}}}""")

    @Test
    fun everyPagesVideosKeepTheirPlaces() {
        val answer = first(video("aaaaaaaaaaa", "One", "3:55"), video("bbbbbbbbbbb", "Two", "1:02:03"), more("page-2"))
        val start = firstListPage(answer)!!
        assertEquals("page-2", start.next)
        val rest = nextListPage(json("""{"onResponseReceivedActions":[{"appendContinuationItemsAction":{"continuationItems":[${video("ccccccccccc", "Three", "LIVE")}]}}]}"""))!!
        assertEquals("", rest.next)

        val list = parseInfo(infoFromList(answer, "PL123", start.entries + rest.entries))
        assertEquals("playlist", list.kind)
        assertEquals("Road trip", list.title)
        assertEquals("Singer", list.uploader)
        assertEquals("https://i.ytimg.com/a.jpg", list.thumbnail)
        assertTrue(list.selectable)
        assertEquals(listOf(1 to "One", 2 to "Two", 3 to "Three"), list.entries.map { it.index to it.title })
        assertEquals(listOf(235.0, 3723.0, 0.0), list.entries.map { it.duration })
        assertEquals("https://www.youtube.com/watch?v=ccccccccccc", list.entries.last().url)
        assertEquals("each video's own cover", "https://i.ytimg.com/vi/ccccccccccc/mqdefault.jpg", list.entries.last().thumbnail)
    }

    @Test
    fun aListWithAnythingUnfamiliarIsLeftToYtDlp() {
        val known = video("aaaaaaaaaaa", "One", "3:55")
        assertNotNull(firstListPage(first(known)))
        assertEquals("the recommendations aren't the list's next page", "", firstListPage(first(known))!!.next)
        assertNull("another kind of item", firstListPage(first(known, """{"messageRenderer":{}}""")))
        assertNull("a list inside the list", firstListPage(first(known, video("PL9", "List", "", type = "PLAYLIST"))))
        assertNull("no ID", firstListPage(first(video("", "One", "3:55"))))
        assertNull("a private list", firstListPage(json("""{"alerts":[]}""")))
        assertNull(nextListPage(json("{}")))
    }

    @Test
    fun onlyOpenListsAreAsked() {
        fun id(list: String) = openListId(sourceFromUrl("https://www.youtube.com/playlist?list=$list"))
        assertEquals("PLabc_-1", id("PLabc_-1"))
        assertEquals("OLAK5uy_abc", id("OLAK5uy_abc"))
        assertEquals("UUabc", openListId(sourceFromUrl("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=UUabc")))
        for (other in listOf("WL", "LL", "RDdQw4w9WgXcQ", "RDCLAK5uy_abc")) assertEquals(other, "", id(other))
        assertEquals("", openListId(sourceFromUrl("https://youtu.be/dQw4w9WgXcQ")))
        assertTrue("\"browseId\":\"VLPL1\"" in listRequest("PL1"))
        assertTrue("\"continuation\":\"token\"" in nextListRequest("token"))
    }
}
