package com.gfgroyal.mediadownloader.engine

import com.gfgroyal.mediadownloader.core.FILTER_LISTS
import com.gfgroyal.mediadownloader.core.NEWEST_LISTS
import com.gfgroyal.mediadownloader.core.ReleaseFile
import com.gfgroyal.mediadownloader.core.ReleaseSource
import com.gfgroyal.mediadownloader.core.TRACKERS
import com.gfgroyal.mediadownloader.core.TRACKER_LIST
import com.gfgroyal.mediadownloader.core.UBLOCK
import com.gfgroyal.mediadownloader.core.allowedListUrl
import com.gfgroyal.mediadownloader.core.gitChecksum
import com.gfgroyal.mediadownloader.core.listAddress
import com.gfgroyal.mediadownloader.core.listChecksums
import com.gfgroyal.mediadownloader.core.listsAt
import com.gfgroyal.mediadownloader.core.newestCommit
import com.gfgroyal.mediadownloader.core.trackerRules
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import java.io.File
import java.io.IOException
import java.util.zip.ZipInputStream

/** Which lists and scripts are on the phone, with the checksums that tell whether there are newer ones. */
@Serializable
data class BlockerRecord(
    val ublock: String = "", val ublockSum: String = "", val lists: Map<String, String> = emptyMap(),
    val trackers: String = "", val trackersSum: String = "", /** When something last changed. */ val updated: Long = 0,
)

/** What an update did, and what went wrong with parts of it. */
class BlockerUpdate(val changed: Boolean, val failures: List<String>)

/**
 * The blocking's lists and scripts on the phone: the ones in use, and the ones before them, which take over when
 * the newer don't work. Each file comes from its makers' project on GitHub and has to have the checksum GitHub
 * gives for it. [convert] turns uBlock Origin's unpacked scripts into what the engine reads.
 */
