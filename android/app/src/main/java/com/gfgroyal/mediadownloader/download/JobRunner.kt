package com.gfgroyal.mediadownloader.download

import android.content.Context
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.util.Log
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
import com.gfgroyal.mediadownloader.core.explain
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
import com.gfgroyal.mediadownloader.core.formatLabel
import com.gfgroyal.mediadownloader.core.harmlessError
import com.gfgroyal.mediadownloader.core.insideRoot
import com.gfgroyal.mediadownloader.core.integer
import com.gfgroyal.mediadownloader.core.judge
import com.gfgroyal.mediadownloader.core.number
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
    private val publish: (Long, Snapshot?) -> Unit,
) {
    private val jobs = db.jobs()

    /** The job as it stands, and the files saved so far, so a retry doesn't save one twice. */
    private class Progress(var job: Job) {
        val savedPaths = mutableSetOf<String>()
    }

    suspend fun run(start: Job, control: RunControl) {
        if (start.sourceKind == EXTRACT) return extract(start, control)
        val source = try {
            sourceFromUrl(start.url)
        } catch (error: IllegalArgumentException) {
            return finish(start, JobState.FAILED, error.message.orEmpty())
        }
        val options = DownloadOptions.fromJson(start.optionsJson)
        val dirs = JobDirs(context, start.id)
        // A download into a gfgLock vault keeps its archive in its own folder (gone with the job), as on the
        // desktop: the shared archive would otherwise skip it next time, though it was never saved publicly.
        val archive = if (options.vault.isNotEmpty()) File(dirs.work, VAULT_ARCHIVE) else archiveFor(source, options)
        val paths = RunPaths(dirs.root.path, archive.path, dirs.work.path, ytdlp.cacheDir.path)
        val run = Progress(start.copy(state = JobState.RUNNING, stage = "Starting", message = "", action = ""))
        jobs.update(run.job)
        var updated = false
        var attempt = run.job.attempts
        // The first try skips YouTube's JavaScript challenge, which takes seconds; if it fails, the usual way follows at once.
        var quick = source.site == "youtube"
        // Before that: what the link sheet already read, or what only the app itself can read.
        var fromDetails = options.items.isEmpty() && options.listUrls.isEmpty()
        try {
            ytdlp.prepare()
            while (true) {
                attempt++
                run.job = run.job.copy(attempts = attempt)
                val marker = runMarker()
                val tracker = ProgressTracker(expected = options.listUrls.size, convertLabel = if (options.kind == "audio") formatLabel("", options) else "", marker = marker)
                val skipIds = run.job.skipIds.split(',').filter { it.isNotEmpty() }
                dirs.prepare()
                publish(start.id, tracker.snapshot().copy(title = run.job.title, thumbnail = run.job.thumbnail))
                var refused: Failure? = null
                val details = if (fromDetails) {
                    try {
                        analyzer.detailsFor(start.url)
                    } catch (error: AnalyzeError) {
                        refused = error.failure
                        null
                    }
                } else null
                val pictures = details?.get(PICTURES).array.orEmpty().map { it.text() }
                if (pictures.isNotEmpty()) return savePictures(pictures, details!!, run, options, dirs, control)
                // The site's sign-in, when there is one: cookies yt-dlp rotates during the run are kept.
                val checkout = if (details == null) signIns.checkout(start.url, dirs.work) else null
                if (options.listUrls.isNotEmpty()) File(dirs.work, "urls.txt").writeText(urlArgs(options.listUrls, dirs.work.path).second)
                val command = downloadCommand(canonicalUrl(source, start.url), source, options, ytdlp.tools, paths,
                    auth = checkout?.auth, skipIds = skipIds, marker = marker, quick = quick && checkout == null,
                    urls = options.listUrls, folder = if (options.listUrls.isEmpty()) "" else folderName(run.job.title.ifEmpty { "Mix" }),
                    details = details?.let { File(dirs.work, DETAILS).apply { writeText(it.toString()) }.path }.orEmpty())
                val (code, stalled) = try {
                    if (refused != null) 0 to "" else runAttempt(command, tracker, control, run, options, dirs)
                } finally {
                    checkout?.let(signIns::checkin)
                }
                saveFiles(tracker, run, options, dirs)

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
                    .map { explain(it.text, it.itemId, signedIn = checkout != null, single = !source.isCollection) }
                    .toMutableList()
                if (stalled.isNotEmpty()) failures += Failure(CATEGORIES.getValue("stalled"), "No progress for ${STALL_MILLIS / 1000} s", stalled)
                if (failures.isEmpty() && code != 0) failures += explain("yt-dlp exited with status $code")
                refused?.let { failures += it }
                // yt-dlp's own words, for "adb logcat" when a download fails in a way the app can't explain.
                tracker.errors.forEach { Log.w(TAG, "download ${start.id} attempt $attempt: ${it.text}") }
                if (code != 0) Log.w(TAG, "download ${start.id} attempt $attempt: yt-dlp exited with status $code")
                if (failures.isEmpty()) return succeed(run, dirs)
                if (details != null) {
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

                val verdict = judge(failures)
                val headline = verdict.headline ?: failures.first()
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
            dirs.delete()
            finish(run.job, JobState.FAILED, error.message.orEmpty(), "vault")
        } catch (error: CancellationException) {
            control.process?.stop()
            withContext(kotlinx.coroutines.NonCancellable) { finish(run.job, JobState.QUEUED, "", stage = "Waiting") }
            throw error
        } catch (error: Exception) {
            Log.e(TAG, "download ${start.id} failed", error)
            val failure = if (error is java.io.IOException && "ENOSPC" in error.message.orEmpty()) CATEGORIES.getValue("disk_full")
            else CATEGORIES.getValue("unknown")
            finish(run.job, JobState.FAILED, failure.final, failure.action)
        } finally {
            File(dirs.work, DETAILS).delete() // it may carry a sign-in's cookies
            publish(start.id, null)
        }
    }

    /** Save a post's [pictures] themselves (yt-dlp takes only video and sound), several in a folder named after the post. */
    private suspend fun savePictures(pictures: List<String>, details: JsonObject, run: Progress, options: DownloadOptions, dirs: JobDirs, control: RunControl) {
        val title = run.job.title.ifEmpty { details["title"].text() }
        val name = folderName(title).ifEmpty { "Picture" }
        val folder = if (pictures.size > 1) File(dirs.root, name) else dirs.root
        for ((index, address) in pictures.withIndex()) {
            if (control.reason != StopReason.NONE) break
            publish(run.job.id, Snapshot(stage = "Downloading", title = title, thumbnail = run.job.thumbnail, itemIndex = index + 1,
                itemCount = pictures.size, itemsDone = index, overall = index.toDouble() / pictures.size))
            val file = File(folder, (if (pictures.size > 1) "${(index + 1).toString().padStart(2, '0')} - " else "") + "$name.${urlSplit(address).path.substringAfterLast('.', "jpg")}")
            withContext(Dispatchers.IO) {
                folder.mkdirs()
                Http.get(address, PLAYER_AGENT, { urlSplit(it).scheme == "https" }).use { response ->
                    if (response.code != 200) throw java.io.IOException("$address answered HTTP ${response.code}")
                    file.outputStream().use { response.body.copyTo(it) }
                }
            }
            saveOne(file, JsonObject(details - PICTURES - "thumbnail" + ("thumbnail" to JsonPrimitive(address))), run, options, dirs)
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

    /** One yt-dlp run; returns its exit status and the ID of a video that stalled ("" when none did). */
    private suspend fun runAttempt(command: List<String>, tracker: ProgressTracker, control: RunControl, run: Progress,
                                   options: DownloadOptions, dirs: JobDirs): Pair<Int, String> = withContext(Dispatchers.IO) {
        // The last plain lines yt-dlp wrote: an option it refuses ("yt-dlp: error: ...") doesn't start with "ERROR:".
        val tail = ArrayDeque<String>()
        val begun = System.currentTimeMillis()
        var arrived = false
        val process = ytdlp.start(command) { stream, line ->
            val kind = tracker.feed(stream, line).kind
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
            publish(run.job.id, snap)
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
                run.job = run.job.copy(title = snap.title.ifEmpty { run.job.title }, thumbnail = snap.thumbnail.ifEmpty { run.job.thumbnail },
                    stage = snap.stage, progress = snap.overall, itemIndex = snap.itemIndex, itemCount = snap.itemCount)
                jobs.update(run.job)
            }
        }
        val code = process.waitFor()
        if (code != 0) tail.forEach { Log.i(TAG, "download ${run.job.id} yt-dlp: $it") }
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
            publish(run.job.id, tracker.snapshot())
            delay(1000)
            left--
        }
        return control.reason != StopReason.NONE
    }

    private suspend fun updateTools(run: Progress): Boolean {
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
        for (data in tracker.savedFiles()) {
            val path = data["filepath"].text()
            if (path.isEmpty() || path in run.savedPaths) continue
            run.savedPaths += path
            val staged = File(path)
            if (!staged.isFile || !insideRoot(staged, dirs.root)) continue
            try {
                saveOne(staged, data, run, options, dirs)
            } catch (error: VaultRefused) {
                throw error // the download stops: nothing may be saved anywhere else
            } catch (error: Exception) {
                Log.e(TAG, "couldn't save ${staged.name}", error)
                run.job = run.job.copy(message = "A file couldn't be saved: ${error.message}")
            }
        }
    }

    private suspend fun saveOne(staged: File, data: JsonObject, run: Progress, options: DownloadOptions, dirs: JobDirs) = withContext(Dispatchers.IO) {
        val subfolder = staged.parentFile!!.relativeTo(dirs.root).path.replace(File.separatorChar, '/')
        val place = saver.placeFor(staged.extension, subfolder)
        val shorter = shorterSide(staged, data)
        val labelQuality = options.filenameStyle == "title-quality" && options.kind == "video"
        if (options.kind == "audio" && options.lyrics && staged.extension.lowercase() in AUDIO_EXTENSIONS) {
            // "<song>.lrc" from the site's captions or LRCLIB, beside the song and in its tags.
            lyrics.run(staged, data, options.subtitleLangs, options.lyricsOnline)
        }
        if (options.vault.isNotEmpty()) {
            // gfgLock names a file that is already there; the vault's folders can't be read from here.
            saveToVault(staged, data, run, options, place, finalName(staged.name, shorter, labelQuality, emptySet()))
            jobs.update(run.job)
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
        db.library().insert(LibraryItem(
            jobId = run.job.id, title = data["title"].text().ifEmpty { newStem }, uri = saved.uri.toString(),
            displayName = saved.displayName, folder = saved.folder, mime = saved.mime, size = saved.size,
            durationMs = ((data["duration"].number() ?: 0.0) * 1000).toLong(),
            kind = place.kind.name.lowercase(),
            sourceUrl = data["webpage_url"].text(), mediaId = data["id"].text(), extractor = data["extractor_key"].text(),
            thumbnail = data["thumbnail"].text(), sidecars = sidecarUris.joinToString("\n"),
        ))
        run.job = run.job.copy(saved = run.job.saved + 1, title = run.job.title.ifEmpty { data["title"].text() })
        jobs.update(run.job)
    }

    /**
     * Hand a finished file and its subtitles or lyrics to the gfgLock vault the download chose. Nothing goes
     * to the phone's public folders; a refusal stops the download with gfgLock's reason ([VaultRefused]).
     */
    private suspend fun saveToVault(staged: File, data: JsonObject, run: Progress, options: DownloadOptions, place: SavePlace, name: String) {
        val vault = PairedVault(options.vault, settings.current.vaultName, options.vaultPin)
        // The same folders as on the phone: "gfgRoyal/Video/Road Trip" becomes "Video/Road Trip".
        val into = place.segments.joinToString("/")
        val path = inbox.add(vault, staged, name, into)
        val stem = staged.name.substringBeforeLast('.')
        for (sidecar in sidecarsOf(staged)) inbox.add(vault, sidecar, name.substringBeforeLast('.') + sidecar.name.removePrefix(stem), into)
        val size = staged.length()
        staged.delete()
        db.library().insert(LibraryItem(
            jobId = run.job.id, title = data["title"].text().ifEmpty { name.substringBeforeLast('.') }, uri = "",
            displayName = name, folder = "gfgLock: ${vault.name.ifEmpty { "vault" }}/$path", mime = MediaSaver.mimeOf(name), size = size,
            durationMs = ((data["duration"].number() ?: 0.0) * 1000).toLong(),
            kind = place.kind.name.lowercase(),
            sourceUrl = data["webpage_url"].text(), mediaId = data["id"].text(), extractor = data["extractor_key"].text(),
            thumbnail = data["thumbnail"].text(),
        ))
        run.job = run.job.copy(saved = run.job.saved + 1, title = run.job.title.ifEmpty { data["title"].text() })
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
        jobs.update(job.copy(
            state = state,
            stage = stage.ifEmpty { if (state == JobState.FAILED) "Failed" else job.stage },
            message = message, action = action,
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
            db.library().insert(LibraryItem(jobId = job.id, title = extracted.title, uri = saved.uri.toString(),
                displayName = saved.displayName, folder = saved.folder, mime = saved.mime, size = saved.size,
                durationMs = extracted.durationMs, kind = "audio", sourceUrl = item.sourceUrl, mediaId = item.mediaId,
                extractor = item.extractor, thumbnail = item.thumbnail,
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
        /** A job's source kind when it saves the audio of a video in the Library (its url is the video's). */
        const val EXTRACT = "extract"
        /** The link's details as read, for yt-dlp to download from, in the job's scratch folder. */
        private const val DETAILS = "details.json"
        /** The archive of a download saved into a gfgLock vault, in its job's folder (the desktop's VAULT_ARCHIVE). */
        const val VAULT_ARCHIVE = "vault-archive.txt"
        /** A video downloading without a new byte for this long has stalled (the desktop's STALL_SECONDS). */
        const val STALL_MILLIS = 90_000L
        private const val WATCH_MILLIS = 500L
        private const val PERSIST_MILLIS = 3_000L
        private const val LOG_TAIL = 15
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
