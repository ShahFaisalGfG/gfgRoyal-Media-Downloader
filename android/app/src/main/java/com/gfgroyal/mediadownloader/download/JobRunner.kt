package com.gfgroyal.mediadownloader.download

import android.content.Context
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.util.Log
import com.gfgroyal.mediadownloader.BuildConfig
import com.gfgroyal.mediadownloader.core.SavePlace
import com.gfgroyal.mediadownloader.core.listFolderOf
import com.gfgroyal.mediadownloader.core.AUDIO_EXTENSIONS
import com.gfgroyal.mediadownloader.core.CATEGORIES
import com.gfgroyal.mediadownloader.core.DownloadDefaults
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.Failure
import com.gfgroyal.mediadownloader.core.PHASE_WAIT
import com.gfgroyal.mediadownloader.core.Policy
import com.gfgroyal.mediadownloader.core.ProgressTracker
import com.gfgroyal.mediadownloader.core.RunPaths
import com.gfgroyal.mediadownloader.core.Snapshot
import com.gfgroyal.mediadownloader.core.Source
import com.gfgroyal.mediadownloader.core.canonicalUrl
import com.gfgroyal.mediadownloader.core.array
import com.gfgroyal.mediadownloader.core.classify
import com.gfgroyal.mediadownloader.core.folderName
import com.gfgroyal.mediadownloader.core.PICTURES
import com.gfgroyal.mediadownloader.core.PLAYER_AGENT
import com.gfgroyal.mediadownloader.core.urlArgs
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.engine.AnalyzeError
import com.gfgroyal.mediadownloader.engine.Analyzer
import com.gfgroyal.mediadownloader.engine.Http
import com.gfgroyal.mediadownloader.core.downloadCommand
import com.gfgroyal.mediadownloader.core.finalName
import com.gfgroyal.mediadownloader.core.forPageVideo
import com.gfgroyal.mediadownloader.core.formatLabel
import com.gfgroyal.mediadownloader.core.harmlessError
import com.gfgroyal.mediadownloader.core.insideRoot
import com.gfgroyal.mediadownloader.core.integer
import com.gfgroyal.mediadownloader.core.judge
import com.gfgroyal.mediadownloader.core.number
import com.gfgroyal.mediadownloader.core.pageSource
import com.gfgroyal.mediadownloader.core.readConvertProgress
import com.gfgroyal.mediadownloader.core.removePartials
import com.gfgroyal.mediadownloader.core.retryDelay
import com.gfgroyal.mediadownloader.core.runMarker
import com.gfgroyal.mediadownloader.core.sidecarsOf
import com.gfgroyal.mediadownloader.core.sourceFromUrl
import com.gfgroyal.mediadownloader.core.text
import com.gfgroyal.mediadownloader.data.Sidecar
import com.gfgroyal.mediadownloader.data.AppDatabase
import com.gfgroyal.mediadownloader.data.Job
import com.gfgroyal.mediadownloader.data.JobState
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.Settings
import com.gfgroyal.mediadownloader.data.SignIns
import com.gfgroyal.mediadownloader.engine.GfgLockInbox
import com.gfgroyal.mediadownloader.engine.LyricsStep
import com.gfgroyal.mediadownloader.engine.PairedVault
import com.gfgroyal.mediadownloader.engine.VaultRefused
import com.gfgroyal.mediadownloader.engine.ToolUpdater
import com.gfgroyal.mediadownloader.engine.ToolsMissing
import com.gfgroyal.mediadownloader.engine.YtDlp
import com.gfgroyal.mediadownloader.engine.YtDlpProcess
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.io.File

/** Why a running download was stopped from outside. */
enum class StopReason { NONE, PAUSE, CANCEL, REQUEUE }

/** The download the runner is on: the queue sets [reason] and stops [process] to pause or cancel it. */
class RunControl(val jobId: Long) {
    @Volatile var reason: StopReason = StopReason.NONE
    @Volatile var process: YtDlpProcess? = null
    /** Stops work that runs as a coroutine rather than one yt-dlp (an audio extraction). */
    @Volatile var cancel: (() -> Unit)? = null

    fun stop(why: StopReason) {
        reason = why
        process?.let { running -> Thread { running.stop() }.start() }
        cancel?.invoke()
    }
}

