package com.gfgroyal.mediadownloader.engine

import android.media.MediaMetadataRetriever
import android.util.Log
import com.gfgroyal.mediadownloader.core.LyricsResult
import com.gfgroyal.mediadownloader.core.MAX_LYRICS_RESPONSE_BYTES
import com.gfgroyal.mediadownloader.core.STRICT_JSON
import com.gfgroyal.mediadownloader.core.addLyrics
import com.gfgroyal.mediadownloader.core.urlSplit
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import java.io.File
import java.io.IOException

/**
 * The lyrics step on the phone (core/Lyrics.kt does the work): LRCLIB read over HTTPS, the song's own
 * length read from the file, and plain lyrics put in an M4A's or FLAC's tags by FFmpeg, kept only when
 * every stream came through.
 */
class LyricsStep(private val ytdlp: YtDlp, private val userAgent: String) {
    /** Save "<song>.lrc" beside [audio] and embed the lyrics; never throws. */
    fun run(audio: File, info: JsonObject, languages: String, online: Boolean): LyricsResult = try {
        addLyrics(audio, info, languages, online, lengthOf(audio), ::fetch, ::tag)
    } catch (error: Exception) {
        Log.w(TAG, "the lyrics step failed for ${audio.name}", error)
        LyricsResult()
    }

    private fun fetch(url: String): JsonElement? {
        val parts = urlSplit(url)
        Http.get(url, userAgent, { address -> urlSplit(address).let { it.scheme == "https" && it.hostname == parts.hostname } },
            mapOf("Accept" to "application/json"), timeoutMs = TIMEOUT_MS).use { response ->
            if (response.code == 404) return null
            val body = response.readLimited(MAX_LYRICS_RESPONSE_BYTES)
            if (body.size > MAX_LYRICS_RESPONSE_BYTES) throw IOException("the lyrics answer is too large")
            return runCatching { STRICT_JSON.parseToJsonElement(body.toString(Charsets.UTF_8)) }
                .getOrElse { throw IOException("LRCLIB's answer isn't JSON") }
        }
    }

    /** Copy the file with a lyrics tag added; kept only when FFmpeg wrote every stream. */
    private fun tag(audio: File, text: String): Boolean = runBlocking {
        val temporary = File(audio.parentFile, "${audio.nameWithoutExtension}.lyrics-tmp.${audio.extension}")
        try {
            val code = ytdlp.runTool("ffmpeg", listOf("-v", "error", "-y", "-i", audio.path, "-map", "0", "-c", "copy",
                "-map_metadata", "0", "-metadata", "lyrics=$text", temporary.path))
            if (code != 0 || streamCount(temporary) != streamCount(audio)) return@runBlocking false
            temporary.renameTo(audio)
        } catch (error: Exception) {
            Log.w(TAG, "the lyrics tag couldn't be added to ${audio.name}", error)
            false
        } finally {
            temporary.delete()
        }
    }

    private suspend fun streamCount(file: File): Int {
        var count = 0
        val code = ytdlp.runTool("ffprobe", listOf("-v", "error", "-show_entries", "stream=index", "-of", "csv=p=0", file.path)) { stream, line ->
            if (stream == "out" && line.isNotBlank()) count++
        }
        return if (code == 0) count else -1
    }

    private fun lengthOf(file: File): Double = runCatching {
        MediaMetadataRetriever().run {
            try {
                setDataSource(file.path)
                (extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L) / 1000.0
            } finally {
                release()
            }
        }
    }.getOrDefault(0.0)

    private companion object {
        const val TAG = "LyricsStep"
        const val TIMEOUT_MS = 10_000
    }
}
