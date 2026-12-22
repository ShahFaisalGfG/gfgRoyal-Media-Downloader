package com.gfgroyal.mediadownloader.engine

import android.os.Build
import com.gfgroyal.mediadownloader.BuildConfig
import com.gfgroyal.mediadownloader.core.FeedUnreachable
import com.gfgroyal.mediadownloader.core.Opener
import com.gfgroyal.mediadownloader.core.Release
import com.gfgroyal.mediadownloader.core.UpdateFile
import com.gfgroyal.mediadownloader.core.UpdateSource
import com.gfgroyal.mediadownloader.core.checkFeedUrl
import com.gfgroyal.mediadownloader.core.fetchRelease
import com.gfgroyal.mediadownloader.core.isNewer
import com.gfgroyal.mediadownloader.core.pickPackage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException

/** What the app update check found. */
sealed interface UpdateCheck {
    data object UpToDate : UpdateCheck
    /** A newer release: its APK for this phone ([file], from the signed manifest) and where it downloads from. */
    data class Available(val release: Release, val file: UpdateFile?, val downloadUrl: String, val pageUrl: String) : UpdateCheck
}

/**
 * The app's own update check: the signed update-android.json of the newest "android-vX.Y.Z" release
 * (core/UpdateFeed.kt), verified with the publisher's keys, which are the desktop app's release keys.
 */
class AppUpdates(private val userAgent: String) {
    val source = UpdateSource(
        version = BuildConfig.VERSION_NAME.substringBefore('-'),
        baseUrl = REPO_URL,
        apiUrl = "https://api.github.com/repos/ShahFaisalGfG/gfgRoyal-Media-Downloader/releases?per_page=30",
        publicKeys = PUBLIC_KEYS,
    )

    private val opener = Opener { feed, url, limit ->
        try {
            Http.get(url, feed.userAgent, { address -> runCatching { checkFeedUrl(feed, address) }.isSuccess },
                mapOf("Accept" to "application/vnd.github+json")).use { response ->
                if (response.code == 404) null else response.readLimited(limit)
            }
        } catch (error: IOException) {
            throw FeedUnreachable("$url could not be read: ${error.message}")
        }
    }

    /** Throws FeedError when the update information can't be fetched or trusted. */
    suspend fun check(): UpdateCheck = withContext(Dispatchers.IO) {
        val release = fetchRelease(source, opener) ?: return@withContext UpdateCheck.UpToDate
        if (!isNewer(release.version, source.version)) return@withContext UpdateCheck.UpToDate
        // The APK made for this phone's processor, else the universal one.
        val apk = Build.SUPPORTED_ABIS.firstNotNullOfOrNull { pickPackage(release, "apk", it) } ?: pickPackage(release, "apk", "universal")
        val file = apk?.files?.firstOrNull()
        UpdateCheck.Available(release, file, file?.let { source.fileUrl(release.tag, it.name) }.orEmpty(), release.notesUrl)
    }

    companion object {
        const val REPO_URL = "https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader"

        /** The desktop app's release keys (gfgmd/config/defaults.py UpdateInfo.PUBLIC_KEYS): one publisher. */
        val PUBLIC_KEYS = listOf(
            """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEmE9nOZHlSekC2pAe8+f67uACbtff
oyB9smRSo81o5hzMlv96+moKAFBzDO4yhcr52s7vgIeMtTUO7L6E361Ihw==
-----END PUBLIC KEY-----
""",
        )
    }
}
