package com.gfgroyal.mediadownloader.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class OutsideFilesTest {
    private val uris = listOf("content://x/1", "content://x/2", "content://x/3")
    private val names = listOf("One.mp3", "Two.flac", "Three.mp3")

    @Test
    fun theOpenedFilePlaysAmongItsNeighbours() {
        val files = outsideFiles("content://x/2", "audio/flac", uris, names)!!
        assertEquals(listOf("One", "Two", "Three"), files.items.map { it.title })
        assertEquals(1, files.start)
        assertTrue(files.items.all { it.isOutside && it.kind == "audio" })
        assertEquals(3, files.items.map { it.id }.toSet().size)
        // The audio player takes them as they are, starting at the opened one.
        assertEquals(files.items to 1, playQueue(files.items, files.items[1]))
    }

    @Test
    fun aFileAloneOrWithAListThatLacksItStillOpens() {
        assertEquals(listOf("content://x/9"), outsideFiles("content://x/9", "video/mp4", uris, names)!!.items.map { it.uri })
        assertEquals("clip", outsideFiles("content://x/storage/clip.mp4", "video/mp4", emptyList(), emptyList())!!.items.single().title)
        assertEquals(0, outsideFiles("content://x/1", "image/png", uris, emptyList())!!.start) // names left out
    }

    @Test
    fun otherKindsAreRefused() {
        assertNull(outsideFiles("content://x/1", "application/pdf", uris, names))
        assertNull(outsideFiles("content://x/1", "", uris, names))
    }
}
