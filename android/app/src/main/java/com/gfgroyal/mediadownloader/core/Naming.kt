package com.gfgroyal.mediadownloader.core

import java.io.File

/*
 * Clean file names (`gfgmd/core/naming.py`): yt-dlp's staged "Title [id] (requested-1080p).mp4" becomes
 * "Title (1080p).mp4" without overwriting anything. On the phone the clean name is the one the file
 * gets in the save folder; the quality comes from the saved file, not the request.
 */

val MEDIA_EXTENSIONS = setOf("mp4", "mkv", "webm", "m4a", "mp3", "opus", "ogg", "flac", "wav", "mov", "aac")
val AUDIO_EXTENSIONS = setOf("m4a", "mp3", "opus", "ogg", "flac", "wav", "aac")
val IMAGE_EXTENSIONS = setOf("jpg", "jpeg", "png", "webp", "gif", "avif", "heic", "bmp", "tif", "tiff")
private val AUDIO_FORMAT_EXTENSIONS = mapOf("mp3" to "mp3", "m4a" to "m4a", "opus" to "opus", "vorbis" to "ogg", "flac" to "flac", "wav" to "wav")
// The marker this version's templates put after the title: " [<id>] (requested-<profile>)".
private val STAGED_TAIL = Regex("^(?<stem>.+) \\[(?<id>[^\\[\\]]{1,64})](?: \\(requested-[a-z0-9-]{1,24}\\))?$")
private val PARTIAL_STEM = Regex("^(?<stem>.+ \\[[^\\[\\]]{1,64}](?: \\(requested-[a-z0-9-]{1,24}\\))?)")

/** The file type the lists show on a thumbnail ("MP3", "MP4"): the file's own, else the one asked for. */
fun formatLabel(path: String = "", options: DownloadOptions? = null): String {
    var extension = if (path.isNotEmpty()) File(path).extension else ""
    if (extension.isEmpty() && options != null && options.kind != "photo") {
        extension = if (options.kind == "audio") AUDIO_FORMAT_EXTENSIONS[options.audioFormat].orEmpty() else options.container
    }
    return extension.uppercase()
}

/** The staged stem without its " [id] (requested-...)" marker; unchanged when it has none. */
fun cleanStem(stagedStem: String): String = STAGED_TAIL.matchEntire(stagedStem)?.groups?.get("stem")?.value ?: stagedStem

/**
 * The first free "stem[ (n)][ label].ext" among [occupied] (lower-cased names already in the folder):
 * "Talk (720p).mp4", then "Talk (2) (720p).mp4".
 */
fun uniqueName(stem: String, label: String, extension: String, occupied: Set<String>): String {
    val suffix = if (label.isNotEmpty()) " $label" else ""
    var name = "$stem$suffix.$extension"
    var number = 2
    while (name.lowercase() in occupied) {
        name = "$stem ($number)$suffix.$extension"
        number++
    }
    return name
}

/**
 * The clean name for a finished file: [shorterSide] is the saved video's shorter dimension (0 when
 * unknown or for audio), which labels it "(720p)" when the quality goes in the name.
 */
fun finalName(stagedName: String, shorterSide: Int, labelQuality: Boolean, occupied: Set<String>): String {
    val extension = stagedName.substringAfterLast('.', "")
    val stem = cleanStem(stagedName.substringBeforeLast('.'))
    val label = if (labelQuality && extension.lowercase() !in AUDIO_EXTENSIONS && shorterSide > 0) "(${shorterSide}p)" else ""
    return uniqueName(stem, label, extension, occupied)
}

/** True when [path] lies inside [root] once "..", "." and links are resolved, so nothing leaves the folder. */
fun insideRoot(path: File, root: File): Boolean {
    fun under(child: String, base: String) = child.startsWith(base.trimEnd('/', '\\') + File.separator)
    if (!under(path.absoluteFile.normalize().path, root.absoluteFile.normalize().path)) return false
    return try {
        under(path.canonicalPath, root.canonicalPath)
    } catch (error: java.io.IOException) {
        false
    }
}

/** The files beside a staged file that share its stem: subtitles ".en.srt", lyrics ".lrc", a cover ".jpg". */
fun sidecarsOf(staged: File): List<File> {
    val stem = staged.name.substringBeforeLast('.')
    return staged.parentFile?.listFiles().orEmpty()
        .filter { it != staged && it.isFile && it.name.startsWith("$stem.") }
}

/**
 * Delete a cancelled download's unfinished files in [incomplete]; returns how many were removed. Every
 * file there that shares a reported partial's "title [id] (requested-...)" stem belongs to it.
 */
fun removePartials(partials: Set<String>, incomplete: File): Int {
    var removed = 0
    for (partial in partials) {
        val path = File(partial)
        val stem = PARTIAL_STEM.find(path.name)?.groups?.get("stem")?.value ?: continue
        val folder = path.parentFile ?: continue
        if (!folder.isDirectory || !insideRoot(path, incomplete)) continue
        for (candidate in folder.listFiles().orEmpty()) {
            if (candidate.isFile && candidate.name.startsWith(stem) && candidate.delete()) removed++
        }
    }
    return removed
}

/** Remove the folders below [root] left empty, each with the folders above it that it empties. */
fun removeEmptyFolders(folders: Iterable<File>, root: File): Int {
    var removed = 0
    for (start in folders.toSet().sortedByDescending { it.absoluteFile.normalize().path.count { c -> c == File.separatorChar } }) {
        var folder: File? = start
        while (folder != null && insideRoot(folder, root) && folder.isDirectory && folder.list()?.isEmpty() == true && folder.delete()) {
            removed++
            folder = folder.parentFile
        }
    }
    return removed
}
