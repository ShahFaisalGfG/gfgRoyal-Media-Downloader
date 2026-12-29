package com.gfgroyal.mediadownloader.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

/** A mirror's video read from the stream list its page preloads. */
class MirrorTest {
    private val url = "https://allxh.blog/videos/example-xh123"
    private val master = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1920x1080\n1080.m3u8\n" +
        "#EXT-X-STREAM-INF:BANDWIDTH=750000,RESOLUTION=854x480\n480.m3u8\n"

    private fun link(href: String) = """<link rel="preload" as="fetch" href="$href">"""

    @Test
    fun thePlayersListIsUsedInsteadOfTheFallbackFile() {
        val page = mirrorPage(url, """<meta content="An &amp; example &#x1F6A2; &#99999999;" property="og:title">
            <link as="fetch" href="https://video.cdnsolutions.media/master.m3u8?a=1&amp;b=2" rel="preload">
            ${link("https://example.test/ads.m3u8")}<link rel=preload as=style href="https://video.cdnsolutions.media/a.m3u8">
            <noscript><video src="https://video.cdnsolutions.media/480p.mp4"></video></noscript>""")!!
        assertEquals("https://video.cdnsolutions.media/master.m3u8?a=1&b=2", page.playlist)
        assertEquals("An & example \uD83D\uDEA2 &#99999999;", page.title)
        val info = infoFromMirror(url, page, master)!!
        assertEquals(listOf(1080, 480), info["formats"].array!!.map { it.obj!!["height"].integer()?.toInt() })
        assertEquals("https://video.cdnsolutions.media/1080.m3u8", info["formats"].array!!.first().obj!!["url"].text())
        assertEquals(url, info["http_headers"].obj!!["Referer"].text())
        assertEquals("example-xh123", info["id"].text())
    }

    @Test
    fun onlyAMirrorsVideoPageIsRead() {
        assertEquals("example-xh123", mirrorVideo("https://www.xhopen.com/videos/example-xh123/"))
        for (other in listOf("http://allxh.blog/videos/a", "https://allxh.blog/", "https://unrelated.test/videos/a", "https://allxh.blog.test/videos/a"))
            assertEquals(other, "", mirrorVideo(other))
    }

    @Test
    fun anUnclearPageAndAProtectedListAreLeftToYtDlp() {
        val list = "https://video.cdnsolutions.media/master.m3u8"
        val page = mirrorPage(url, "<link rel='x preload' as=fetch href=$list>" + link(list))
        assertNotNull(page)
        assertNull(infoFromMirror(url, page!!, "#EXTM3U\n#EXT-X-SESSION-KEY:METHOD=SAMPLE-AES,URI=\"key\"\n$master"))
        assertNull(infoFromMirror(url, page, "<html>"))
        assertNull(infoFromMirror(url, page, "#EXTM3U\n#EXTINF:4,\n1.ts\n"))
        assertNull(mirrorPage(url, link(list) + link("https://other.cdnsolutions.media/master.m3u8")))
        for (href in listOf("http://video.cdnsolutions.media/a.m3u8", "https://cdnsolutions.media.test/a.m3u8", "https://a@cdnsolutions.media/a.m3u8", "/a.m3u8"))
            assertNull(href, mirrorPage(url, link(href)))
    }
}
