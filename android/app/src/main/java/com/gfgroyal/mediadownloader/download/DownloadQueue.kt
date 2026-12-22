package com.gfgroyal.mediadownloader.download

import android.content.Context
import android.content.Intent
import androidx.core.content.ContextCompat
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.Snapshot
import com.gfgroyal.mediadownloader.core.sourceFromUrl
import com.gfgroyal.mediadownloader.data.AppDatabase
import com.gfgroyal.mediadownloader.data.Job
import com.gfgroyal.mediadownloader.data.JobState
import com.gfgroyal.mediadownloader.data.LibraryItem
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

/**
 * The download queue: links wait here (in the database, so they survive the app and the phone being
 * restarted) and DownloadService runs them one at a time. The running download's progress is kept in
 * memory ([live]) for the screens and the notification; the database gets it every few seconds.
 */
class DownloadQueue(private val context: Context, db: AppDatabase) {
    private val jobs = db.jobs()
    private val running = MutableStateFlow<Map<Long, Snapshot>>(emptyMap())
    val live: StateFlow<Map<Long, Snapshot>> = running.asStateFlow()

    /** The download running now, which pause and cancel reach. */
    @Volatile var current: RunControl? = null

    /** Called by the runner: a download's latest snapshot, or null once it stops. */
    fun publish(id: Long, snapshot: Snapshot?) {
        running.update { if (snapshot == null) it - id else it + (id to snapshot) }
    }

    /**
     * Add a link with these options and start the service; throws IllegalArgumentException with what to
     * do when the link can't be downloaded. Returns the new download's ID.
     */
    suspend fun enqueue(url: String, options: DownloadOptions, title: String = "", thumbnail: String = ""): Long {
        val source = sourceFromUrl(url)
        require(source.site != "spotify") {
            "Spotify isn't supported yet"
        }
        val id = jobs.insert(Job(url = url.trim(), title = title, thumbnail = thumbnail, kind = options.kind,
            optionsJson = options.validate().toJson(), sourceKind = source.kind))
        startService()
        return id
    }

    /** Save the sound of a video in the Library as a song, with the audio choices in [options]. */
    suspend fun extractAudio(video: LibraryItem, options: DownloadOptions): Long {
        val id = jobs.insert(Job(url = video.uri, title = video.title, thumbnail = video.thumbnail, kind = "audio",
            optionsJson = options.validate().toJson(), sourceKind = JobRunner.EXTRACT))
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
        jobs.update(job.copy(state = JobState.QUEUED, stage = "Waiting", message = "", action = "", attempts = 0))
        startService()
    }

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
            jobs.update(job.copy(state = JobState.CANCELLED, stage = "Cancelled", finishedAt = System.currentTimeMillis()))
        }
    }

    /** Take a finished, failed, or cancelled download off the list (its saved files stay). */
    suspend fun remove(id: Long) {
        if (current?.jobId == id) return
        JobDirs(context, id).delete()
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

    /** Downloads left running when the app was stopped go back to the queue; the service resumes them. */
    suspend fun recover() {
        if (current == null) jobs.requeueInterrupted()
        if (jobs.activeCount() > 0) startService()
    }

    fun startService() {
        ContextCompat.startForegroundService(context, Intent(context, DownloadService::class.java))
    }
}
