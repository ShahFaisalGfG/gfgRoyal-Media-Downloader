package com.gfgroyal.mediadownloader.data

import android.graphics.Bitmap
import android.util.Log
import java.io.File
import java.io.IOException

/**
 * Small pictures of saved files that came without a thumbnail, by their number in the Library, so that each looks
 * the same in the Trash. A picture goes with its file's record. Nothing private or meant for a vault is kept here.
 */
class KeptCovers(private val folder: File) {
    private fun of(file: Long) = File(folder, "$file.jpg")

    /** The kept picture of [file]; null for none. */
    fun find(file: Long): File? = of(file).takeIf { it.isFile }

    fun keep(file: Long, picture: Bitmap) {
        val target = of(file)
        if (target.isFile) return
        try {
            folder.mkdirs()
            val temp = File.createTempFile("cover", ".tmp", folder)
            val whole = temp.outputStream().use { picture.compress(Bitmap.CompressFormat.JPEG, QUALITY, it) }
            if (!whole || !temp.renameTo(target)) temp.delete()
        } catch (error: IOException) {
            // The card shows the file's own picture as long as the file is there.
            Log.i("KeptCovers", "a cover wasn't kept: ${error.message}")
        }
    }

    fun forget(file: Long) {
        of(file).delete()
    }

    private companion object {
        const val QUALITY = 85
    }
}
