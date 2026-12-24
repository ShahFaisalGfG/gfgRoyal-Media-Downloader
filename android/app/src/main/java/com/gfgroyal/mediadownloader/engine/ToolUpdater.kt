package com.gfgroyal.mediadownloader.engine

import android.util.Log
import com.gfgroyal.mediadownloader.core.MAX_CHECKSUM_BYTES
import com.gfgroyal.mediadownloader.core.MAX_TOOL_BYTES
import com.gfgroyal.mediadownloader.core.YTDLP_ASSET
import com.gfgroyal.mediadownloader.core.YTDLP_CHECKSUMS
import com.gfgroyal.mediadownloader.core.YTDLP_NIGHTLY
import com.gfgroyal.mediadownloader.core.YTDLP_STABLE
import com.gfgroyal.mediadownloader.core.allowedToolUrl
import com.gfgroyal.mediadownloader.core.parseChecksums
import com.gfgroyal.mediadownloader.core.releaseTag
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.security.MessageDigest

/**
 * Keeps yt-dlp current, as the desktop's tool installer does: the release's SHA2-256SUMS names the hash
 * the new file must have, the file is checked before it replaces the one in use, and the new copy must
 * answer --version, or the old one comes back. Sites change often, so a stale yt-dlp stops working.
 */
class ToolUpdater(private val ytdlp: YtDlp, private val userAgent: String) {
    private val busy = Mutex()

    /** What an update did: the version now in use, and whether it changed. */
    data class Result(val version: String, val changed: Boolean)

    /** Install the newest yt-dlp from [channel] ("stable" or "nightly") unless [installedTag] is it already. */
    suspend fun update(channel: String, installedTag: String): Result = busy.withLock {
        withContext(Dispatchers.IO) {
            ytdlp.prepare()
            val base = if (channel == "nightly") YTDLP_NIGHTLY else YTDLP_STABLE
            val (sums, tag) = Http.get(base + YTDLP_CHECKSUMS, userAgent, ::allowedToolUrl).use { response ->
                if (response.code != 200) throw IOException("yt-dlp's checksums answered HTTP ${response.code}")
                val text = response.readLimited(MAX_CHECKSUM_BYTES)
                if (text.size > MAX_CHECKSUM_BYTES) throw IOException("yt-dlp's checksums are unexpectedly large")
                parseChecksums(text.toString(Charsets.UTF_8)) to releaseTag(response.finalUrl)
            }
            if (tag.isNotEmpty() && tag == installedTag) return@withContext Result(tag, false)
            val expected = sums[YTDLP_ASSET] ?: throw IOException("yt-dlp's checksums don't list $YTDLP_ASSET")
            val target = ytdlp.ytdlpFile
            val download = File(target.parentFile, "$YTDLP_ASSET.download")
            val backup = File(target.parentFile, "$YTDLP_ASSET.previous")
            try {
                fetch(base + YTDLP_ASSET, download, expected)
                ytdlp.replacing {
                    target.copyTo(backup, overwrite = true)
                    if (!download.renameTo(target)) throw IOException("the new yt-dlp couldn't be put in place")
                }
                val version = ytdlp.version()
                if (version.isEmpty()) {
                    ytdlp.replacing { backup.copyTo(target, overwrite = true) }
                    throw IOException("the new yt-dlp didn't start, so the previous one was kept")
                }
                Result(tag.ifEmpty { version }, true)
            } finally {
                download.delete()
                backup.delete()
            }
        }
    }

    private fun fetch(url: String, target: File, sha256: String) {
        val digest = MessageDigest.getInstance("SHA-256")
        Http.get(url, userAgent, ::allowedToolUrl).use { response ->
            if (response.code != 200) throw IOException("$url answered HTTP ${response.code}")
            var total = 0L
            target.outputStream().use { out ->
                response.body.use { input ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read < 0) break
                        total += read
                        if (total > MAX_TOOL_BYTES) throw IOException("yt-dlp's download is unexpectedly large")
                        digest.update(buffer, 0, read)
                        out.write(buffer, 0, read)
                    }
                }
            }
        }
        val actual = digest.digest().joinToString("") { "%02x".format(it) }
        if (actual != sha256) {
            target.delete()
            Log.w("ToolUpdater", "yt-dlp hash mismatch: expected $sha256, got $actual")
            throw IOException("the downloaded yt-dlp doesn't match its published checksum")
        }
    }
}
