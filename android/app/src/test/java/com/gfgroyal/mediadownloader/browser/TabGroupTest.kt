package com.gfgroyal.mediadownloader.browser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** The order of the tabs and which is in front, as on the desktop (`tests/core/test_tabs.py`). */
class TabGroupTest {
    private fun group(vararg tabs: String) = TabGroup<String>().apply { tabs.forEach { add(it) } }

    @Test
    fun aLinkOpensBesideItsTab() {
        val tabs = group("a", "b")
        tabs.add("c", beside = "a")
        tabs.add("d", beside = "gone")
        assertEquals(listOf("a", "c", "b", "d") to "a", tabs.tabs.toList() to tabs.front)
    }

    @Test
    fun closingShowsTheTabThatOpenedItOrTheNeighbour() {
        val tabs = group("a", "b", "c", "d")
        tabs.show("d")
        tabs.remove("d", opener = "a")
        assertEquals("a", tabs.front)
        tabs.remove("a", opener = "d")
        assertEquals("b", tabs.front)
        tabs.show("c")
        tabs.remove("b")
        assertEquals("c", tabs.front)
        tabs.remove("c")
        assertEquals(emptyList<String>(), tabs.tabs.toList())
        assertNull(tabs.front)
    }

    @Test
    fun movedTabsKeepTheirOrder() {
        val tabs = group("a", "b", "c", "d", "e")
        tabs.move(listOf("d", "a"), beside = "c", after = true)
        assertEquals(listOf("b", "c", "a", "d", "e"), tabs.tabs.toList())
        tabs.move(listOf("e"), beside = "b", after = false)
        assertEquals(listOf("e", "b", "c", "a", "d"), tabs.tabs.toList())
        tabs.move(listOf("a", "b"), beside = "b", after = true)
        assertEquals(listOf("e", "b", "a", "c", "d"), tabs.tabs.toList())
        assertEquals("a", tabs.front)
    }

    @Test
    fun closedTabsReturnToTheirPlace() {
        val tabs = group("b", "d")
        tabs.add("a", place = 0)
        tabs.add("c", place = 2)
        tabs.add("z", place = 40)
        assertEquals(listOf("a", "b", "c", "d", "z"), tabs.tabs.toList())
    }

    @Test
    fun restoredTabsGoBeforeTheOnesThere() {
        val tabs = group("new")
        tabs.addFirst(listOf("a", "b"))
        assertEquals(listOf("a", "b", "new") to "new", tabs.tabs.toList() to tabs.front)
        tabs.show("gone")
        assertEquals("new", tabs.front)
    }
}
