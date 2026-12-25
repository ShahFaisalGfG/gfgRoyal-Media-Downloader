package com.gfgroyal.mediadownloader.core

import java.net.URL

/** The speed dial: the sites it starts with, and where a site keeps its icon (the desktop's `core/speed_dial.py`). */
val START_PAGES: List<Pair<String, String>> = listOf(
    "YouTube" to "https://www.youtube.com/",
    "YouTube Music" to "https://music.youtube.com/",
    "Facebook" to "https://www.facebook.com/",
    "Instagram" to "https://www.instagram.com/",
    "TikTok" to "https://www.tiktok.com/",
    "X" to "https://x.com/",
    "Reddit" to "https://www.reddit.com/",
    "Vimeo" to "https://vimeo.com/",
    "Dailymotion" to "https://www.dailymotion.com/",
    "SoundCloud" to "https://soundcloud.com/",
    "Twitch" to "https://www.twitch.tv/",
)

// An icon this wide or wider is sharp on a tile.
private const val SHARP = 96
private const val MAX_ICONS = 5
private val LINK_TAG = Regex("<link\\b[^>]*>", RegexOption.IGNORE_CASE)
private val ATTRIBUTE = Regex("([a-z-]+)\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s\"'>]+))", RegexOption.IGNORE_CASE)
private val ICON_SIZE = Regex("(\\d+)x\\d+", RegexOption.IGNORE_CASE)

/** The icons the page at [page] names in its [html], the best for a tile first, then where one is by custom. */
fun iconLinks(html: String, page: String): List<String> {
    val named = LINK_TAG.findAll(html).mapNotNull { tag ->
        val told = ATTRIBUTE.findAll(tag.value).associate { it.groupValues[1].lowercase() to it.groupValues.drop(2).joinToString("") }
        val rel = told["rel"].orEmpty().lowercase().split(' ')
        val apple = rel.any { it.startsWith("apple-touch-icon") }
        val address = joined(page, told["href"].orEmpty().trim().replace("&amp;", "&"))
        val drawing = "svg" in told["type"].orEmpty().lowercase() || urlSplit(address).path.lowercase().endsWith(".svg")
        if (!(apple || "icon" in rel) || drawing || !address.startsWith("https://")) return@mapNotNull null
        val size = ICON_SIZE.find(told["sizes"].orEmpty())?.groupValues?.get(1)?.toIntOrNull() ?: if (apple) 180 else 32
        address to size
    }.toList()
    val (sharp, small) = named.partition { it.second >= SHARP }
    val usual = listOf("/apple-touch-icon.png", "/favicon.ico").map { joined(page, it) }
    val found = sharp.sortedBy { it.second }.map { it.first } + usual.take(1) + small.sortedByDescending { it.second }.map { it.first } + usual.drop(1)
    return found.distinct().take(MAX_ICONS)
}

private fun joined(page: String, href: String): String =
    if (href.isEmpty()) "" else runCatching { URL(URL(page), href).toString() }.getOrDefault("")
