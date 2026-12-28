package com.gfgroyal.mediadownloader.download

import android.content.ContentResolver
import android.net.Uri
import com.gfgroyal.mediadownloader.core.MediaKind
import com.gfgroyal.mediadownloader.core.mediaKindOf
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.sidecarFiles
import com.gfgroyal.mediadownloader.engine.GfgLockInbox
import com.gfgroyal.mediadownloader.engine.PairedVault
import com.gfgroyal.mediadownloader.engine.VaultRefused
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException

/** The vault folder of a file saved in [folder] ("Download/gfgRoyal/Video/Road Trip" is "Video/Road Trip"). */
fun vaultFolder(folder: String, name: String): String {
    val parts = folder.trim('/').split('/')
    val kind = parts.indexOfLast { part -> MediaKind.entries.any { it.folder == part } }
    return if (kind >= 0) parts.drop(kind).joinToString("/") else mediaKindOf(name.substringAfterLast('.', "")).folder
}

/** What a move to a vault came to: files that went in, those of them that are on the phone too, and why others stayed. */
data class VaultMoved(val moved: Int, val undeleted: Int, val problem: String)

/**
 * Moves saved files into a gfgLock vault. A file goes in with its subtitles and lyrics, is deleted from the phone
 * once gfgLock has it all, and is then forgotten: its Library record, its picture, and its download once that has no
 * other file.
 */
class VaultMove(private val resolver: ContentResolver, private val saver: MediaSaver, private val places: SavedPlaces,
                private val inbox: GfgLockInbox, private val queue: DownloadQueue,
                private val forgetPicture: (String) -> Unit) {
    private val turn = Mutex()

    suspend fun move(vault: PairedVault, files: List<LibraryItem>): VaultMoved = turn.withLock {
        withContext(Dispatchers.IO) {
            var moved = 0
            var undeleted = 0
            var problem = ""
            for (item in files) {
                val file = places.reach(item)
                if (file == null) {
                    problem = "Android didn't allow opening ${item.displayName}"
                    continue
                }
                try {
                    if (!moveOne(vault, file)) undeleted++
                    moved++
                } catch (error: VaultRefused) {
                    problem = error.message.orEmpty()
                    break // gfgLock would refuse the others for the same reason
                } catch (error: IOException) {
                    problem = "${item.displayName} couldn't be opened"
                }
            }
            VaultMoved(moved, undeleted, problem)
        }
    }

    /** Move one file; false when it is in the vault, but it or something beside it couldn't be taken off the phone. */
    private suspend fun moveOne(vault: PairedVault, item: LibraryItem): Boolean {
        val into = vaultFolder(item.folder, item.displayName)
        val (beside, others) = item.sidecarFiles.partition { saver.canRead(Uri.parse(it.uri)) }
        val all = beside.map { it.uri to it.name } + (item.uri to item.displayName)
        for ((uri, name) in all) {
            inbox.add(vault, name, into) { resolver.openFileDescriptor(Uri.parse(uri), "r") ?: throw VaultRefused("$name couldn't be opened") }
        }
        val kept = all.filterNot { (uri, _) -> saver.delete(Uri.parse(uri)) }
        if (kept.none { (uri, _) -> uri == item.uri }) forget(item)
        // Subtitles that another app put back may be out of this app's reach.
        val folder = File(item.path).parentFile
        return kept.isEmpty() && others.none { item.path.isNotEmpty() && File(folder, it.name).isFile }
    }

    private suspend fun forget(item: LibraryItem) {
        queue.forgetFiles(listOf(item))
        if (item.thumbnail.isNotEmpty()) forgetPicture(item.thumbnail)
    }
}
