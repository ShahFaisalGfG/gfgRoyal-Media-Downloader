package com.gfgroyal.mediadownloader.download

import android.content.Context
import android.content.Intent
import androidx.core.content.ContextCompat
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.Snapshot
import com.gfgroyal.mediadownloader.core.Source
import com.gfgroyal.mediadownloader.core.canonicalUrl
import com.gfgroyal.mediadownloader.core.pageSource
import com.gfgroyal.mediadownloader.core.resolveSite
import com.gfgroyal.mediadownloader.core.sameFile
import com.gfgroyal.mediadownloader.core.savedAs
import com.gfgroyal.mediadownloader.core.sourceFromUrl
import com.gfgroyal.mediadownloader.core.text
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.data.AppDatabase
import com.gfgroyal.mediadownloader.data.Job
import com.gfgroyal.mediadownloader.data.JobOrigin
import com.gfgroyal.mediadownloader.data.JobState
import com.gfgroyal.mediadownloader.data.KeptCovers
import com.gfgroyal.mediadownloader.data.LibraryItem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonObject
import java.io.File

/**
 * The download queue: links wait here (in the database, so they survive the app and the phone being
 * restarted) and DownloadService runs them one at a time. The running download's progress is kept in
 * memory ([live]) for the screens and the notification; the database gets it every few seconds.
 */
class DownloadQueue(private val context: Context, db: AppDatabase, private val kept: PageVideos) {
    private val jobs = db.jobs()
    private val library = db.library()
    private val running = MutableStateFlow<Map<Long, Snapshot>>(emptyMap())
    val live: StateFlow<Map<Long, Snapshot>> = running.asStateFlow()

    /**
     * The details of the videos found in the Browser that aren't downloaded yet; [kept] has them for the next start.
     * Their addresses run out after a while, and then such a download asks for its page again. A download for a vault
     * that came from a link has its name here ([JobName]).
     */
    private val pageVideos = MutableStateFlow<Map<Long, JsonObject>>(emptyMap())
    /** The names of the private downloads and of those for a vault, for the app's own screens: their rows in the database have none. */
    val hiddenNames: Flow<Map<Long, JobName>> = pageVideos.map { videos -> videos.mapValues { JobName.of(it.value) } }
    private val intoVaults = MutableStateFlow<Map<String, Set<Long>>>(emptyMap())
    /** The downloads each vault has taken while others for it are still listed. */
    val savedToVaults: StateFlow<Map<String, Set<Long>>> = intoVaults.asStateFlow()
    private val adding = Mutex()
    private var recovered = false

    /** The download running now, which pause and cancel reach. */
    @Volatile var current: RunControl? = null

    /** Called by the runner: a download's latest snapshot, or null once it stops. */
    fun publish(id: Long, snapshot: Snapshot?) {
        running.update { if (snapshot == null) it - id else it + (id to snapshot) }
    }

    /**
     * Add a link with these options and start the service; throws IllegalArgumentException with what to
     * do when the link can't be downloaded. Returns the new download's ID. One for a gfgLock vault isn't named.
     */
    suspend fun enqueue(url: String, options: DownloadOptions, title: String = "", thumbnail: String = ""): Long {
        val source = sourceFromUrl(url)
        require(source.site != "spotify") {
            "Spotify isn't supported yet"
        }
        val vault = options.vault.isNotEmpty()
        val id = jobs.insert(Job(url = url.trim(), title = if (vault) VAULT_TITLE else title, thumbnail = if (vault) "" else thumbnail, kind = options.kind,
            optionsJson = options.validate().toJson(), sourceKind = source.kind))
        if (vault) keepDetails(id, JobName(title, thumbnail).toDetails())
        startService()
        return id
    }

    /** Called by the runner: the site named a download for a vault, whose row doesn't. */
    suspend fun learnName(id: Long, snap: Snapshot) {
        val known = pageVideos.value[id]?.let(JobName::of) ?: JobName()
        val name = known.with(snap)
        if (name != known) keepDetails(id, name.toDetails())
    }

