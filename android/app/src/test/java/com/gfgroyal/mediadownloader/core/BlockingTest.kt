package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** The rules of the Browser's ad and tracker blocking. */
class BlockingTest {
    private val hash = "ab".repeat(32)

    @Test
    fun aReleaseComesWithItsChecksumFromTheApi() {
        val said = Json.parseToJsonElement("""{"tag_name":"1.78.2","assets":[{"name":"uBlock0_1.78.2.firefox.xpi","digest":"sha256:00"},
            {"name":"uBlock0_1.78.2.chromium.zip","digest":"sha256:$hash"}]}""")
        assertEquals(ReleaseFile("1.78.2", "https://github.com/gorhill/uBlock/releases/download/1.78.2/uBlock0_1.78.2.chromium.zip", hash), UBLOCK.fromApi(said))
    }

    @Test
    fun aReleaseComesWithItsOwnChecksumFromThePage() {
        fun row(name: String, sha: String) = """<a href="/gorhill/uBlock/releases/download/1.78.2/$name">$name</a><span>sha256:$sha</span>"""
        val page = row("uBlock0_1.78.2.chromium.crx", "11".repeat(32)) + row("uBlock0_1.78.2.chromium.zip", hash) + row("uBlock0_1.78.2.xpi", "22".repeat(32))
        assertEquals(hash, UBLOCK.fromPage("1.78.2", page).sha256)
        // One without a checksum doesn't take the next file's.
        val bare = """<a href="/gorhill/uBlock/releases/download/1.78.2/uBlock0_1.78.2.chromium.zip">x</a>""" + row("uBlock0_1.78.2.xpi", hash)
        assertThrows(IllegalArgumentException::class.java) { UBLOCK.fromPage("1.78.2", bare) }
    }

    @Test
    fun aReleaseWithoutAChecksumIsRefused() {
        for (said in listOf("[]", "{}", """{"tag_name":"1.0","assets":[{"name":"uBlock0_1.0.chromium.zip"}]}""", """{"tag_name":"../x","assets":[]}""")) {
            assertThrows(IllegalArgumentException::class.java) { UBLOCK.fromApi(Json.parseToJsonElement(said)) }
        }
    }

    @Test
    fun theListsAreFoundWithTheirChecksums() {
        val sha = "c".repeat(40)
        assertEquals(sha, newestCommit(Json.parseToJsonElement("""{"commit":{"sha":"$sha"}}""")))
        assertEquals("", newestCommit(Json.parseToJsonElement("""{"message":"Not Found"}""")))
        val rows = FILTER_LISTS.joinToString(",") { """{"path":"${it.path}","sha":"$sha"}""" }
        assertEquals(FILTER_LISTS.associate { it.name to sha }, listChecksums(Json.parseToJsonElement("""{"tree":[$rows]}""")))
        assertThrows(SerializationException::class.java) { listChecksums(Json.parseToJsonElement("""{"tree":[]}""")) }
    }

    @Test
    fun aChecksumIsGitsOwn() {
        // printf 'hello\n' | git hash-object --stdin
        assertEquals("ce013625030ba8dba906f756967f9e9ca394464a", gitChecksum("hello\n".toByteArray()))
    }

    @Test
    fun onlyTheTrackersOfGhosterysListAreBlocked() {
        val list = """
            ! trackerdb_id:a trackerdb_category:advertising trackerdb_filter
            ||ads.example^${'$'}3p
            ! trackerdb_id:a trackerdb_category:advertising trackerdb_domain
            ||ads.example^
            ! trackerdb_id:cloudflare trackerdb_category:hosting trackerdb_domain
            ||cloudflare.com^
            ! trackerdb_id:google trackerdb_category:advertising trackerdb_domain
            ||google.com^
            ! trackerdb_id:b trackerdb_category:site_analytics trackerdb_filter
            /stats.js
        """.trimIndent()
        assertEquals("||ads.example^\$3p\n/stats.js\$third-party\n", trackerRules(list))
    }

    @Test
    fun aRequestCountsAsWhatItIsFor() {
        fun kinds(accept: String, path: String, method: String = "GET") = requestKinds(accept, path, method).joinToString("+")
        assertEquals("subdocument", kinds("text/html,application/xhtml+xml", "/frame"))
        assertEquals("stylesheet", kinds("text/css,*/*;q=0.1", "/a"))
        assertEquals("image", kinds("image/avif,image/webp,*/*", "/pixel"))
        assertEquals("script", kinds("*/*", "/v1.2/Ads.JS"))
        assertEquals("media", kinds("*/*", "/ad.mp4"))
        assertEquals("script+xmlhttprequest", kinds("*/*", "/gtag/js"))
        assertEquals("script+xmlhttprequest", kinds("*/*", "/folder.js/list"))
        assertEquals("xmlhttprequest", kinds("*/*", "/collect", "POST"))
    }

    @Test
    fun anAllowedSiteCoversItsParts() {
        assertTrue(allowsSite(listOf("example.com"), "news.example.com"))
        assertFalse(allowsSite(listOf("example.com"), "notexample.com"))
        assertEquals(listOf("a.com", "news.example.com"), allowing(listOf("a.com"), "news.example.com", true))
        assertEquals(listOf("a.com"), allowing(listOf("a.com", "example.com"), "news.example.com", false))
        assertEquals(listOf("a.com"), allowing(listOf("a.com"), "", true))
    }

    @Test
    fun nothingComesFromOutsideGitHub() {
        assertTrue(allowedListUrl(listAddress("abc", "filters/filters.min.txt")))
        assertFalse(allowedListUrl("http://raw.githubusercontent.com/a"))
        assertFalse(allowedListUrl("https://raw.githubusercontent.com.example/a"))
    }
}