class BlockerFiles(private val root: File, private val work: File, private val userAgent: String, private val convert: suspend (File) -> String,
                   private val fetch: (String) -> Http.Response = { Http.get(it, userAgent, ::allowedListUrl) }) {
    private val current = File(root, "current")
    private val previous = File(root, "previous")
    private val next = File(root, "next")

    val present: Boolean get() = File(current, RECORD).isFile
    val record: BlockerRecord get() = readRecord(current)
    val size: Long get() = root.walk().filter { it.isFile }.sumOf { it.length() }

    /** The engine with the lists in use, or with the ones before when those don't work; null without any. */
    fun open(): BlockEngine? = openIn(current) ?: previous.takeIf { it.isDirectory }?.let { before ->
        current.deleteRecursively()
        before.renameTo(current)
        openIn(current)
    }

    fun remove() {
        listOf(root, work).forEach { it.deleteRecursively() }
    }

    /** Fetch what is new. With nothing on the phone yet, it does without the parts that can't be fetched, but for uBlock's. */
    suspend fun update(): BlockerUpdate {
        val old = if (present) record else BlockerRecord()
        val failures = mutableListOf<String>()
        next.deleteRecursively()
        work.deleteRecursively()
        val lists = File(next, LISTS).apply { mkdirs() }
        if (present) {
            File(current, LISTS).copyRecursively(lists, overwrite = true)
            File(current, SCRIPTS).copyTo(File(next, SCRIPTS), overwrite = true)
        }
        var now = old
        try {
            part("uBlock Origin", failures, needed = !present) {
                val release = newest(UBLOCK)
                if (release.sha256 != old.ublockSum) {
                    val unpacked = File(work, "ubo")
                    unpack(download(release), unpacked)
                    File(next, SCRIPTS).writeText(convert(unpacked))
                    // Until the newest lists are here, the release's own will do.
                    FILTER_LISTS.filter { it.name !in old.lists }.forEach { File(unpacked, it.released).copyTo(File(lists, it.name), overwrite = true) }
                    now = now.copy(ublock = release.tag, ublockSum = release.sha256)
                }
            }
            part("the newest filter lists", failures) {
                val commit = newestCommit(json(NEWEST_LISTS)).ifEmpty { throw IOException("GitHub didn't name them") }
                val sums = listChecksums(json(listsAt(commit)))
                FILTER_LISTS.filter { old.lists[it.name] != sums[it.name] }.forEach { list ->
                    val content = fetch(listAddress(commit, list.path)).use { it.whole(MAX_LIST_BYTES) }
                    if (gitChecksum(content) != sums[list.name]) throw IOException("${list.name} doesn't match its checksum")
                    File(lists, list.name).writeBytes(content)
                    now = now.copy(lists = now.lists + (list.name to sums.getValue(list.name)))
                }
            }
            part("Ghostery's list of trackers", failures) {
                val release = newest(TRACKERS)
                if (release.sha256 != old.trackersSum) {
                    val rules = trackerRules(download(release).readText())
                    if (rules.isEmpty()) throw IOException("it has no rules")
                    File(lists, TRACKER_LIST).writeText(rules)
                    now = now.copy(trackers = release.tag, trackersSum = release.sha256)
                }
            }
            if (now == old) return BlockerUpdate(false, failures)
            BlockEngine.build(lists, File(next, RULES))
            openIn(next)?.close() ?: throw IOException("the new filter lists don't work")
            File(next, RECORD).writeText(Json.encodeToString(BlockerRecord.serializer(), now.copy(updated = System.currentTimeMillis())))
            previous.deleteRecursively()
            if (current.isDirectory && !current.renameTo(previous)) throw IOException("the filter lists in use couldn't be put aside")
            if (!next.renameTo(current)) throw IOException("the new filter lists couldn't be put in place")
            return BlockerUpdate(true, failures)
        } finally {
            work.deleteRecursively()
            next.deleteRecursively()
        }
    }

    /** Do one part of an update; when it fails, the others go on, unless nothing works without it. */
    private inline fun part(name: String, failures: MutableList<String>, needed: Boolean = false, work: () -> Unit) {
        try {
            work()
        } catch (error: IOException) {
            if (needed) throw error
            failures += "$name: ${error.message}"
        } catch (error: IllegalArgumentException) { // SerializationException too
            if (needed) throw IOException(error.message, error)
            failures += "$name: ${error.message}"
        }
    }

    private fun openIn(folder: File): BlockEngine? {
        val rules = File(folder, RULES)
        val scripts = File(folder, SCRIPTS)
        if (!scripts.isFile) return null
        // An app update can bring an engine that reads the lists into another form.
        return BlockEngine.open(rules, scripts) ?: runCatching { BlockEngine.build(File(folder, LISTS), rules) }.getOrNull()?.let { BlockEngine.open(rules, scripts) }
    }

    private fun readRecord(folder: File): BlockerRecord = try {
        Json { ignoreUnknownKeys = true }.decodeFromString(BlockerRecord.serializer(), File(folder, RECORD).readText())
    } catch (error: IOException) {
        BlockerRecord()
    } catch (error: SerializationException) {
        BlockerRecord()
    }

    // ── From GitHub ──────────────────────────────────────────────────────────

    /** The newest release: from GitHub's API or, when that refuses, as it often does to the shared addresses of phones, its page. */
    private fun newest(source: ReleaseSource): ReleaseFile = try {
        source.fromApi(json(source.api))
    } catch (error: HttpRefused) {
        val tag = fetch(source.page).use { it.finalUrl.substringAfterLast("/tag/", "") }
        source.fromPage(tag, fetch(source.files(tag)).use { it.whole(MAX_PAGE_BYTES).decodeToString() })
    }

    private fun json(address: String): JsonElement = Json.parseToJsonElement(fetch(address).use { it.whole(MAX_PAGE_BYTES).decodeToString() })

    private fun download(release: ReleaseFile): File {
        val target = File(work.apply { mkdirs() }, release.address.substringAfterLast('/'))
        fetch(release.address).use { it.save(target, MAX_LIST_BYTES.toLong(), release.sha256) }
        return target
    }

    private fun Http.Response.whole(limit: Int): ByteArray {
        if (code != 200) throw IOException("$finalUrl answered HTTP $code")
        return readLimited(limit).also { if (it.size > limit) throw IOException("$finalUrl is unexpectedly large") }
    }

    /** Take what is used out of uBlock Origin's package: its scripts, their stand-ins for blocked files, and its lists. */
    private fun unpack(archive: File, into: File) {
        var room = MAX_UNPACKED_BYTES
        ZipInputStream(archive.inputStream().buffered()).use { zip ->
            generateSequence { zip.nextEntry }.filterNot { it.isDirectory }.forEach { entry ->
                val name = entry.name.substringAfter('/') // the package is one folder
                if (!WANTED.matches(name) || ".." in name) return@forEach
                val target = File(into, name).apply { parentFile?.mkdirs() }
                target.outputStream().use { out ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val read = zip.read(buffer)
                        if (read < 0) break
                        room -= read
                        if (room < 0) throw IOException("uBlock Origin's package is unexpectedly large")
                        out.write(buffer, 0, read)
                    }
                }
            }
        }
        if (FILTER_LISTS.any { !File(into, it.released).isFile }) throw IOException("uBlock Origin's package lacks its lists")
    }

    private companion object {
        const val RECORD = "record.json"
        const val LISTS = "lists"
        const val RULES = "rules.dat"
        const val SCRIPTS = "scripts.json"
        const val MAX_LIST_BYTES = 24 * 1024 * 1024
        const val MAX_PAGE_BYTES = 2 * 1024 * 1024
        const val MAX_UNPACKED_BYTES = 64L * 1024 * 1024
        val WANTED = Regex("(js|web_accessible_resources|assets/ublock|assets/thirdparties/easylist)/[A-Za-z0-9_./-]+")
    }
}