    private suspend fun keepDetails(id: Long, details: JsonObject) {
        pageVideos.update { it + (id to details) }
        withContext(Dispatchers.IO) { kept.keep(id, details) }
    }

    /**
     * Add a video found in the Browser, to download from its details ([info]) there; [page] is the page's
     * link. An earlier download of it that needs the page again goes on instead. False when it is already in
     * the list with the same choices; throws IllegalArgumentException as [enqueue] does.
     */
    suspend fun addPageVideo(info: JsonObject, page: String, options: DownloadOptions, private: Boolean): Boolean {
        // A private song's title isn't sent anywhere to look for its lyrics.
        val chosen = options.validate().let { if (private) it.copy(lyricsOnline = false) else it }
        val source = pageSource(info["id"].text(), page, private)
        val unnamed = private || chosen.vault.isNotEmpty()
        adding.withLock {
            val known = if (private) null else jobs.ofPageVideo(source.sourceId).firstOrNull { chosen.sameChoices(DownloadOptions.fromJson(it.optionsJson)) }
            if (known != null && known.state != JobState.FAILED && (known.state == JobState.RUNNING || known.id in pageVideos.value)) return false
            val id = known?.id ?: jobs.insert(Job(
                url = if (private) "" else page, title = if (private) PRIVATE_TITLE else if (unnamed) VAULT_TITLE else info["title"].text(),
                thumbnail = if (unnamed) "" else info["thumbnail"].text(), kind = chosen.kind, optionsJson = chosen.toJson(),
                sourceKind = source.kind, origin = if (private) JobOrigin.PRIVATE else JobOrigin.PAGE,
                sourceId = if (private) "" else source.sourceId))
            keepDetails(id, info)
            if (known != null) queueAgain(known)
        }
        startService()
        return true
    }

    /** Called by the runner: the details a video found in the Browser downloads from; null once they are gone. */
    suspend fun pageVideo(id: Long): JsonObject? = adding.withLock {
        pageVideos.value[id] ?: withContext(Dispatchers.IO) { kept.read(id) }?.also { info -> pageVideos.update { it + (id to info) } }
    }

    /** Forget a page video's details, or a vault download's name: it is saved, or taken off the list. */
    fun forgetDetails(id: Long) {
        pageVideos.update { it - id }
        kept.forget(id)
    }

    /** The pictures of saved files, for the Trash. */
    val covers = KeptCovers(File(context.cacheDir, "covers"))

    /** Save the sound of a video in the Library as a song beside the others, with the audio choices in [options]. */
    suspend fun extractAudio(video: LibraryItem, options: DownloadOptions): Long {
        val id = jobs.insert(Job(url = video.uri, title = video.title, thumbnail = video.thumbnail, kind = "audio",
            optionsJson = options.validate().copy(vault = "", vaultPin = "").toJson(), sourceKind = JobRunner.EXTRACT))
        startService()
        return id
    }

    suspend fun pause(id: Long) {
        val control = current
        if (control != null && control.jobId == id) control.stop(StopReason.PAUSE)
        else jobs.get(id)?.takeIf { it.state == JobState.QUEUED }?.let { jobs.setState(id, JobState.PAUSED, "Paused") }
    }

    /** Queue a paused or failed download again; it picks up where it stopped. */
    suspend fun resume(id: Long) {
        val job = jobs.get(id) ?: return
        if (job.state !in listOf(JobState.PAUSED, JobState.FAILED)) return
        queueAgain(job)
        startService()
    }

    private suspend fun queueAgain(job: Job) =
        jobs.update(job.copy(state = JobState.QUEUED, stage = "Waiting", message = "", action = "", attempts = 0))

