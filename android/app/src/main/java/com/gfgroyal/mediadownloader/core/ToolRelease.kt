package com.gfgroyal.mediadownloader.core

/*
 * Checking a yt-dlp release before it replaces the copy the app runs (`gfgmd/core/tool_install.py`):
 * the release's SHA2-256SUMS names the hash the downloaded file must have, and the redirect GitHub
 * answers with names the release's tag. The phone runs yt-dlp's plain "yt-dlp" file (a Python zip app)
 * with the Python youtubedl-android ships.
 */

const val YTDLP_STABLE = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/"
const val YTDLP_NIGHTLY = "https://github.com/yt-dlp/yt-dlp-nightly-builds/releases/latest/download/"
const val YTDLP_ASSET = "yt-dlp"
const val YTDLP_CHECKSUMS = "SHA2-256SUMS"
/** Hosts a yt-dlp download may come from or be redirected to. */
val TOOL_HOSTS = setOf(
    "github.com", "api.github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com", "codeload.github.com",
)
const val MAX_TOOL_BYTES = 64L * 1024 * 1024
const val MAX_CHECKSUM_BYTES = 256 * 1024

private val HEX64 = Regex("\\b([0-9a-fA-F]{64})\\b")
private val TAG = Regex("/releases/download/([^/]+)/")

/** `<sha256>  <name>` lines (sha256sum format, optional "*" binary marker) as name -> hash. */
fun parseChecksums(text: String): Map<String, String> {
    val sums = linkedMapOf<String, String>()
    for (line in text.lines()) {
        val parts = line.trim().split(Regex("\\s+"))
        if (parts.size >= 2 && HEX64.matches(parts[0])) sums[parts.last().trimStart('*')] = parts[0].lowercase()
    }
    return sums
}

/** The release tag in a resolved download URL, or "". */
fun releaseTag(finalUrl: String): String = TAG.find(finalUrl)?.groupValues?.get(1).orEmpty()

/** True for an https link on a host a tool may come from. */
fun allowedToolUrl(url: String): Boolean {
    val parts = urlSplit(url)
    return parts.scheme == "https" && parts.hostname in TOOL_HOSTS
}
