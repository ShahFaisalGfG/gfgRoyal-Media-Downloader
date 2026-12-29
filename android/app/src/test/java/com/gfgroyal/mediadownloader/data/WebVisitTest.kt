package com.gfgroyal.mediadownloader.data

import org.junit.Assert.assertEquals
import org.junit.Test

class WebVisitTest {
    private val pages = listOf(WebVisit("https://video.test/watch?v=1", "Harbour at night"), WebVisit("https://news.test/", "Evening news"),
        WebVisit("https://video.test/", "Video site"))

    private fun found(words: String, limit: Int = 6) = pages.matching(words, limit).map { it.address }

    @Test
    fun everyWordHasToBeInTheAddressOrTheTitle() {
        assertEquals(listOf(pages[0].address, pages[2].address), found("VIDEO"))
        assertEquals(listOf(pages[0].address), found(" video  night "))
        assertEquals(emptyList<String>(), found("video news"))
    }

    @Test
    fun onlySoManyAreGiven() = assertEquals(listOf(pages[0].address), found("test", limit = 1))
}