    suspend fun cancel(id: Long) {
        val control = current
        if (control != null && control.jobId == id) {
            control.stop(StopReason.CANCEL)
            return
        }
        val job = jobs.get(id) ?: return
        if (job.state in listOf(JobState.QUEUED, JobState.PAUSED, JobState.FAILED)) {
            JobDirs(context, id).delete()
            val cancelled = job.copy(state = JobState.CANCELLED, stage = "Cancelled", finishedAt = System.currentTimeMillis())
            if (!cancelled.keepsDetails) forgetDetails(id)
            jobs.update(cancelled)
        }
    }

    /** Take a finished, failed, or cancelled download off the list (its saved files stay). */
    suspend fun remove(id: Long) {
        if (current?.jobId == id) return
        JobDirs(context, id).delete()
        forgetDetails(id)
        jobs.delete(id)
        settleVaults()
    }

    /** Called by the service: all of [job] is in its vault, so it leaves the list and is only counted. */
    suspend fun sealed(job: Job) {
        intoVaults.update { it + (job.vault to it[job.vault].orEmpty() + job.id) }
        remove(job.id)
    }

    /** A vault with nothing more on the way counts anew the next time. */
    private suspend fun settleVaults() {
        if (intoVaults.value.isEmpty()) return
        val left = jobs.everything().filterNot { it.sealed }.map { it.vault }.toSet()
        intoVaults.update { counts -> counts.filterKeys { it in left } }
    }

    private suspend fun forVault(vault: String): List<Job> = jobs.everything().filter { it.vault == vault }

    /** Pause everything on its way into [vault]. */
    suspend fun pauseVault(vault: String) {
        val those = forVault(vault)
        // The waiting ones first, or the next of them would start in the running one's place.
        those.filter { it.state == JobState.QUEUED }.forEach { jobs.setState(it.id, JobState.PAUSED, "Paused") }
        current?.takeIf { running -> those.any { it.id == running.jobId } }?.stop(StopReason.PAUSE)
    }

    /** Go on with what is paused or failed for [vault], but for a video only its page can bring back. */
    suspend fun resumeVault(vault: String) =
        forVault(vault).filterNot { it.fromPage && it.action == NEEDS_PAGE }.forEach { resume(it.id) }

    /** Take everything for [vault] off the list, whatever it is doing. What the vault has stays in it. */
    suspend fun removeVault(vault: String) {
        for (id in forVault(vault).map { it.id }.sortedBy { it == current?.jobId }) {
            current?.takeIf { it.jobId == id }?.stop(StopReason.CANCEL)
            withTimeoutOrNull(STOP_MILLIS) { while (current?.jobId == id) delay(STOP_LOOK_MILLIS) }
            remove(id)
        }
    }

    /** List a file just saved. What it replaces goes: a file from before at the same place, and its deleted ones in the Trash. */
    suspend fun listFile(item: LibraryItem) {
        val replaced = library.known().filter {
            item.path.isNotEmpty() && it.path == item.path || it.missing && it.sourceUrl.isNotEmpty() && it.sourceUrl == item.sourceUrl && it.kind == item.kind
        }
        library.insert(item)
        forgetFiles(replaced)
    }

    /** Take [items] off the Library, or out of its Trash; the files themselves stay as they are. */
    suspend fun unlist(items: List<LibraryItem>) = items.forEach {
        library.delete(it.id)
        withContext(Dispatchers.IO) { covers.forget(it.id) }
    }

    /** Forget saved files, and each finished download that has no other. */
    suspend fun forgetFiles(items: List<LibraryItem>) {
        unlist(items)
        val left = library.known().map { it.jobId }.toSet()
        items.map { it.jobId }.distinct().filter { it !in left && jobs.get(it)?.state == JobState.DONE }.forEach { remove(it) }
    }

    /** A file saved before; [same] when the choices asked about would give it again, and otherwise [text] says what it is. */
    data class SavedCopy(val file: LibraryItem, val same: Boolean) {
        val text: String get() = if (same) "Already downloaded" else "Already downloaded ${savedAs(file.kind, file.displayName)}"
    }