/**
 * Runs one download to the end (`gfgmd/core/jobs.py`, for one download at a time): attempts with waits
 * between them, a stalled video restarted, yt-dlp updated once when a site changed, and each finished
 * file given its clean name and saved as soon as yt-dlp reports it.
 */
class JobRunner(
    private val context: Context,
    private val db: AppDatabase,
    private val ytdlp: YtDlp,
    private val saver: MediaSaver,
    private val updater: ToolUpdater,
    private val settings: Settings,
    private val signIns: SignIns,
    private val analyzer: Analyzer,
    private val lyrics: LyricsStep,
    private val extractor: AudioExtractor,
    private val inbox: GfgLockInbox,
    private val queue: DownloadQueue,
) {
    private val jobs = db.jobs()

    /** The job as it stands, and the files saved so far, so a retry doesn't save one twice. */
    private class Progress(var job: Job) {
        val savedPaths = mutableSetOf<String>()
        val intoVault = job.intoVault

        /** A private download, or one for a gfgLock vault: its row, the notification, and the log leave out what it is. */
        val unnamed = job.isPrivate || intoVault

        /** The download's own name, "" when its row has none. */
        val title: String get() = if (unnamed) "" else job.title

        /** [job] with the name and picture the site gave it, unless it is [unnamed]. */
        fun named(snap: Snapshot): Job =
            if (unnamed) job else JobName(job.title, job.thumbnail).with(snap).let { job.copy(title = it.title, thumbnail = it.thumbnail) }
    }

    private fun publish(id: Long, snapshot: Snapshot?) = queue.publish(id, snapshot)

    /** Show how far [run] is; one for a vault says nothing of what it is. */
    private fun publish(run: Progress, snapshot: Snapshot) =
        publish(run.job.id, if (run.intoVault) snapshot.copy(title = "", playlistTitle = "", thumbnail = "") else snapshot)

    /** What the log says of yt-dlp's [text]: an unnamed download's leaves out its addresses and names. */
    private fun logged(run: Progress, text: String): String = if (run.unnamed) classify(text).category.key else text

    suspend fun run(start: Job, control: RunControl) {
        if (start.sourceKind == EXTRACT) return extract(start, control)
        val source = if (start.fromPage) pageSource(start.sourceId, start.url, start.isPrivate) else try {
            sourceFromUrl(start.url)
        } catch (error: IllegalArgumentException) {
            return finish(start, JobState.FAILED, error.message.orEmpty())
        }
        val options = DownloadOptions.fromJson(start.optionsJson)
        val dirs = JobDirs(context, start.id)
        val waiting = VaultWaiting(dirs.work)
        // A private download, or one into a gfgLock vault, keeps its archive in its own folder (gone with the
        // job), as on the desktop: no lasting list of such downloads is kept, and none is skipped next time.
        val archive = if (options.vault.isNotEmpty() || start.isPrivate) File(dirs.work, VAULT_ARCHIVE) else archiveFor(source, options)
        val paths = RunPaths(dirs.root.path, archive.path, dirs.work.path, ytdlp.cacheDir.path)
        val run = Progress(start.copy(state = JobState.RUNNING, stage = "Starting", message = "", action = ""))
        jobs.update(run.job)
        var updated = false
        var attempt = run.job.attempts
        // The first try skips YouTube's JavaScript challenge, which takes seconds; if it fails, the usual way follows at once.
        var quick = source.site == "youtube" && !start.fromPage
        // Before that: what the link sheet already read, or what only the app itself can read.
        var fromDetails = options.items.isEmpty() && options.listUrls.isEmpty()
        // Whether the next try prefers streams in pieces to plain files: it changes when a try's server sent nothing at all.
        var pieces = false
        // How often the file couldn't be finished. An MP4 can't hold every video (VP8, say), so a single one is then saved as an MKV, which can.
        var unfinished = 0
        // How one video failed with the site's sign-in, while (and after) it was tried once without.
        var withSignIn: List<Failure> = emptyList()
        var signedOut = false
        try {
            if (!waiting.isEmpty) {
                // Downloaded by an earlier try, which gfgLock refused.
                publish(run, Snapshot(stage = "Saving", overall = 1.0))
                withContext(Dispatchers.IO) { handOver(waiting, run, options) }
                if (!waiting.more) return succeed(run, dirs)
            }
            ytdlp.prepare()
            while (true) {
                attempt++
                run.job = run.job.copy(attempts = attempt)
                val marker = runMarker()
                val tracker = ProgressTracker(expected = options.listUrls.size, convertLabel = if (options.kind == "audio") formatLabel("", options) else "", marker = marker)
                val skipIds = run.job.skipIds.split(',').filter { it.isNotEmpty() }
                dirs.prepare()
                publish(run, tracker.snapshot().copy(title = run.job.title, thumbnail = run.job.thumbnail))
                var refused: Failure? = null
                val details = if (start.fromPage) {
                    queue.pageVideo(start.id).also {
                        // They couldn't be kept over a restart: only the page can say where the video is now.
                        if (it == null) refused = Failure(CATEGORIES.getValue("page_expired"), "no details of the page's video are left")
                    }
                } else if (fromDetails) {
                    try {
                        analyzer.detailsFor(start.url)
                    } catch (error: AnalyzeError) {
                        refused = error.failure
                        null
                    }
                } else null
                val pictures = details?.get(PICTURES).array.orEmpty().map { it.text() }
                if (pictures.isNotEmpty()) return savePictures(pictures, details!!, run, options, dirs, control)
                // The site's sign-in, when there is one: cookies yt-dlp rotates during the run are kept. A page's
                // video goes with the page's own session instead.
                val checkout = if (details == null && !start.fromPage && !signedOut) signIns.checkout(start.url, dirs.work) else null
                if (options.listUrls.isNotEmpty()) File(dirs.work, "urls.txt").writeText(urlArgs(options.listUrls, dirs.work.path).second)
                val asMkv = unfinished >= TRIES_AS_MP4 && options.kind == "video" && options.container == "mp4"
                val saved = if (asMkv) options.copy(container = "mkv") else options
                val command = downloadCommand(canonicalUrl(source, start.url), source, saved, ytdlp.tools, paths,
                    auth = checkout?.auth, skipIds = skipIds, marker = marker, quick = quick && checkout == null,
                    urls = options.listUrls, folder = if (options.listUrls.isEmpty()) "" else folderName(run.title.ifEmpty { "Mix" }),
                    details = details != null, pieces = pieces)
                val (code, stalled) = try {
                    if (refused != null) 0 to "" else runAttempt(command, details?.toString().orEmpty(), tracker, control, run, saved, dirs)
                } finally {
                    checkout?.let(signIns::checkin)
                }
                saveFiles(tracker, run, saved, dirs)

                when (control.reason) {
                    StopReason.CANCEL -> {
                        removePartials(tracker.partials, File(paths.incomplete))
                        dirs.delete()
                        return finish(run.job, JobState.CANCELLED, "")
                    }
                    StopReason.PAUSE -> return finish(run.job, JobState.PAUSED, "", stage = "Paused")
                    StopReason.REQUEUE -> return finish(run.job, JobState.QUEUED, "", stage = "Waiting")
                    StopReason.NONE -> Unit
                }

                val snap = tracker.snapshot()
                run.job = run.job.copy(archived = run.job.archived + snap.archived, itemCount = maxOf(run.job.itemCount, snap.itemCount))
                val failures = tracker.errors.filterNot { harmlessError(it.text) }
                    .map { classify(it.text, it.itemId, signedIn = checkout != null, single = !source.isCollection) }
                    .toMutableList()
                if (stalled.isNotEmpty()) failures += Failure(CATEGORIES.getValue("stalled"), "No progress for ${STALL_MILLIS / 1000} s", stalled)
                if (failures.isEmpty() && code != 0) failures += classify("yt-dlp exited with status $code")
                refused?.let { failures += it }
                if (start.fromPage) failures.replaceAll(::forPageVideo)
                // yt-dlp's own words, for "adb logcat" when a download fails in a way the app can't explain.
                tracker.errors.forEach { Log.w(TAG, "download ${start.id} attempt $attempt: ${logged(run, it.text)}") }
                if (code != 0) Log.w(TAG, "download ${start.id} attempt $attempt: yt-dlp exited with status $code")
                if (failures.isEmpty()) return succeed(run, dirs)
                if (stalled.isNotEmpty() && !tracker.received) pieces = !pieces
                if (details != null && !start.fromPage) {
                    // Their addresses may have run out: read the link again, the usual way where there is one.
                    analyzer.forget(start.url)
                    if (!analyzer.readsItself(source)) {
                        fromDetails = false
                        attempt--
                        continue
                    }
                }
                if (quick && checkout == null) {
                    quick = false
                    attempt--
                    continue
                }
                if (signedOut) {
                    signedOut = false
                    failures.clear()
                    failures += withSignIn // the sign-in wasn't the reason
                } else if (checkout != null && !source.isCollection && withSignIn.isEmpty() && failures.any { it.signInMayCause(attempt) }) {
                    withSignIn = failures.toList()
                    signedOut = true
                    quick = source.site == "youtube"
                    attempt--
                    continue
                }

                val verdict = judge(failures)
                val headline = verdict.headline ?: failures.first()
                if (stalled.isEmpty() && headline.otherStreamsMayWork && !tracker.received) pieces = !pieces
                val skips = (skipIds + verdict.skippedIds).distinct()
                run.job = run.job.copy(skipIds = skips.joinToString(","), skipped = skips.size)
                when (verdict.policy) {
                    Policy.SKIP -> return if (source.isCollection && (run.job.saved > 0 || run.job.archived > 0)) {
                        succeed(run, dirs, note = "${skips.size} couldn't be downloaded: ${headline.category.final}")
                    } else {
                        dirs.delete()
                        finish(run.job, JobState.FAILED, headline.category.final, headline.category.action)
                    }
                    Policy.STOP -> return finish(run.job, JobState.FAILED, headline.category.final, headline.category.action)
                    Policy.PAUSE_QUEUE -> return finish(run.job, JobState.PAUSED, headline.category.final, stage = "Paused")
                    Policy.UPDATE -> {
                        if (updated || !updateTools(run)) {
                            return finish(run.job, JobState.FAILED, headline.category.final, headline.category.action)
                        }
                        updated = true
                    }
                    Policy.RETRY -> {
                        if (attempt >= MAX_ATTEMPTS) return finish(run.job, JobState.FAILED, headline.category.final, headline.category.action)
                        if (headline.category.key == "postprocess" && run.job.itemCount <= 1 && ++unfinished == TRIES_AS_MP4) continue // at once: what is downloaded only goes into another kind of file
                        if (waitToRetry(attempt, headline, tracker, control, run)) {
                            return finish(run.job, if (control.reason == StopReason.CANCEL) JobState.CANCELLED else JobState.PAUSED, "",
                                stage = if (control.reason == StopReason.CANCEL) "Cancelled" else "Paused")
                        }
                    }
                }
            }
        } catch (error: ToolsMissing) {
            finish(run.job, JobState.FAILED, CATEGORIES.getValue("tools").final, "repair_tools")
        } catch (error: VaultRefused) {
            finish(run.job, JobState.FAILED, error.message.orEmpty(), "vault") // its files wait for the next try
        } catch (error: CancellationException) {
            control.process?.stop()
            withContext(kotlinx.coroutines.NonCancellable) { finish(run.job, JobState.QUEUED, "", stage = "Waiting") }
            throw error
        } catch (error: Exception) {
            if (run.unnamed) Log.e(TAG, "download ${start.id} failed: ${error.javaClass.name}")
            else Log.e(TAG, "download ${start.id} failed", error)
            val failure = if (error is java.io.IOException && "ENOSPC" in error.message.orEmpty()) CATEGORIES.getValue("disk_full")
            else CATEGORIES.getValue("unknown")
            finish(run.job, JobState.FAILED, failure.final, failure.action)
        } finally {
            publish(start.id, null)
        }
    }

    /** Save a post's [pictures] themselves (yt-dlp takes only video and sound), several in a folder named after the post. */
    private suspend fun savePictures(pictures: List<String>, details: JsonObject, run: Progress, options: DownloadOptions, dirs: JobDirs, control: RunControl) {
        val title = run.title.ifEmpty { details["title"].text() }
        val name = folderName(title).ifEmpty { "Picture" }
        val folder = if (pictures.size > 1) File(dirs.root, name) else dirs.root
        for ((index, address) in pictures.withIndex()) {
            if (control.reason != StopReason.NONE) break
            publish(run, Snapshot(stage = "Downloading", title = title, thumbnail = run.job.thumbnail, itemIndex = index + 1,
                itemCount = pictures.size, itemsDone = index, overall = index.toDouble() / pictures.size))
            val more = index < pictures.lastIndex
            val file = File(folder, (if (pictures.size > 1) "${(index + 1).toString().padStart(2, '0')} - " else "") + "$name.${urlSplit(address).path.substringAfterLast('.', "jpg")}")
            if (VaultWaiting(dirs.work).handed(file.path)) continue
            withContext(Dispatchers.IO) {
                folder.mkdirs()
                Http.get(address, PLAYER_AGENT, { urlSplit(it).scheme == "https" }).use { response ->
                    if (response.code != 200) throw java.io.IOException("$address answered HTTP ${response.code}")
                    file.outputStream().use { response.body.copyTo(it) }
                }
            }
            saveOne(file, JsonObject(details - PICTURES - "thumbnail" + ("thumbnail" to JsonPrimitive(address))), run, options, dirs, more)
        }
        when (control.reason) {
            StopReason.NONE -> succeed(run, dirs)
            StopReason.PAUSE -> finish(run.job, JobState.PAUSED, "", stage = "Paused")
            StopReason.REQUEUE -> finish(run.job, JobState.QUEUED, "", stage = "Waiting")
            StopReason.CANCEL -> {
                dirs.delete()
                finish(run.job, JobState.CANCELLED, "")
            }
        }
    }

    /** One yt-dlp run, given [input]; returns its exit status and the ID of a video that stalled ("" when none did). */
    private suspend fun runAttempt(command: List<String>, input: String, tracker: ProgressTracker, control: RunControl, run: Progress,
                                   options: DownloadOptions, dirs: JobDirs): Pair<Int, String> = withContext(Dispatchers.IO) {
        // The last plain lines yt-dlp wrote: an option it refuses ("yt-dlp: error: ...") doesn't start with "ERROR:".
        val tail = ArrayDeque<String>()
        val begun = System.currentTimeMillis()
        var arrived = false
        val process = ytdlp.start(command, input) { stream, line ->
            val kind = tracker.feed(stream, line).kind
            if (line.startsWith(STREAMS_LOG) && !run.unnamed) Log.i(TAG, "download ${run.job.id}: $line")
            if (kind == "log") {
                tail.addLast(line)
                if (tail.size > LOG_TAIL) tail.removeFirst()
            } else if (!arrived && kind == "dl" && tracker.snapshot().downloaded > 0) {
                arrived = true
                val now = System.currentTimeMillis()
                Log.i(TAG, "download ${run.job.id}: first bytes ${now - begun} ms after yt-dlp started, ${now - run.job.createdAt} ms after it was added")
            }
        }
        control.process = process
        if (control.reason != StopReason.NONE) process.stop()
        var stalled = ""
        var lastWrite = 0L
        while (process.alive) {
            delay(WATCH_MILLIS)
            val snap = tracker.snapshot().withConversion(tracker, dirs)
            publish(run, snap)
            try {
                saveFiles(tracker, run, options, dirs)
            } catch (error: VaultRefused) {
                process.stop()
                throw error
            }
            if (stalled.isEmpty() && control.reason == StopReason.NONE) {
                stalled = tracker.stalled(STALL_MILLIS)
                if (stalled.isNotEmpty()) process.stop()
            }
            val now = System.currentTimeMillis()
            if (now - lastWrite > PERSIST_MILLIS) {
                lastWrite = now
                run.job = run.named(snap).copy(stage = snap.stage, progress = snap.overall,
                    itemIndex = snap.itemIndex, itemCount = snap.itemCount)
                jobs.update(run.job)
                // A page's video was named by its page.
                if (run.intoVault && !run.job.fromPage) queue.learnName(run.job.id, snap)
            }
        }
        val code = process.waitFor()
        // Paused or stopped, it shows how far it got, not how far it was at the last write.
        run.job = run.job.copy(progress = tracker.snapshot().overall)
        if (code != 0 && !run.unnamed) tail.forEach { Log.i(TAG, "download ${run.job.id} yt-dlp: $it") }
        code to stalled
    }

    private fun Snapshot.withConversion(tracker: ProgressTracker, dirs: JobDirs): Snapshot {
        if (tracker.convertingSince == 0L || duration <= 0) return this
        val (seconds, _) = readConvertProgress(File(dirs.work, "convert.progress"), tracker.convertingSince) ?: return this
        return copy(convertFraction = (seconds / duration).coerceIn(0.0, 1.0))
    }

    /** Wait before the next attempt, showing why; true when the wait was cut short by a pause or cancel. */
    private suspend fun waitToRetry(attempt: Int, failure: Failure, tracker: ProgressTracker, control: RunControl, run: Progress): Boolean {
        var left = retryDelay(attempt, DownloadDefaults.RETRY_DELAY, failure.category.key)
        while (left > 0) {
            if (control.reason != StopReason.NONE) return true
            tracker.markStage("Trying again in $left seconds", PHASE_WAIT, failure.category.cause)
            publish(run, tracker.snapshot())
            delay(1000)
            left--
        }
        return control.reason != StopReason.NONE
    }

    private suspend fun updateTools(run: Progress): Boolean {
        if (BuildConfig.FDROID && !settings.current.toolsAutoUpdate) return false // it needs a yes first (ui/ToolConsent.kt)
        run.job = run.job.copy(stage = "Updating the download tools")
        jobs.update(run.job)
        return try {
            val prefs = settings.current
            val result = updater.update(prefs.toolsChannel, prefs.toolsTag)
            settings.update { it.copy(toolsTag = result.version, toolsCheckedAt = System.currentTimeMillis()) }
            true
        } catch (error: Exception) {
            Log.w(TAG, "yt-dlp update failed", error)
            false
        }
    }

    /**
     * Save every file yt-dlp has reported and not yet saved: clean name, the list's folder under Movies
     * or Music, its subtitles or cover beside it, and a row in the library.
     */
    private suspend fun saveFiles(tracker: ProgressTracker, run: Progress, options: DownloadOptions, dirs: JobDirs) {
        val more = tracker.snapshot().itemCount > 1
        for (data in tracker.savedFiles()) {
            val path = data["filepath"].text()
            if (path.isEmpty() || path in run.savedPaths) continue
            run.savedPaths += path
            val staged = File(path)
            if (!staged.isFile || !insideRoot(staged, dirs.root)) continue
            try {
                saveOne(staged, data, run, options, dirs, more)
            } catch (error: VaultRefused) {
                throw error // the download stops: nothing may be saved anywhere else
            } catch (error: Exception) {
                if (run.unnamed) Log.e(TAG, "couldn't save a file of download ${run.job.id}: ${error.javaClass.name}")
                else Log.e(TAG, "couldn't save ${staged.name}", error)
                run.job = run.job.copy(message = if (run.unnamed) "A file couldn't be saved" else "A file couldn't be saved: ${error.message}")
            }
        }
    }

    /** Save one finished file; [more] when the download has others to fetch. */
    private suspend fun saveOne(staged: File, reported: JsonObject, run: Progress, options: DownloadOptions, dirs: JobDirs, more: Boolean) = withContext(Dispatchers.IO) {
        // The Library shows a private download's file by its name, with nothing of where it came from.
        val data = if (run.job.isPrivate) JsonObject(reported.filterKeys { it in FILE_FACTS }) else reported
        val subfolder = staged.parentFile!!.relativeTo(dirs.root).path.replace(File.separatorChar, '/')
        val place = saver.placeFor(staged.extension, subfolder)
        val shorter = shorterSide(staged, data)
        val labelQuality = options.filenameStyle == "title-quality" && options.kind == "video"
        if (options.kind == "audio" && options.lyrics && !run.job.isPrivate && staged.extension.lowercase() in AUDIO_EXTENSIONS) {
            // "<song>.lrc" from the site's captions or LRCLIB, beside the song and in its tags.
            lyrics.run(staged, data, options.subtitleLangs, options.lyricsOnline)
        }
        if (options.vault.isNotEmpty()) {
            // gfgLock names a file that is already there; the vault's folders can't be read from here.
            val waiting = VaultWaiting(dirs.work)
            waiting.add(vaultFiles(staged, place, finalName(staged.name, shorter, labelQuality, emptySet())), more)
            recordForVault(data, File(dirs.work, VAULT_ARCHIVE))
            handOver(waiting, run, options)
            return@withContext
        }
        val name = finalName(staged.name, shorter, labelQuality, saver.occupiedNames(place))
        val sidecars = sidecarsOf(staged)
        val saved = saver.save(staged, place, name)
        val newStem = saved.displayName.substringBeforeLast('.')
        val sidecarUris = sidecars.mapNotNull { sidecar ->
            val rest = sidecar.name.removePrefix(staged.name.substringBeforeLast('.')) // ".en.srt", ".jpg"
            saver.saveSidecar(sidecar, place, newStem + rest)?.let { Sidecar.line(it.uri.toString(), it.displayName) }
        }
        queue.listFile(LibraryItem(
            jobId = run.job.id, title = data["title"].text().ifEmpty { newStem }, uri = saved.uri.toString(),
            displayName = saved.displayName, folder = saved.folder, mime = saved.mime, size = saved.size,
            durationMs = ((data["duration"].number() ?: 0.0) * 1000).toLong(),
            kind = place.kind.name.lowercase(),
            sourceUrl = data["webpage_url"].text(), mediaId = data["id"].text(), extractor = data["extractor_key"].text(),
            thumbnail = data["thumbnail"].text(), sidecars = sidecarUris.joinToString("\n"), path = saver.pathTo(saved.uri),
        ))
        run.job = run.job.copy(saved = run.job.saved + 1, title = run.job.title.ifEmpty { data["title"].text() })
        jobs.update(run.job)
    }

    /** A finished file and its subtitles or lyrics, as a gfgLock vault takes them. */
    private fun vaultFiles(staged: File, place: SavePlace, name: String): List<VaultFile> {
        // The same folders as on the phone: "gfgRoyal/Video/Road Trip" becomes "Video/Road Trip".
        val into = place.segments.joinToString("/")
        val stem = staged.name.substringBeforeLast('.')
        return listOf(VaultFile(staged.path, name, into)) + sidecarsOf(staged).map { sidecar ->
            VaultFile(sidecar.path, name.substringBeforeLast('.') + sidecar.name.removePrefix(stem), into, counts = false)
        }
    }

    /**
     * Hand the [waiting] files to the gfgLock vault the download chose. Nothing goes to the phone's public
     * folders or the Library, which would show what the vault hides; a refusal stops the download with
     * gfgLock's reason ([VaultRefused]), and trying again goes on from here.
     */
    private suspend fun handOver(waiting: VaultWaiting, run: Progress, options: DownloadOptions) {
        val vault = PairedVault(options.vault, settings.current.vaultNames[options.vault].orEmpty(), options.vaultPin)
        waiting.handOver { file ->
            inbox.add(vault, File(file.path), file.name, file.into)
            if (file.counts) {
                run.job = run.job.copy(saved = run.job.saved + 1)
                jobs.update(run.job)
            }
        }
    }

    /** Note a finished video in the download's archive: a refusal stops yt-dlp before it always has, and the next try would fetch it again. */
    private fun recordForVault(data: JsonObject, archive: File) {
        val (site, id) = data["extractor_key"].text().lowercase() to data["id"].text()
        if (site.isEmpty() || id.isEmpty()) return
        val line = "$site $id"
        if (!archive.isFile || line !in archive.readLines()) archive.appendText(line + "\n")
    }

    /** The saved video's shorter side, from yt-dlp's file line or the file itself (0 for audio or unknown). */
    private fun shorterSide(file: File, data: JsonObject): Int {
        val height = data["height"].integer()
        val width = data["width"].integer()
        if (height != null && width != null && height > 0 && width > 0) return minOf(height, width).toInt()
        return runCatching {
            MediaMetadataRetriever().run {
                try {
                    setDataSource(file.path)
                    val h = extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull() ?: 0
                    val w = extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull() ?: 0
                    if (h > 0 && w > 0) minOf(h, w) else 0
                } finally {
                    release()
                }
            }
        }.getOrDefault(0)
    }

    private suspend fun succeed(run: Progress, dirs: JobDirs, note: String = "") {
        val job = run.job
        val message = when {
            note.isNotEmpty() -> note
            job.saved == 0 && job.archived > 0 -> "Already downloaded"
            job.saved == 0 -> "Nothing to download"
            else -> ""
        }
        val action = if (job.saved == 0 && job.archived > 0) "again" else ""
        dirs.delete()
        finish(job.copy(progress = 1.0), JobState.DONE, message, action, stage = if (job.saved > 0) "Saved" else "Finished")
    }

    private suspend fun finish(job: Job, state: String, message: String, action: String = "", stage: String = "") {
        val done = state in setOf(JobState.DONE, JobState.FAILED, JobState.CANCELLED)
        // Try again goes on from a failed download's files, and from a page video's details.
        val over = done && state != JobState.FAILED
        if (state == JobState.CANCELLED || (job.isPrivate && over)) JobDirs(context, job.id).delete()
        if (job.fromPage && over) queue.forgetDetails(job.id)
        jobs.update(job.copy(
            state = state,
            stage = stage.ifEmpty { if (state == JobState.FAILED) "Failed" else job.stage },
            // A private download has no page or site to go back to by itself.
            message = message, action = if (job.isPrivate && action != "open_browser") "" else action,
            finishedAt = if (done) System.currentTimeMillis() else 0,
        ))
    }

    /** Save the sound of a video in the Library as a song ([DownloadQueue.extractAudio]). */
    private suspend fun extract(job: Job, control: RunControl) {
        val item = db.library().byUri(job.url)
            ?: return finish(job, JobState.FAILED, CATEGORIES.getValue("source_missing").final)
        val options = DownloadOptions.fromJson(job.optionsJson)
        val dirs = JobDirs(context, job.id)
        jobs.update(job.copy(state = JobState.RUNNING, stage = "Starting", message = "", action = ""))
        try {
            val extracted = coroutineScope {
                val work = async {
                    extractor.extract(Uri.parse(item.uri), item.displayName, listFolderOf(item.folder),
                        item.title, "", item.sourceUrl, options, dirs.work) { publish(job.id, it) }
                }
                control.cancel = { work.cancel() }
                work.await()
            }
            val saved = extracted.saved
            queue.listFile(LibraryItem(jobId = job.id, title = extracted.title, uri = saved.uri.toString(),
                displayName = saved.displayName, folder = saved.folder, mime = saved.mime, size = saved.size,
                durationMs = extracted.durationMs, kind = "audio", sourceUrl = item.sourceUrl, mediaId = item.mediaId,
                extractor = item.extractor, thumbnail = item.thumbnail, path = saver.pathTo(saved.uri),
                sidecars = extracted.sidecars.joinToString("\n") { Sidecar.line(it.uri.toString(), it.displayName) }))
            finish(job.copy(saved = 1, progress = 1.0), JobState.DONE, "", stage = "Saved")
        } catch (error: CancellationException) {
            withContext(kotlinx.coroutines.NonCancellable) {
                if (control.reason == StopReason.NONE) throw error // the service itself is stopping
                finish(job, if (control.reason == StopReason.CANCEL) JobState.CANCELLED else JobState.PAUSED, "",
                    stage = if (control.reason == StopReason.CANCEL) "Cancelled" else "Paused")
            }
        } catch (error: ExtractError) {
            finish(job, JobState.FAILED, CATEGORIES[error.category]?.final ?: error.message.orEmpty())
        } catch (error: Exception) {
            Log.e(TAG, "extracting ${job.url} failed", error)
            finish(job, JobState.FAILED, CATEGORIES.getValue("extract_failed").final)
        } finally {
            dirs.delete()
            publish(job.id, null)
        }
    }

    /** The archive a link's downloads are recorded in, as the desktop names it: "<link key>-<profile>.txt". */
    private fun archiveFor(source: Source, options: DownloadOptions): File =
        File(File(context.filesDir, "archives"), "${source.archiveKey}-${options.profile}.txt")

    companion object {
        private const val TAG = "JobRunner"
        const val MAX_ATTEMPTS = 5
        /** This many tries go into an MP4 before the video is saved as an MKV. */
        private const val TRIES_AS_MP4 = 2
        /** A job's source kind when it saves the audio of a video in the Library (its url is the video's). */
        const val EXTRACT = "extract"
        /** What the Library is told of a private download's file. */
        private val FILE_FACTS = setOf("height", "width", "duration")
        /** The archive of a download saved into a gfgLock vault, in its job's folder (the desktop's VAULT_ARCHIVE). */
        const val VAULT_ARCHIVE = "vault-archive.txt"
        /** A video downloading without a new byte for this long has stalled (the desktop's STALL_SECONDS). */
        const val STALL_MILLIS = 90_000L
        private const val WATCH_MILLIS = 500L
        private const val PERSIST_MILLIS = 3_000L
        private const val LOG_TAIL = 15
        /** How the step that picks YouTube's video server starts its lines, for "adb logcat". */
        private const val STREAMS_LOG = "[GfgmdStreams]"
    }
}

/** A download's own folders: yt-dlp's output root (with .incomplete) and its scratch folder. */
class JobDirs(private val context: Context, id: Long) {
    private val base = File(File(context.filesDir, "jobs"), id.toString())
    val root = File(base, "out")
    val work = File(base, "work")

    fun prepare() {
        File(root, ".incomplete").mkdirs()
        work.mkdirs()
        File(context.filesDir, "archives").mkdirs()
    }

    fun delete() {
        base.deleteRecursively()
    }
}
