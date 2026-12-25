package com.gfgroyal.mediadownloader.browser

/** The tabs of one mode, in their order, and which of them is in front. */
class TabGroup<T : Any> {
    private val order = mutableListOf<T>()
    val tabs: List<T> get() = order
    var front: T? = null
        private set

    /** Add a tab at the end, or right after [beside]. */
    fun add(tab: T, beside: T? = null) {
        val place = order.indexOf(beside)
        order.add(if (place < 0) order.size else place + 1, tab)
        if (front == null) front = tab
    }

    /** Add a tab where it stood before, or at the end when there are fewer tabs now. */
    fun add(tab: T, place: Int) {
        order.add(place.coerceIn(0, order.size), tab)
        if (front == null) front = tab
    }

    /** Put [tabs] before those there are. */
    fun addFirst(tabs: List<T>) {
        order.addAll(0, tabs)
        if (front == null) front = order.firstOrNull()
    }

    /** Move [tabs], in their order, right before or [after] another one. */
    fun move(tabs: List<T>, beside: T, after: Boolean) {
        val moving = order.filter { it in tabs && it != beside }
        if (beside !in order) return
        order.removeAll(moving)
        order.addAll(order.indexOf(beside) + if (after) 1 else 0, moving)
    }

    fun show(tab: T) {
        if (tab in order) front = tab
    }

    /** Take a tab out. In front comes the one that opened it ([opener]), or else its neighbour. */
    fun remove(tab: T, opener: T? = null) {
        val place = order.indexOf(tab)
        if (place < 0) return
        order.removeAt(place)
        if (front === tab) front = opener?.takeIf { it in order } ?: order.getOrNull(minOf(place, order.lastIndex))
    }
}
