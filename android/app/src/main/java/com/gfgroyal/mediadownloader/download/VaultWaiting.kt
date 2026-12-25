package com.gfgroyal.mediadownloader.download

import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** A finished file that belongs in a gfgLock vault, as [name] in its folder [into]; [counts] when it is the download itself, not its subtitles. */
@Serializable
data class VaultFile(val path: String, val name: String, val into: String, val counts: Boolean = true)

/**
 * The finished files of one download that its gfgLock vault hasn't taken yet, listed in the download's own
 * [folder]. When gfgLock refuses one, or the app is stopped, trying again hands them over from here
 * instead of downloading them once more.
 */
class VaultWaiting(folder: File) {
    @Serializable
    private data class Contents(val files: List<VaultFile> = emptyList(), val handed: Set<String> = emptySet(), val more: Boolean = false)

    private val list = File(folder, LIST)
    private var contents = read()

    val isEmpty: Boolean get() = contents.files.isEmpty()

    /** Whether the download had more to fetch when the files were listed. */
    val more: Boolean get() = contents.more

    /** Whether the vault already has the file that was made at [path]. */
    fun handed(path: String): Boolean = path in contents.handed

    /** List finished [files] before they are handed over. */
    fun add(files: List<VaultFile>, more: Boolean) = write(contents.copy(files = contents.files + files, more = more))

    /** Give every listed file to [hand], deleting each once it is taken. One that [hand] refuses by throwing stays listed. */
    suspend fun handOver(hand: suspend (VaultFile) -> Unit) {
        while (contents.files.isNotEmpty()) {
            val next = contents.files.first()
            val file = File(next.path)
            if (file.isFile) hand(next)
            write(contents.copy(files = contents.files.drop(1), handed = contents.handed + next.path))
            file.delete()
        }
    }

    private fun read(): Contents = try {
        if (list.isFile) Json.decodeFromString(list.readText()) else Contents()
    } catch (error: SerializationException) {
        Contents()
    } catch (error: IOException) {
        Contents()
    }

    private fun write(next: Contents) {
        list.parentFile?.mkdirs()
        val temporary = File(list.path + ".tmp")
        temporary.writeText(Json.encodeToString(next))
        Files.move(temporary.toPath(), list.toPath(), StandardCopyOption.REPLACE_EXISTING)
        contents = next
    }

    private companion object {
        const val LIST = "vault-waiting.json"
    }
}
