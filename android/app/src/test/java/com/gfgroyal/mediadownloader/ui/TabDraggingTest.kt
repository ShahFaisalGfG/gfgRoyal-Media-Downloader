package com.gfgroyal.mediadownloader.ui

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import org.junit.Assert.assertEquals
import org.junit.Test

/** Where a card of the list of tabs lands when it is dropped. */
class TabDraggingTest {
    private val dragging = TabDragging().apply {
        place("a", Rect(0f, 0f, 100f, 100f), button = false)
        place("b", Rect(110f, 0f, 210f, 100f), button = false)
        place("out", Rect(100f, 80f, 300f, 140f), button = true)
    }

    private fun dropAt(x: Float, y: Float, mixes: Boolean = true): String {
        var end = "nowhere"
        dragging.take("a", Offset(50f, 50f))
        dragging.carry(Offset(x - 50f, y - 50f), mixes)
        dragging.drop({ end = "held" }) { end = "${it.side} ${it.key}" }
        return end
    }

    @Test
    fun theMiddleOfACardJoinsItAndItsEdgesAreBesideIt() {
        assertEquals("BEFORE b", dropAt(115f, 40f))
        assertEquals("WITH b", dropAt(160f, 40f))
        assertEquals("AFTER b", dropAt(205f, 40f))
        assertEquals("nowhere", dropAt(500f, 500f))
    }

    @Test
    fun insideAGroupACardOnlyGoesBesideAnother() {
        assertEquals("BEFORE b", dropAt(150f, 40f, mixes = false))
        assertEquals("AFTER b", dropAt(170f, 40f, mixes = false))
    }

    @Test
    fun aButtonLiesOverTheCards() = assertEquals("WITH out", dropAt(160f, 90f))

    @Test
    fun aCardLetGoWithoutMovingWasHeld() {
        var held = 0
        dragging.take("a", Offset.Zero)
        dragging.drop({ held++ }) { held = -1 }
        assertEquals(1, held)
    }
}