    /**
     * The file that the one video or song at [url] was saved as before and that is still there, null for none. A video
     * [fromPage] of the Browser is known by its ID only, as its page may hold others. [offered] are the link's qualities.
     */
    suspend fun savedCopy(url: String, source: Source, options: DownloadOptions, offered: List<Int> = emptyList(), fromPage: Boolean = false): SavedCopy? {
        if (source.isCollection && source.kind != "generic") return null
        val made = jobs.everything().associateBy { it.id }
        val links = if (fromPage) emptySet() else setOf(url, canonicalUrl(source, url))
        val found = library.everything().filter { file ->
            file.kind != "image" && (file.sourceUrl in links || made[file.jobId]?.let { !it.fromPage && it.itemCount <= 1 && it.url in links } == true ||
                file.mediaId.isNotEmpty() && file.mediaId == source.sourceId && resolveSite(urlSplit(file.sourceUrl).hostname).key == source.site)
        }
        // A page with several videos isn't one of them.
        if (source.isCollection && found.map { it.mediaId }.distinct().size > 1) return null
        return found.map { file ->
            val madeWith = made[file.jobId]?.let { runCatching { DownloadOptions.fromJson(it.optionsJson) }.getOrNull() }
            SavedCopy(file, sameFile(file.kind, file.displayName, options, madeWith, offered))
        }.let { copies -> copies.firstOrNull { it.same } ?: copies.firstOrNull() }
    }

    suspend fun clearFinished() {
        val over = jobs.everything().filter { it.state == JobState.DONE || it.state == JobState.CANCELLED }
        jobs.clearFinished()
        over.forEach { forgetDetails(it.id) }
        settleVaults()
    }

    suspend fun pauseAll() {
        jobs.pauseQueued()
        current?.stop(StopReason.PAUSE)
    }

    suspend fun resumeAll() {
        jobs.resumePaused()
        startService()
    }

    /**
     * Downloads left running when the app was stopped, by a crash or otherwise, go back to the queue; the service
     * resumes them. A private one goes only when nothing is left that it could go on from.
     */
    suspend fun recover() = withContext(Dispatchers.IO) {
        if (!recovered) {
            recovered = true
            // Under the lock, a video that is just being added isn't taken for one left over.
            val left = adding.withLock { jobs.everything().filter { it.keepsDetails }.map { it.id }.toSet().also { left -> kept.all().filter { it !in left }.forEach(::forgetDetails) } }
            left.forEach { pageVideo(it) }
            adding.withLock {
                jobs.privateLeft().filter { it !in pageVideos.value && VaultWaiting(JobDirs(context, it).work).isEmpty }.forEach { remove(it) }
            }
            forgetVaultNames()
        }
        if (current == null) jobs.requeueInterrupted()
        if (jobs.activeCount() > 0) startService()
    }

    /**
     * Versions up to 1.0.0 listed what went into a gfgLock vault by name and picture: take that off the
     * Library and the list, and the names off the downloads that aren't in it yet.
     */
    private suspend fun forgetVaultNames() {
        library.forgetSealed()
        for (job in jobs.everything()) when {
            job.sealed -> remove(job.id)
            job.intoVault && !job.isPrivate && job.title != VAULT_TITLE -> {
                if (!job.fromPage) keepDetails(job.id, JobName(job.title, job.thumbnail).toDetails())
                jobs.update(job.copy(title = VAULT_TITLE, thumbnail = ""))
            }
        }
    }

    fun startService() {
        ContextCompat.startForegroundService(context, Intent(context, DownloadService::class.java))
    }

    companion object {
        /** What a download from Incognito is called wherever its name would be kept. */
        const val PRIVATE_TITLE = "Private download"

        /** What a download for a gfgLock vault is called, but for the vault's own card in Downloads once it is opened. */
        const val VAULT_TITLE = "Vault download"

        /** The action of a failed page video that only its page can bring back. */
        const val NEEDS_PAGE = "open_browser"
        private const val STOP_MILLIS = 15_000L
        private const val STOP_LOOK_MILLIS = 100L
    }
}
