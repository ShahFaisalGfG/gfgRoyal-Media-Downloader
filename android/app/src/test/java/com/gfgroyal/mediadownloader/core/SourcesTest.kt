package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.boolean
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.assertFalse
import org.junit.Test

/** Link classification, checked against the desktop's classification of its own test links (sources.json). */
class SourcesTest {
    @Test
    fun everyLinkIsClassifiedAsOnTheDesktop() {
        val cases = Vectors.load("sources.json") as JsonArray
        assertTrue(cases.size > 40)
        for (case in cases.map { it.jsonObject }) {
            val url = case.getValue("url").string
            val expectedError = case["error"]?.jsonPrimitive?.content
            val result = runCatching { sourceFromUrl(url) }
            if (expectedError != null) {
                assertEquals(url, expectedError, (result.exceptionOrNull() as? IllegalArgumentException)?.message)
                continue
            }
            val source = result.getOrElse { throw AssertionError("$url: ${it.message}", it) }
            assertEquals(url, case.getValue("kind").string, source.kind)
            assertEquals(url, case.getValue("source_id").string, source.sourceId)
            assertEquals(url, case.getValue("site").string, source.site)
            assertEquals(url, case.getValue("tab").string, source.tab)
            assertEquals(url, case.getValue("video_id").string, source.videoId)
            assertEquals(url, case.getValue("archive_key").string, source.archiveKey)
            assertEquals(url, case.getValue("is_collection").jsonPrimitive.boolean, source.isCollection)
            assertEquals(url, case.getValue("canonical").string, canonicalUrl(source, url))
            assertEquals(url, case.getValue("likely_media").jsonPrimitive.boolean, likelyMedia(url))
        }
    }

    @Test
    fun sharedTextYieldsItsLink() {
        assertEquals("https://youtu.be/jNQXAC9IVRw", findLink("Watch this! https://youtu.be/jNQXAC9IVRw."))
        assertEquals("https://youtu.be/jNQXAC9IVRw", findLink("  youtu.be/jNQXAC9IVRw "))
        assertEquals("", findLink("no link here"))
    }

    @Test
    fun autoSavesMusicLinksAsAudio() {
        assertEquals("audio", autoKind("https://music.youtube.com/watch?v=jNQXAC9IVRw"))
        assertEquals("audio", autoKind("https://soundcloud.com/band/song"))
        assertEquals("audio", autoKind("https://artist.bandcamp.com/track/song"))
        assertEquals("video", autoKind("https://www.youtube.com/watch?v=jNQXAC9IVRw"))
        assertEquals("video", autoKind("not a link"))
    }

    @Test
    fun queriesAreEscapedAsPythonEscapesThem() {
        assertEquals(listOf("q" to "x y", "z" to "é", "blank" to ""), parseQsl("q=x+y&z=%C3%A9&blank"))
        assertEquals("q=x+y&z=%C3%A9&s=a%2Fb%3A", urlEncode(listOf("q" to "x y", "z" to "é", "s" to "a/b:")))
        val parts = urlSplit("HTTPS://User@Example.COM:8080/a/b?c=d#e")
        assertEquals(listOf("https", "example.com", "/a/b", "c=d", "e"), listOf(parts.scheme, parts.hostname, parts.path, parts.query, parts.fragment))
    }

    @Test
    fun aVideoInAPlaylistIsReadFirstAndAnyOtherLinkAsItIs() {
        val inList = sourceFromUrl("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLrAXtmErZgOeiKm4sgNOknGvNjby9efdf")
        assertEquals(Source("video", "dQw4w9WgXcQ"), readFirst(inList))
        for (link in listOf("https://films.test/videos/harbour-123", "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://vimeo.com/76979871")) {
            assertEquals(sourceFromUrl(link), readFirst(sourceFromUrl(link)))
        }
    }

    @Test
    fun onlyTheMixesYouTubeMakesUpAreEndless() {
        assertTrue(isMix(sourceFromUrl("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDdQw4w9WgXcQ")))
        assertTrue(isMix(sourceFromUrl("https://music.youtube.com/watch?v=dQw4w9WgXcQ&list=RDAMVMdQw4w9WgXcQ")))
        assertFalse(isMix(sourceFromUrl("https://music.youtube.com/playlist?list=RDCLAK5uy_abc")))
        assertFalse(isMix(sourceFromUrl("https://www.youtube.com/playlist?list=PLabc")))
        assertFalse(isMix(sourceFromUrl("https://youtu.be/dQw4w9WgXcQ")))
    }
}
