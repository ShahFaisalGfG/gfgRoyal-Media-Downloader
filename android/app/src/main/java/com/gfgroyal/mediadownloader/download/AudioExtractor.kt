package com.gfgroyal.mediadownloader.download

import android.content.Context
import android.net.Uri
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.MAX_COVER_BYTES
import com.gfgroyal.mediadownloader.core.Snapshot
import com.gfgroyal.mediadownloader.core.STRICT_JSON
import com.gfgroyal.mediadownloader.core.VideoProbe
import com.gfgroyal.mediadownloader.core.audioEncoding
import com.gfgroyal.mediadownloader.core.audioStem
import com.gfgroyal.mediadownloader.core.coverCommand
import com.gfgroyal.mediadownloader.core.extractCommand
import com.gfgroyal.mediadownloader.core.ffmetadata
import com.gfgroyal.mediadownloader.core.pictureBlock
import com.gfgroyal.mediadownloader.core.readProbe
import com.gfgroyal.mediadownloader.core.songTags
import com.gfgroyal.mediadownloader.core.uniqueName
import com.gfgroyal.mediadownloader.engine.LyricsStep
import com.gfgroyal.mediadownloader.engine.YtDlp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.io.File
import java.io.IOException

/** The video has nothing to extract, or FFmpeg couldn't; [category] is the error's key (core/Errors.kt). */
class ExtractError(val category: String, message: String) : Exception(message)

/**
 * Saves the sound of a video in the Library as a song in gfgRoyal/Audio (`gfgmd/core/extract.py`'s
 * AudioExtractor): the video is copied out of MediaStore, FFmpeg writes the audio with the video's tags
 * and thumbnail, the lyrics step adds lyrics, and the song is saved as a download would be.
 */
class AudioExtractor(private val context: Context, private val ytdlp: YtDlp, private val saver: MediaSaver, private val lyrics: LyricsStep) {
    /** What was saved, for the Library. */
    data class Extracted(val saved: SavedFile, val title: String, val artist: String, val durationMs: Long, val sidecars: List<SavedFile>)

    /** Extract [video] into [work] and save it; [publish] gets progress; throws ExtractError. */
    suspend fun extract(video: Uri, displayName: String, folder: String, title: String, uploader: String, url: String,
                        options: DownloadOptions, work: File, publish: (Snapshot) -> Unit): Extracted = withContext(Dispatchers.IO) {
        work.mkdirs()
        publish(Snapshot(stage = "Reading the video", title = title, phase = "post"))
        val input = File(work, "video.${displayName.substringAfterLast('.', "mp4")}")
        try {
            context.contentResolver.openInputStream(video)?.use { source -> input.outputStream().use { source.copyTo(it) } }
                ?: throw ExtractError("source_missing", "The video file is no longer there.")
        } catch (error: IOException) {
            throw ExtractError("source_missing", "The video file couldn't be read: ${error.message}")
        } catch (error: SecurityException) {
            throw ExtractError("source_missing", "The app may no longer read this video: ${error.message}")
        }
        val probe = probe(input)
        if (probe.audioStream < 0) throw ExtractError("no_audio", "The video has no audio to extract.")
        val (extension, codecArgs) = audioEncoding(options, probe.audioCodec)
        val tags = if (options.embedMetadata) songTags(probe, title, uploader, url).toMutableMap() else mutableMapOf()
        val cover = if (options.embedThumbnail) cover(input, probe, options, work) else null
        if (cover != null && extension in setOf("opus", "ogg")) tags["METADATA_BLOCK_PICTURE"] = pictureBlock(cover.readBytes())
        val metadata = if (tags.isNotEmpty()) File(work, "tags.txt").apply { writeText(ffmetadata(tags)) } else null
        val stem = audioStem(displayName)
        val staged = File(work, "$stem.$extension")
        val code = ytdlp.runTool("ffmpeg", extractCommand(input.path, probe, options, metadata?.path, cover?.path, staged.path, codecArgs)) { stream, line ->
            if (stream == "out" && line.startsWith("out_time_us=") && probe.duration > 0) {
                val seconds = (line.substringAfter('=').toLongOrNull() ?: 0L) / 1_000_000.0
                publish(Snapshot(stage = "Saving the audio", title = title, phase = "post", duration = probe.duration,
                    convertFraction = (seconds / probe.duration).coerceIn(0.0, 1.0)))
            }
        }
        input.delete()
        if (code != 0 || !staged.isFile) throw ExtractError("extract_failed", "The audio couldn't be extracted (FFmpeg status $code).")
        if (options.lyrics) {
            publish(Snapshot(stage = "Adding lyrics", title = title, phase = "post"))
            val info = JsonObject(mapOf("title" to JsonPrimitive(tags["title"] ?: title), "artist" to JsonPrimitive(tags["artist"] ?: uploader),
                "album" to JsonPrimitive(tags["album"].orEmpty()), "duration" to JsonPrimitive(probe.duration)))
            lyrics.run(staged, info, options.subtitleLangs, options.lyricsOnline)
        }
        val target = saver.placeFor(extension, folder)
        val name = uniqueName(stem, "", extension, saver.occupiedNames(target))
        val saved = saver.save(staged, target, name)
        val lrc = File(work, "$stem.lrc").takeIf { it.isFile }?.let { saver.saveSidecar(it, target, name.substringBeforeLast('.') + ".lrc") }
        val art = if (cover != null && extension == "wav") saver.saveSidecar(cover, target, name.substringBeforeLast('.') + ".jpg") else null
        Extracted(saved, tags["title"] ?: stem, tags["artist"] ?: uploader, (probe.duration * 1000).toLong(), listOfNotNull(lrc, art))
    }

    private suspend fun probe(video: File): VideoProbe {
        val out = StringBuilder()
        val code = ytdlp.runTool("ffprobe", listOf("-v", "error", "-show_format", "-show_streams", "-of", "json", video.path)) { stream, line ->
            if (stream == "out") out.append(line).append('\n')
        }
        val data = runCatching { STRICT_JSON.parseToJsonElement(out.toString()) as JsonObject }.getOrNull()
        if (code != 0 || data == null) throw ExtractError("bad_video", "The video couldn't be read. It may be damaged.")
        return readProbe(data)
    }

    /** The cover as a JPEG (square when chosen) from the video's thumbnail; null when it has none. */
    private suspend fun cover(video: File, probe: VideoProbe, options: DownloadOptions, work: File): File? {
        var source = emptyList<String>()
        if (probe.coverStream >= 0) {
            source = listOf("-i", video.path, "-map", "0:${probe.coverStream}")
        } else if (probe.attachmentStream >= 0) {
            val attached = File(work, "attached")
            // FFmpeg writes an attachment out only while it reads the file; the null output reads nothing.
            ytdlp.runTool("ffmpeg", listOf("-v", "error", "-y", "-dump_attachment:${probe.attachmentStream}", attached.path,
                "-i", video.path, "-t", "0", "-f", "null", "-"))
            if (attached.isFile) source = listOf("-i", attached.path)
        }
        if (source.isEmpty()) return null
        val target = File(work, "cover.jpg")
        val code = ytdlp.runTool("ffmpeg", coverCommand(source, options.cover == "square", target.path))
        return target.takeIf { code == 0 && it.isFile && it.length() <= MAX_COVER_BYTES } // the audio is still worth having without it
    }
}
