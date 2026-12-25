package com.gfgroyal.mediadownloader.browser

import org.junit.Assert.assertEquals
import org.junit.Test

/** The groups in the list of tabs. */
class TabSetTest {
    private fun tab(id: Int, set: Int = 0) = TabState(id, address = "https://site$id.example/", set = set)

    @Test
    fun aGroupIsOneCardWhereItsFirstTabStands() {
        val music = TabSet(7, "Music", 2)
        val shown = cards(listOf(tab(1), tab(2, 7), tab(3), tab(4, 7)), mapOf(7 to music))
        assertEquals(listOf(listOf(1), listOf(2, 4), listOf(3)), shown.map { card -> card.tabs.map { it.id } })
        assertEquals(listOf(null, music, null), shown.map { it.set })
        assertEquals(3, shown.map { it.key }.distinct().size)
    }

    @Test
    fun aTabOfAGroupThatIsGoneStandsByItself() {
        assertEquals(listOf("tab 1", "tab 2"), cards(listOf(tab(1, 9), tab(2, 9)), emptyMap()).map { it.key })
    }

    @Test
    fun aGroupWithoutANameTellsHowManyTabsItHas() {
        assertEquals(listOf("Music", "1 tab", "2 tabs"), listOf(TabSet(1, "Music").label(5), TabSet(1).label(1), TabSet(1).label(2)))
    }

    @Test
    fun newGroupsTakeTheColorUsedLeast() {
        assertEquals(0, TabSet.nextColor(emptyList()))
        assertEquals(1, TabSet.nextColor(listOf(TabSet(1, color = 0), TabSet(2, color = 2))))
        assertEquals(3, TabSet.nextColor((0 until TabSet.COLORS).filter { it != 3 }.map { TabSet(it, color = it) }))
    }
}
