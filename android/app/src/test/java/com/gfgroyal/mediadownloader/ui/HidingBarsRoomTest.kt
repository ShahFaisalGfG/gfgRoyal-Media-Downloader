package com.gfgroyal.mediadownloader.ui

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class HidingBarsRoomTest {
    @Test
    fun `a page a little longer than the screen keeps the bars, as it would jump back without them`() {
        for (room in listOf(1, 120, 239)) assertFalse(roomForPage(room, 120))
    }

    @Test
    fun `a long page, and one whose parts scroll, can have their room`() {
        for (room in listOf(-3, 0, 240, 9000)) assertTrue(roomForPage(room, 120))
    }
}
