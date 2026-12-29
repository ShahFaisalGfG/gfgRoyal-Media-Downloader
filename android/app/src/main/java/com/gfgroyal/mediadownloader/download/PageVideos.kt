package com.gfgroyal.mediadownloader.download

import android.util.Log
import com.gfgroyal.mediadownloader.core.STRICT_JSON
import com.gfgroyal.mediadownloader.data.Seal
import kotlinx.serialization.json.JsonObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.GeneralSecurityException
import java.util.zip.GZIPInputStream
import java.util.zip.GZIPOutputStream

/**
 * The details of the videos found in the Browser that aren't downloaded yet, by download, so that they go on after
 * the app was stopped, and the names of the downloads for a gfgLock vault. The details hold the page's cookies, and
 * for Incognito what the video is called, so each file in [folder] is encrypted, and goes with its download.
 */
class PageVideos(private val folder: File, private val seal: Seal) {
    private fun file(id: Long) = File(folder, "$id.bin")

    /** Keep a download's details; false when they can't be, and it lasts as long as the app runs. */
    @Synchronized fun keep(id: Long, details: JsonObject): Boolean = attempt("kept") {
        folder.mkdirs()
        val packed = ByteArrayOutputStream().also { out -> GZIPOutputStream(out).use { it.write(details.toString().toByteArray()) } }.toByteArray()
        val temporary = File(folder, "$id.tmp")
        temporary.writeBytes(seal.seal(packed, id.toString()))
        Files.move(temporary.toPath(), file(id).toPath(), StandardCopyOption.REPLACE_EXISTING)
        true
    } ?: false

    /** A download's details; null when there are none that can be read. */
    @Synchronized fun read(id: Long): JsonObject? = attempt("read") {
        val kept = file(id).takeIf { it.isFile } ?: return@attempt null
        val text = GZIPInputStream(seal.open(kept.readBytes(), id.toString()).inputStream()).use { it.readBytes() }.toString(Charsets.UTF_8)
        STRICT_JSON.parseToJsonElement(text) as? JsonObject
    }

    @Synchronized fun forget(id: Long) {
        file(id).delete()
    }

    /** The downloads there are details of. */
    fun all(): List<Long> = folder.list().orEmpty().mapNotNull { it.removeSuffix(".bin").toLongOrNull() }

    private fun <T> attempt(what: String, work: () -> T?): T? = try {
        work()
    } catch (error: IOException) {
        failed(what, error)
    } catch (error: GeneralSecurityException) {
        failed(what, error)
    } catch (error: RuntimeException) { // a phone's keystore reports its own faults this way, and so does the JSON reader
        failed(what, error)
    }

    private fun failed(what: String, error: Exception): Nothing? {
        Log.w("PageVideos", "a page video's details couldn't be $what: ${error.javaClass.name}")
        return null
    }
}
