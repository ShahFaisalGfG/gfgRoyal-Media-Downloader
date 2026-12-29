package com.gfgroyal.mediadownloader.browser

/** A group the user made of some of a mode's tabs, with its name and the place of its color among the choices. */
data class TabSet(val id: Int, val name: String = "", val color: Int = 0) {
    /** Its name, or how many [tabs] it has. */
    fun label(tabs: Int): String = name.ifEmpty { if (tabs == 1) "1 tab" else "$tabs tabs" }

    companion object {
        const val COLORS = 6

        /** The color fewest of the [others] have, so groups made one after the other look different. */
        fun nextColor(others: Collection<TabSet>): Int = (0 until COLORS).minBy { color -> others.count { it.color == color } }
    }
}

/** A card of the list of tabs: a tab by itself, or all tabs of a [set]. A group that was closed is kept, and isn't [open]. */
data class TabCard(val tabs: List<TabState>, val set: TabSet? = null, val open: Boolean = true) {
    val key: String get() = if (set != null) "set ${set.id}" else "tab ${tabs.first().id}"
}

/** The [tabs] as the list shows them: a group stands where its first tab does. */
fun cards(tabs: List<TabState>, sets: Map<Int, TabSet>): List<TabCard> =
    tabs.groupBy { if (it.set in sets) "set ${it.set}" else "tab ${it.id}" }.values.map { TabCard(it, sets[it.first().set]) }
