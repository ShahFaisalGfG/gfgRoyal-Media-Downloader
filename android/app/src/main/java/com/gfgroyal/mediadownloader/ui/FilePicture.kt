package com.gfgroyal.mediadownloader.ui

import android.content.Context
import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import android.util.LruCache
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.platform.LocalContext
import androidx.core.graphics.drawable.toBitmap
import androidx.core.net.toUri
import coil.imageLoader
import coil.request.ImageRequest
import coil.request.SuccessResult
import com.gfgroyal.kit.smallPicture
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.data.LibraryItem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/**
 * The pictures inside videos and songs that have no thumbnail of their own, such as those of an unlocked
 * gfgLock vault. They stay in memory, and closing a player drops them: nothing of a vault is written here.
 */
object FilePictures {
    private const val EDGE = 384
    private val kept = object : LruCache<String, Bitmap>(12 * 1024 * 1024) {
        override fun sizeOf(key: String, value: Bitmap) = value.byteCount
    }

    // One at a time: the player is decoding too.
    private val turn = Mutex()

    fun get(uri: String): Bitmap? = kept.get(uri)

    suspend fun load(context: Context, uri: String, kind: String): Bitmap? = turn.withLock {
        get(uri) ?: withContext(Dispatchers.IO) {
            // A file that can't be read, or that its app shares no longer, has no picture.
            runCatching {
                if (kind == "image") return@runCatching photo(context, uri)
                val reader = MediaMetadataRetriever()
                try {
                    reader.setDataSource(context, uri.toUri())
                    reader.smallPicture(EDGE, kind == "video")
                } finally {
                    reader.release()
                }
            }.getOrNull()?.also { kept.put(uri, it) }
        }
    }

    private suspend fun photo(context: Context, uri: String): Bitmap? {
        val request = ImageRequest.Builder(context).data(uri).size(EDGE).allowHardware(false).build()
        return (context.imageLoader.execute(request) as? SuccessResult)?.drawable?.toBitmap()
    }

    /** The player closed. */
    fun forget() = kept.evictAll()
}

/**
 * The cover of a saved [file]: the [thumbnail] its site gave, or else the picture inside it. That one is kept in a
 * small size for the Trash, unless the file is a private one, which leaves nothing there.
 */
@Composable
fun rememberCover(thumbnail: String, file: LibraryItem?): Any? {
    val context = LocalContext.current
    val cover by produceState<Any?>(file?.let { FilePictures.get(it.uri) }, thumbnail, file?.uri, file?.missing) {
        if (thumbnail.isNotEmpty() || file == null) return@produceState
        val covers = context.app.queue.covers
        if (file.missing) {
            value = withContext(Dispatchers.IO) { covers.find(file.id) }
            return@produceState
        }
        val picture = FilePictures.load(context, file.uri, file.kind)
        value = picture
        if (picture != null && file.sourceUrl.isNotEmpty()) withContext(Dispatchers.IO) { covers.keep(file.id, picture) }
    }
    return thumbnail.ifEmpty { cover }
}

/** [thumbnail], or without one the picture inside the file at [uri] (null while it loads, and for none). */
@Composable
fun rememberPicture(thumbnail: String, uri: String, kind: String): Any? {
    val context = LocalContext.current
    val inside by produceState(FilePictures.get(uri), thumbnail, uri) {
        value = if (thumbnail.isNotEmpty() || uri.isEmpty()) null else FilePictures.load(context, uri, kind)
    }
    return thumbnail.ifEmpty { inside }
}
