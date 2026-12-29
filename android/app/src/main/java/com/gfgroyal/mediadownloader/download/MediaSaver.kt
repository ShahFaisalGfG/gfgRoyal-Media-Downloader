package com.gfgroyal.mediadownloader.download

import android.Manifest
import android.content.ContentResolver
import android.content.ContentUris
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.util.Log
import android.webkit.MimeTypeMap
import androidx.annotation.RequiresApi
import androidx.core.content.ContextCompat
import androidx.documentfile.provider.DocumentFile
import com.gfgroyal.mediadownloader.core.APP_FOLDER
import com.gfgroyal.mediadownloader.core.DOWNLOAD_FOLDER
import com.gfgroyal.mediadownloader.core.MediaKind
import com.gfgroyal.mediadownloader.core.SavePlace
import com.gfgroyal.mediadownloader.core.SaveRoute
import com.gfgroyal.mediadownloader.core.chooseSaveRoute
import com.gfgroyal.mediadownloader.core.savePlace
import com.gfgroyal.mediadownloader.data.Settings
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.io.IOException
import kotlin.coroutines.resume

/** One file saved to shared storage: its address, the name it got, its folder ("gfgRoyal/Audio"), and its type. */
data class SavedFile(val uri: Uri, val displayName: String, val folder: String, val mime: String, val size: Long)

/**
 * Saves finished downloads in Download/gfgRoyal, with Audio, Video, and Image inside and a list's files
 * in a folder named after it, or in the folder picked in Settings (core/SaveFolders.kt chooses the
 * route). Android 10 and later write Download through MediaStore, which needs no permission; Android 8
 * and 9 write it directly with the storage permission. Each file is then indexed, so the gallery, music
 * players, and Files list it.
 */
class MediaSaver(private val context: Context, private val settings: Settings) {
    private val resolver: ContentResolver get() = context.contentResolver

    /** Whether the next download needs the storage permission first (Android 8 and 9, with no folder picked). */
    fun needsPermission(): Boolean = route() == SaveRoute.Direct &&
        ContextCompat.checkSelfPermission(context, Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED

    /** Whether the picked folder is still granted and still there. */
    fun treeGranted(): Boolean {
        val tree = settings.current.saveTreeUri.ifEmpty { return false }.let(Uri::parse)
        val held = resolver.persistedUriPermissions.any { it.uri == tree && it.isWritePermission }
        return held && DocumentFile.fromTreeUri(context, tree)?.exists() == true
    }

    /** How files reach their folder now. */
    fun route(): SaveRoute = chooseSaveRoute(Build.VERSION.SDK_INT, treeGranted())

    /** The folder files go to now, as people read it: "Download/gfgRoyal" or the picked folder's name. */
    fun currentRootLabel(): String = savePlace(route(), "", "", settings.current.saveTreeName).root

    /** Where a file of [extension] from a download whose own folder is [subfolder] ("" or "Road Trip") goes. */
    fun placeFor(extension: String, subfolder: String): SavePlace =
        savePlace(route(), extension, subfolder, settings.current.saveTreeName)

    /**
     * Keep the folder the owner picked: hold its grant across restarts, make Audio, Video, and Image in it,
     * and remember it. A folder picked before keeps its grant, which the Library's files in it need. Returns its name. Throws SecurityException when Android refuses the grant.
     */
    fun adoptTree(tree: Uri): String {
        resolver.takePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        val root = DocumentFile.fromTreeUri(context, tree) ?: throw IOException("Android gave no access to that folder")
        for (kind in MediaKind.entries) {
            if (root.findFile(kind.folder)?.isDirectory != true) root.createDirectory(kind.folder)
        }
        val name = root.name ?: APP_FOLDER
        settings.update { it.copy(saveTreeUri = tree.toString(), saveTreeName = name) }
        return name
    }

    /** Go back to Download/gfgRoyal. The picked folder keeps its grant: the Library's files in it still open through it. */
    fun useDownloadFolder() = settings.update { it.copy(saveTreeUri = "", saveTreeName = "") }

    /** The names already in [place], lower-cased, so a new file never takes one. */
    fun occupiedNames(place: SavePlace): Set<String> = when (place.route) {
        SaveRoute.Direct -> directDir(place).list().orEmpty().map { it.lowercase() }.toSet()
        SaveRoute.Tree -> treeDir(place, create = false)?.listFiles().orEmpty().mapNotNull { it.name?.lowercase() }.toSet()
        SaveRoute.Downloads -> if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) downloadNames(place) else emptySet()
    }

