package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** A mix read a batch at a time, and downloaded as the very videos it listed. */
class YouTubeMixTest {
    private fun video(id: String, title: String, index: Int) = """{"playlistPanelVideoRenderer":{"videoId":"$id","title":{"simpleText":"$title"},
        "lengthText":{"simpleText":"3:18"},"navigationEndpoint":{"watchEndpoint":{"videoId":"$id","playlistId":"RDdQw4w9WgXcQ","index":$index,"params":"OAE%3D","playerParams":"8AUB"}}}}"""

    private fun answer(vararg videos: String) = STRICT_JSON.parseToJsonElement("""{"contents":{"twoColumnWatchNextResults":{"playlist":{"playlist":
        {"title":"Mix - Song","isInfinite":true,"contents":[${videos.joinToString(",")}]}}}}}""") as JsonObject

    @Test
    fun aMixGoesOnFromItsLastVideo() {
        val page = mixPage(answer(video("aaaaaaaaaaa", "One", 0), video("bbbbbbbbbbb", "Two", 1)))!!
        assertEquals(MixPlace("bbbbbbbbbbb", 1, "OAE%3D", "8AUB"), page.next)
        val body = mixRequest("RDdQw4w9WgXcQ", page.next!!)
        for (part in listOf("\"playlistId\":\"RDdQw4w9WgXcQ\"", "\"videoId\":\"bbbbbbbbbbb\"", "\"playlistIndex\":1")) assertTrue(part, part in body)
        val mix = parseInfo(infoFromMix("RDdQw4w9WgXcQ", page.title, page.entries))
        assertEquals("playlist", mix.kind)
        assertEquals("Mix - Song", mix.title)
        assertEquals(listOf(1 to "One", 2 to "Two"), mix.entries.map { it.index to it.title })
        assertEquals(198.0, mix.entries.first().duration, 0.0)
        assertEquals("https://i.ytimg.com/vi/aaaaaaaaaaa/mqdefault.jpg", mix.entries.first().thumbnail)
        assertNull("an answer without a mix", mixPage(JsonObject(emptyMap())))
    }

    @Test
    fun aMixStartsFromTheVideoItsLinkNames() {
        fun start(url: String) = mixStart(sourceFromUrl(url))?.video
        assertEquals("dQw4w9WgXcQ", start("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDMMabcdefghijk"))
        assertEquals("dQw4w9WgXcQ", start("https://www.youtube.com/playlist?list=RDdQw4w9WgXcQ"))
        assertEquals("dQw4w9WgXcQ", start("https://music.youtube.com/playlist?list=RDAMVMdQw4w9WgXcQ"))
        assertNull(start("https://www.youtube.com/playlist?list=RDEMlOG7jXO"))
    }

    @Test
    fun aMixDownloadsTheVideosItListed() {
        val url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDdQw4w9WgXcQ"
        val urls = listOf("https://www.youtube.com/watch?v=aaaaaaaaaaa", "https://www.youtube.com/watch?v=ccccccccccc")
        val options = DownloadOptions.fromJson(DownloadOptions(listUrls = urls).toJson())
        assertEquals("they are kept with the download, through a restart", urls, options.listUrls)
        val paths = RunPaths("/root", "/archive.txt", "/job", "/cache")
        val command = downloadCommand(url, sourceFromUrl(url), options, ToolSet("/ffmpeg", "/qjs"), paths, urls = options.listUrls, folder = "Mix - Song")
        assertEquals(urls, command.takeLast(2))
        assertFalse("the mix itself isn't asked for again", url in command)
        assertFalse("--playlist-items" in command)
        assertTrue(command[command.indexOf("--output") + 1].startsWith("Mix - Song/"))
    }
}
