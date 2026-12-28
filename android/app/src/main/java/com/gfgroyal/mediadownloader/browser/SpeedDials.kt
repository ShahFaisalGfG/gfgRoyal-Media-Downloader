package com.gfgroyal.mediadownloader.browser

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.Log
import androidx.core.content.edit
import androidx.core.graphics.scale
import com.gfgroyal.mediadownloader.core.SHARP
import com.gfgroyal.mediadownloader.core.START_PAGES
import com.gfgroyal.mediadownloader.core.iconLinks
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.data.DialDao
import com.gfgroyal.mediadownloader.data.SpeedDial
import com.gfgroyal.mediadownloader.engine.Http
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * The speed dial's tiles and their icons. An icon is asked of the site itself, once, without cookies: a
 * service that hands out icons would learn which sites are on the speed dial.
 */
class SpeedDials(context: Context, private val dials: DialDao, private val userAgent: String) {
    private val prefs = context.getSharedPreferences("browser", Context.MODE_PRIVATE)
    private val folder = File(context.filesDir, "site_icons")
    private val fetching = Mutex()
    private val found = MutableStateFlow(emptyMap<String, File>())
    val all: Flow<List<SpeedDial>> = dials.all()
    /** The icons there are, by site. */
    val icons: StateFlow<Map<String, File>> = found.asStateFlow()

    /** Put the first sites on a new speed dial, then get the icons that are missing, or are only small. */
    suspend fun prepare() = fetching.withLock {
        if (!prefs.getBoolean(FILLED, false)) {
            if (dials.everything().isEmpty()) dials.insert(START_PAGES.mapIndexed { place, (title, address) -> SpeedDial(address = address, title = title, position = place) })
            prefs.edit { putBoolean(FILLED, true) }
        }
        withContext(Dispatchers.IO) { fetchIcons(dials.everything().map { it.address }) }
    }

    /** Add a page at the end; false when it is there already. */
    suspend fun add(address: String, title: String): Boolean {
        val there = dials.everything()
        if (there.any { it.address == address }) return false
        dials.insert(listOf(SpeedDial(address = address, title = title, position = (there.maxOfOrNull { it.position } ?: -1) + 1)))
        return true
    }

    suspend fun change(dial: SpeedDial, address: String, title: String) = dials.update(listOf(dial.copy(address = address, title = title)))

    suspend fun remove(dial: SpeedDial) = dials.delete(dial.id)

    /** Keep the tiles in this order. */
    suspend fun arrange(ids: List<Long>) {
        val places = ids.withIndex().associate { (place, id) -> id to place }
        dials.update(dials.everything().map { it.copy(position = places[it.id] ?: (ids.size + it.position)) })
    }

    // ── Icons ────────────────────────────────────────────────────────────────

    private suspend fun fetchIcons(addresses: List<String>) {
        folder.mkdirs()
        val kept = addresses.associateBy(::siteOf).filterKeys { it.isNotEmpty() }
        // Those of tiles that are gone go too.
        folder.listFiles().orEmpty().filter { it.nameWithoutExtension !in kept }.forEach(File::delete)
        found.value = kept.keys.map { it to icon(it) }.filter { it.second.exists() }.toMap()
        val some = Semaphore(AT_ONCE)
        coroutineScope {
            kept.filterKeys { !isSharp(it) && !triedLately(it) }.map { (site, address) ->
                async {
                    some.withPermit {
                        val image = fetch(address)
                        if (image == null || image.width < SHARP) File(folder, "$site.none").writeBytes(ByteArray(0))
                        if (image != null) {
                            icon(site).outputStream().use { image.compress(Bitmap.CompressFormat.PNG, 100, it) }
                            found.update { it + (site to icon(site)) }
                        }
                    }
                }
            }.awaitAll()
        }
    }

    private fun icon(site: String) = File(folder, "$site.png")

    private fun isSharp(site: String): Boolean = icon(site).exists() && sizeOf { BitmapFactory.decodeFile(icon(site).path, it) }.outWidth >= SHARP

    private fun triedLately(site: String): Boolean =
        System.currentTimeMillis() - File(folder, "$site.none").lastModified() < TimeUnit.DAYS.toMillis(RETRY_DAYS)

    /** The sharpest icon the page names, in a size for a tile; null when it has none that can be read. */
    private fun fetch(address: String): Bitmap? {
        val (page, html) = try {
            get(address, MAX_PAGE_BYTES).let { it.first to it.second.decodeToString() }
        } catch (error: IOException) {
            Log.i(TAG, "a site's page couldn't be read for its icon: ${error.javaClass.simpleName}")
            address to ""
        }
        var best: Bitmap? = null
        for (link in iconLinks(html, page)) {
            val icon = try {
                picture(get(link, MAX_ICON_BYTES).second)
            } catch (error: IOException) {
                null
            } ?: continue
            // What a page says of an icon's size isn't always so.
            if (icon.width > (best?.width ?: 0)) best = icon
            if (icon.width >= SHARP) break
        }
        return best
    }

    private fun get(address: String, limit: Int): Pair<String, ByteArray> =
        Http.get(address, userAgent, { it.startsWith("https://") }, timeoutMs = TIMEOUT_MS).use { answer ->
            if (answer.code != 200) throw IOException("HTTP ${answer.code}")
            answer.finalUrl to answer.readLimited(limit)
        }

    private fun picture(bytes: ByteArray): Bitmap? {
        val size = sizeOf { BitmapFactory.decodeByteArray(bytes, 0, bytes.size, it) }
        if (size.outWidth !in MIN_SIDE..MAX_SIDE || size.outHeight !in MIN_SIDE..MAX_SIDE) return null
        val image = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: return null
        return if (image.width <= TILE_SIDE) image else image.scale(TILE_SIDE, TILE_SIDE * image.height / image.width)
    }

    /** What [decode] reads of a picture without its pixels. */
    private fun sizeOf(decode: (BitmapFactory.Options) -> Unit) = BitmapFactory.Options().apply { inJustDecodeBounds = true }.also(decode)

    companion object {
        private const val TAG = "SpeedDials"
        private const val FILLED = "speed_dial_filled"
        private const val AT_ONCE = 3
        private const val RETRY_DAYS = 7L
        private const val TIMEOUT_MS = 10_000
        private const val MAX_PAGE_BYTES = 1024 * 1024
        private const val MAX_ICON_BYTES = 512 * 1024
        private const val MIN_SIDE = 16
        private const val MAX_SIDE = 1024
        private const val TILE_SIDE = 192

        /** The name a site's icon is kept under: its server. */
        fun siteOf(address: String): String = urlSplit(address).hostname.lowercase().filter { it.isLetterOrDigit() || it == '.' || it == '-' }
    }
}