    /** Copy [file] into [place] as [displayName]; the staged file is deleted once the copy is complete. */
    suspend fun save(file: File, place: SavePlace, displayName: String): SavedFile {
        val mime = mimeOf(displayName)
        val saved = when (place.route) {
            SaveRoute.Direct -> saveDirect(file, place, displayName, mime)
            SaveRoute.Tree -> saveToTree(file, place, displayName, mime)
            SaveRoute.Downloads -> if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) saveToDownloads(file, place, displayName, mime)
            else throw IOException("This Android version has no Download folder for apps")
        }
        file.delete()
        return saved
    }

    /** Save a file that belongs beside a video or song (subtitles, lyrics, a cover) in the same folder; null when it can't be saved. */
    suspend fun saveSidecar(file: File, place: SavePlace, displayName: String): SavedFile? = try {
        save(file, place, displayName)
    } catch (error: Exception) {
        Log.i(TAG, "${file.name} can't go in ${place.label}: ${error.message}")
        null
    }

    @Suppress("DEPRECATION") // writable on Android 8 and 9 with the permission
    private fun directDir(place: SavePlace): File =
        File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), (listOf(APP_FOLDER) + place.segments).joinToString("/"))

    private suspend fun saveDirect(file: File, place: SavePlace, displayName: String, mime: String): SavedFile {
        val dir = directDir(place)
        if (!dir.isDirectory && !dir.mkdirs()) {
            throw IOException("The app can't write to the phone's storage. Allow its storage access in Android's settings.")
        }
        val target = File(dir, displayName)
        if (!file.renameTo(target)) file.copyTo(target, overwrite = false, bufferSize = BUFFER)
        val uri = scan(target.path, mime) ?: Uri.fromFile(target)
        return SavedFile(uri, displayName, place.label, mime, target.length())
    }

    /** The picked folder's [place], made when [create]; null when it isn't there or the grant is gone. */
    private fun treeDir(place: SavePlace, create: Boolean): DocumentFile? {
        var dir = DocumentFile.fromTreeUri(context, Uri.parse(settings.current.saveTreeUri)) ?: return null
        for (name in place.segments) {
            val next = dir.findFile(name)?.takeIf { it.isDirectory }
            dir = next ?: (if (create) dir.createDirectory(name) else null) ?: return null
        }
        return dir
    }

    private suspend fun saveToTree(file: File, place: SavePlace, displayName: String, mime: String): SavedFile {
        val dir = treeDir(place, create = true) ?: throw IOException("The save folder can't be written. Pick it again in Settings.")
        // An unspecific type keeps the name exactly as given; a known type can make Android add an extension.
        val doc = dir.createFile("application/octet-stream", displayName) ?: throw IOException("Android refused to add $displayName to ${place.label}")
        try {
            resolver.openOutputStream(doc.uri, "w")?.use { out -> file.inputStream().use { it.copyTo(out, BUFFER) } }
                ?: throw IOException("Android gave no way to write $displayName")
        } catch (error: Exception) {
            doc.delete()
            throw error
        }
        val name = doc.name ?: displayName
        // Files written through a folder grant aren't always indexed at once; the scan makes sure.
        pathOf(doc.uri)?.let { scan(it, mime) }
        return SavedFile(doc.uri, name, place.label, mime, file.length())
    }

    @RequiresApi(Build.VERSION_CODES.Q)
    private fun downloadNames(place: SavePlace): Set<String> {
        val names = mutableSetOf<String>()
        val selection = "${MediaStore.MediaColumns.RELATIVE_PATH} = ?"
        resolver.query(MediaStore.Downloads.EXTERNAL_CONTENT_URI, arrayOf(MediaStore.MediaColumns.DISPLAY_NAME), selection,
            arrayOf(place.relativePath), null)?.use { cursor ->
            while (cursor.moveToNext()) cursor.getString(0)?.let { names.add(it.lowercase()) }
        }
        return names
    }

    @RequiresApi(Build.VERSION_CODES.Q)
    private fun saveToDownloads(file: File, place: SavePlace, displayName: String, mime: String): SavedFile {
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, displayName)
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, place.relativePath)
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
            ?: throw IOException("Android refused to add $displayName to ${place.label}")
        try {
            resolver.openOutputStream(uri, "w")?.use { out -> file.inputStream().use { it.copyTo(out, BUFFER) } }
                ?: throw IOException("Android gave no way to write $displayName")
            resolver.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
        } catch (error: Exception) {
            resolver.delete(uri, null, null)
            throw error
        }
        // MediaStore may have changed the name ("Talk (1).mp4") if another app took it meanwhile.
        val name = resolver.query(uri, arrayOf(MediaStore.MediaColumns.DISPLAY_NAME), null, null, null)?.use {
            if (it.moveToFirst()) it.getString(0) else null
        } ?: displayName
        return SavedFile(uri, name, place.label, mime, file.length())
    }

    /** Tell Android's media index about [path] (added, changed, or gone); its MediaStore address, or null. */
    private suspend fun scan(path: String, mime: String?): Uri? = withTimeoutOrNull(SCAN_TIMEOUT_MS) {
        suspendCancellableCoroutine { done ->
            MediaScannerConnection.scanFile(context, arrayOf(path), mime?.let { arrayOf(it) }) { _, uri -> done.resume(uri) }
        }
    }

    /** The file path behind a storage document ("primary:gfgRoyal/Audio/Song.mp3"), or null for other providers. */
    @Suppress("DEPRECATION") // the primary volume's path, for the media scanner
    private fun pathOf(document: Uri): String? {
        if (document.authority != EXTERNAL_STORAGE_AUTHORITY) return null
        val id = runCatching { DocumentsContract.getDocumentId(document) }.getOrNull() ?: return null
        val volume = id.substringBefore(':')
        val rest = id.substringAfter(':', "")
        val base = if (volume == "primary") Environment.getExternalStorageDirectory().path else "/storage/$volume"
        return "$base/$rest"
    }

    /** The path of the file at [uri]; "" when Android doesn't tell. */
    @Suppress("DEPRECATION") // still filled in, and the only way to notice that a file was moved
    fun pathTo(uri: Uri): String = when {
        uri.scheme == "file" -> uri.path
        DocumentsContract.isDocumentUri(context, uri) -> pathOf(uri)
        else -> runCatching {
            resolver.query(uri, arrayOf(MediaStore.MediaColumns.DATA), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
        }.getOrNull()
    }.orEmpty()

    /** Whether the file at [uri] is still at [path], where it was saved. */
    fun isThere(uri: Uri, path: String): Boolean = when {
        // From Android 11, an app can tell that a file is there even when another app put it back.
        path.isNotEmpty() && (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R || uri.scheme == "file") -> File(path).exists()
        DocumentsContract.isDocumentUri(context, uri) -> DocumentFile.fromSingleUri(context, uri)?.exists() == true
        else -> exists(uri) && pathTo(uri) == path
    }

    fun canRead(uri: Uri): Boolean = try {
        resolver.openFileDescriptor(uri, "r")?.use { true } == true
    } catch (error: IOException) {
        false
    } catch (error: SecurityException) {
        false
    }

    /**
     * The address Android's media index has for the file at [path] now; null when it has none for this app. A file
     * another app has just put there may still wait for the index, so it is scanned.
     */
    suspend fun addressOf(path: String): Uri? = indexed(path) ?: scan(path, null)?.let { indexed(path) }

    @Suppress("DEPRECATION")
    private fun indexed(path: String): Uri? {
        val files = MediaStore.Files.getContentUri("external")
        return resolver.query(files, arrayOf(MediaStore.MediaColumns._ID), "${MediaStore.MediaColumns.DATA} = ?", arrayOf(path), null)
            ?.use { if (it.moveToFirst()) ContentUris.withAppendedId(files, it.getLong(0)) else null }
    }

    /** Delete a saved file; false when Android needs the user's consent (a file from an earlier install). */
    suspend fun delete(uri: Uri): Boolean = withContext(Dispatchers.IO) { deleteAt(uri) }

    private suspend fun deleteAt(uri: Uri): Boolean = try {
        when {
            uri.scheme == "file" -> File(uri.path.orEmpty()).let { file -> file.delete().also { scan(file.path, null) } }
            DocumentsContract.isDocumentUri(context, uri) -> {
                val path = pathOf(uri)
                DocumentsContract.deleteDocument(resolver, uri).also { path?.let { scan(it, null) } }
            }
            else -> resolver.delete(uri, null, null) > 0 || !exists(uri)
        }
    } catch (error: SecurityException) {
        false
    } catch (error: java.io.FileNotFoundException) {
        true // already gone
    }

    private fun exists(uri: Uri): Boolean =
        runCatching { resolver.query(uri, arrayOf(MediaStore.MediaColumns._ID), null, null, null)?.use { it.count > 0 } }.getOrNull() == true

    companion object {
        /** The documents provider of the phone's own storage, which the folder picker hands out. */
        const val EXTERNAL_STORAGE_AUTHORITY = "com.android.externalstorage.documents"
        private const val BUFFER = 256 * 1024
        private const val SCAN_TIMEOUT_MS = 10_000L
        private const val TAG = "MediaSaver"
        private val EXTRA_TYPES = mapOf(
            "mkv" to "video/x-matroska", "webm" to "video/webm", "opus" to "audio/ogg", "ogg" to "audio/ogg",
            "m4a" to "audio/mp4", "flac" to "audio/flac", "wav" to "audio/wav", "srt" to "application/x-subrip",
            "vtt" to "text/vtt",
            // Not text/plain, which MediaStore would save as "Song.lrc.txt".
            "lrc" to "application/octet-stream",
        )

        /** The MIME type for a file name ("video/mp4"); the ones Android's table lacks come from [EXTRA_TYPES]. */
        fun mimeOf(name: String): String {
            val extension = name.substringAfterLast('.', "").lowercase()
            return EXTRA_TYPES[extension] ?: MimeTypeMap.getSingleton().getMimeTypeFromExtension(extension) ?: "application/octet-stream"
        }

        /** The storage document the folder picker opens at. */
        fun pickerStart(): Uri = DocumentsContract.buildDocumentUri(EXTERNAL_STORAGE_AUTHORITY, "primary:$DOWNLOAD_FOLDER")
    }
}
