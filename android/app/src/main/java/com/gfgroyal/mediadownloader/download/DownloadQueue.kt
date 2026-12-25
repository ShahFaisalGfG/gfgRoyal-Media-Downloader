package com.gfgroyal.mediadownloader.download

import android.content.Context
import android.content.Intent
import androidx.core.content.ContextCompat
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.Snapshot
import com.gfgroyal.mediadownloader.core.pageSource
import com.gfgroyal.mediadownloader.core.sourceFromUrl
import com.gfgroyal.mediadownloader.core.text
import com.gfgroyal.mediadownloader.data.AppDatabase
import com.gfgroyal.mediadownloader.data.Job
import com.gfgroyal.mediadownloader.data.JobOrigin
import com.gfgroyal.mediadownloader.data.JobState
import com.gfgroyal.mediadownloader.data.LibraryItem
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.JsonObject

/**
 * The download queue: links wait here (in the database, so they survive the app and the phone being
 * restarted) and DownloadService runs them one at a time. The running download's progress is kept in
 * memory ([live]) for the screens and the notification; the database gets it every few seconds.
 */
class DownloadQueue(private val context: Context, db: AppDatabase) {
    private val jobs = db.jobs()
    private val library = db.library()
    private val running = MutableStateFlow<Map<Long, Snapshot>>(emptyMap())
    val live: StateFlow<Map<Long, Snapshot>> = running.asStateFlow()

    /**
     * The details of the videos found in the Browser that aren't downloaded yet. They hold the page's cookies
     * and addresses that run out, so they are kept in memory only: after a restart such a download asks for
     * its page again, and a private one is gone.
     */
    private val pageVideos = MutableStateFlow<Map<Long, JsonObject>>(emptyMap())
    /** The titles of the private downloads, for the app's own screens: their rows in the database have none. */
    val privateTitles: Flow<Map<Long, String>> = pageVideos.map { videos -> videos.mapValues { it.value["title"].text() } }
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
        startService()
        return id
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
            val known = if (private) null else jobs.ofPageVideo(source.sourceId).firstOrNull { sameChoices(it, chosen) }
            if (known != null && known.state != JobState.FAILED && (known.state == JobState.RUNNING || known.id in pageVideos.value)) return false
            val id = known?.id ?: jobs.insert(Job(
                url = if (private) "" else page, title = if (private) PRIVATE_TITLE else if (unnamed) VAULT_TITLE else info["title"].text(),
                thumbnail = if (unnamed) "" else info["thumbnail"].text(), kind = chosen.kind, optionsJson = chosen.toJson(),
                sourceKind = source.kind, origin = if (private) JobOrigin.PRIVATE else JobOrigin.PAGE,
                sourceId = if (private) "" else source.sourceId))
            pageVideos.update { it + (id to info) }
            if (known != null) queueAgain(known)
        }
        startService()
        return true
    }

    private fun sameChoices(job: Job, options: DownloadOptions): Boolean {
        val listed = DownloadOptions.fromJson(job.optionsJson)
        return listed.kind == options.kind && listed.profile == options.profile &&
            listed.sectionStart == options.sectionStart && listed.sectionEnd == options.sectionEnd
    }

    /** Called by the runner: the details a video found in the Browser downloads from; null once they are gone. */
    suspend fun pageVideo(id: Long): JsonObject? = adding.withLock { pageVideos.value[id] }

    /** Forget a page's video: it is saved, or taken off the list. */
    fun forgetPageVideo(id: Long) {
        pageVideos.update { it - id }
    }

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

    /** Download a link again past its archive ("Download again"): the same options, recording this run only. */
    suspend fun again(id: Long) {
        val job = jobs.get(id)?.takeIf { it.sourceKind != JobRunner.EXTRACT } ?: return
        val options = DownloadOptions.fromJson(job.optionsJson).copy(ignoreArchive = true)
        jobs.update(job.copy(optionsJson = options.toJson(), state = JobState.QUEUED, stage = "Waiting", message = "",
            action = "", attempts = 0, saved = 0, archived = 0, progress = 0.0))
        startService()
    }

    suspend fun cancel(id: Long) {
        val control = current
        if (control != null && control.jobId == id) {
            control.stop(StopReason.CANCEL)
            return
        }
        val job = jobs.get(id) ?: return
        if (job.state in listOf(JobState.QUEUED, JobState.PAUSED, JobState.FAILED)) {
            JobDirs(context, id).delete()
            forgetPageVideo(id)
            jobs.update(job.copy(state = JobState.CANCELLED, stage = "Cancelled", finishedAt = System.currentTimeMillis()))
        }
    }

    /** Take a finished, failed, or cancelled download off the list (its saved files stay). */
    suspend fun remove(id: Long) {
        if (current?.jobId == id) return
        JobDirs(context, id).delete()
        forgetPageVideo(id)
        jobs.delete(id)
    }

    suspend fun clearFinished() = jobs.clearFinished()

    suspend fun pauseAll() {
        jobs.pauseQueued()
        current?.stop(StopReason.PAUSE)
    }

    suspend fun resumeAll() {
        jobs.resumePaused()
        startService()
    }

    /**
     * Downloads left running when the app was stopped go back to the queue; the service resumes them. Private
     * ones don't outlive the app: one it was still working on when it stopped goes with its unfinished files.
     */
    suspend fun recover() {
        if (!recovered) {
            recovered = true
            jobs.privateLeft().filter { it !in pageVideos.value }.forEach { remove(it) }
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
            job.intoVault && !job.isPrivate && job.title != VAULT_TITLE -> jobs.update(job.copy(title = VAULT_TITLE, thumbnail = ""))
        }
    }

    fun startService() {
        ContextCompat.startForegroundService(context, Intent(context, DownloadService::class.java))
    }

    companion object {
        /** What a download from Incognito is called wherever its name would be kept. */
        const val PRIVATE_TITLE = "Private download"

        /** What a download for a gfgLock vault is called everywhere: its name and picture are only in the vault. */
        const val VAULT_TITLE = "Vault download"
    }
}
