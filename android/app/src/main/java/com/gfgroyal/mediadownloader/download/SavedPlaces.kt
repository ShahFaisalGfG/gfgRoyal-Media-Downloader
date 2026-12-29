package com.gfgroyal.mediadownloader.download

import android.net.Uri
import com.gfgroyal.mediadownloader.data.LibraryDao
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.sidecarFiles
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

/**
 * Whether the files of the Library are where they were saved. One that was deleted or moved away in another app
 * goes to the Library's Trash, and its download leaves Downloads; put back, both show as before.
 */
class SavedPlaces(private val library: LibraryDao, private val saver: MediaSaver, private val queue: DownloadQueue) {
    /** Look now and every few seconds, until this is cancelled. */
    suspend fun watch() {
        while (true) {
            val started = System.nanoTime()
            check()
            // Many files on a slow card take a while; most of the time is left to everything else.
            delay(maxOf(EVERY_MS, REST * (System.nanoTime() - started) / 1_000_000))
        }
    }

    suspend fun check() = withContext(Dispatchers.IO) {
        for (item in library.known()) {
            val uri = Uri.parse(item.uri)
            val path = item.path.ifEmpty { saver.pathTo(uri) }
            val missing = !saver.isThere(uri, path)
            if (path != item.path || missing != item.missing) library.place(item.id, path, missing)
        }
    }

    /** [item] with an address it can be opened by; null when that needs the user's permission first. */
    suspend fun reach(item: LibraryItem): LibraryItem? = withContext(Dispatchers.IO) {
        if (saver.canRead(Uri.parse(item.uri))) return@withContext item
        val now = item.path.ifEmpty { null }?.let { saver.addressOf(it) }?.takeIf(saver::canRead) ?: return@withContext null
        library.readdress(item.id, now.toString())
        item.copy(uri = now.toString())
    }

    /**
     * Delete a saved file with its subtitles and lyrics; false when Android doesn't let the app, and it all stays. A
     * deleted file goes to the Library's Trash, from where its link downloads it again. One without a link leaves
     * nothing, not even its download once all of that is gone.
     */
    suspend fun delete(item: LibraryItem): Boolean = withContext(Dispatchers.IO) {
        val now = reach(item)
        val uri = Uri.parse((now ?: item).uri)
        if (now != null && !saver.delete(uri)) return@withContext false
        if (item.path.isNotEmpty() && saver.isThere(uri, item.path)) return@withContext false
        item.sidecarFiles.forEach { saver.delete(Uri.parse(it.uri)) }
        if (item.sourceUrl.isNotEmpty()) library.place(item.id, item.path, missing = true) else queue.forgetFiles(listOf(item))
        true
    }

    private companion object {
        const val EVERY_MS = 4000L
        const val REST = 10
    }
}
