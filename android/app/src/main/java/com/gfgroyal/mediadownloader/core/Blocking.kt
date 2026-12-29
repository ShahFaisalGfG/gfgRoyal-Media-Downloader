package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import java.security.MessageDigest

/*
 * The Browser's ad and tracker blocking, as far as it needs no phone: which lists it uses, where they come
 * from and how they are checked, and what a page's request counts as. The desktop runs uBlock Origin Lite and
 * Ghostery themselves (`gfgmd/core/blockers.py`); WebView can't, so an engine of the app reads uBlock Origin's
 * lists and scripts and Ghostery's list of trackers.
 */

/** One of uBlock Origin's lists: its [name] on the phone, its place among the newest lists, and in a release. */
data class FilterList(val name: String, val path: String, val released: String)

/** The lists uBlock Origin uses by default. Those named `ublock-` are its own, whose scripts the engine trusts. */
val FILTER_LISTS = listOf("filters", "badware", "privacy", "quick-fixes", "unbreak").map {
    FilterList("ublock-$it.txt", "filters/$it.min.txt", "assets/ublock/$it.min.txt")
} + listOf("easylist", "easyprivacy").map {
    FilterList("$it.txt", "thirdparties/$it.txt", "assets/thirdparties/easylist/$it.txt")
}
const val TRACKER_LIST = "ghostery.txt"

private const val LISTS = "uBlockOrigin/uAssetsCDN"
const val NEWEST_LISTS = "https://api.github.com/repos/$LISTS/branches/main"
fun listsAt(commit: String): String = "https://api.github.com/repos/$LISTS/git/trees/$commit?recursive=1"
fun listAddress(commit: String, path: String): String = "https://raw.githubusercontent.com/$LISTS/$commit/$path"

/** A file of a project's newest finished release on GitHub. */
data class ReleaseFile(val tag: String, val address: String, val sha256: String)

/** A project on GitHub whose newest release the blocking uses. */
class ReleaseSource(private val repository: String, private val file: (tag: String) -> String) {
    val api: String get() = "https://api.github.com/repos/$repository/releases/latest"
    /** Redirects to the release, for when GitHub's API has had enough of this address, which a phone shares with many. */
    val page: String get() = "https://github.com/$repository/releases/latest"
    fun files(tag: String): String = "https://github.com/$repository/releases/expanded_assets/$tag"

    /** The file in what the API says. Throws IllegalArgumentException when it isn't there with its checksum. */
    fun fromApi(release: JsonElement): ReleaseFile {
        val tag = (release as? JsonObject)?.get("tag_name").text()
        val asset = ((release as? JsonObject)?.get("assets") as? JsonArray).orEmpty().firstOrNull { (it as? JsonObject)?.get("name").text() == file(tag) }
        return found(tag, (asset as? JsonObject)?.get("digest").text().removePrefix("sha256:"))
    }

    /** The same from the page that lists the release's files: each name there is followed by its checksum. */
    fun fromPage(tag: String, html: String): ReleaseFile {
        val after = html.substringAfter("/$tag/${file(tag)}\"", "").substringBefore("/releases/download/")
        return found(tag, SHA256.find(after)?.groupValues?.get(1).orEmpty())
    }

    private fun found(tag: String, sha256: String): ReleaseFile {
        require(TAG.matches(tag) && HASH.matches(sha256)) { "$repository's release has no ${file(tag)} with a checksum" }
        return ReleaseFile(tag, "https://github.com/$repository/releases/download/$tag/${file(tag)}", sha256)
    }

    private companion object {
        val TAG = Regex("[0-9A-Za-z._-]+")
        val HASH = Regex("[0-9a-f]{64}")
        val SHA256 = Regex("sha256:([0-9a-f]{64})")
    }
}

val UBLOCK = ReleaseSource("gorhill/uBlock") { "uBlock0_$it.chromium.zip" }
val TRACKERS = ReleaseSource("ghostery/trackerdb") { "trackerdb.txt" }

/** Whether the blocking may fetch from [url]: GitHub's own servers, over HTTPS. */
fun allowedListUrl(url: String): Boolean =
    allowedToolUrl(url) || urlSplit(url).let { it.scheme == "https" && it.hostname == "raw.githubusercontent.com" }

/** The commit of the newest lists, or "" when that isn't what [branch] tells. */
fun newestCommit(branch: JsonElement): String =
    ((branch as? JsonObject)?.get("commit") as? JsonObject)?.get("sha").text().takeIf { SHA1.matches(it) }.orEmpty()

/** The checksum GitHub has for each of [FILTER_LISTS], by the list's name. Throws SerializationException when one is missing. */
fun listChecksums(tree: JsonElement): Map<String, String> {
    val files = ((tree as? JsonObject)?.get("tree") as? JsonArray).orEmpty().filterIsInstance<JsonObject>().associate { it["path"].text() to it["sha"].text() }
    return FILTER_LISTS.associate { list ->
        list.name to (files[list.path]?.takeIf { SHA1.matches(it) } ?: throw SerializationException("${list.path} isn't among the lists"))
    }
}

private val SHA1 = Regex("[0-9a-f]{40}")

/** A file's checksum as Git and GitHub count it. */
fun gitChecksum(content: ByteArray): String = MessageDigest.getInstance("SHA-1").run {
    update("blob ${content.size}\u0000".toByteArray())
    digest(content).joinToString("") { "%02x".format(it) }
}

// What Ghostery itself blocks by default. Its list knows hosting services, payment pages, and logins too.
private val TRACKING = setOf("advertising", "site_analytics", "pornvertising")
private val TRACKER_KIND = Regex("trackerdb_category:([a-z_]+) trackerdb_filter")

/**
 * The rules of Ghostery's list that are about advertising and analytics, for other sites' pages only. Its
 * "trackerdb_domain" lines aren't rules: they say what a company owns, such as all of google.com.
 */
fun trackerRules(list: String): String = buildString {
    var tracking = false
    for (line in list.lineSequence()) {
        if (line.startsWith("!")) {
            tracking = TRACKER_KIND.find(line)?.groupValues?.get(1) in TRACKING
        } else if (tracking && line.isNotBlank()) {
            append(line)
            if ('$' !in line) append("\$third-party")
            append('\n')
        }
    }
}

/** What a request may be for, in the words of the filter lists: WebView doesn't tell, and some leave a doubt. */
fun requestKinds(accept: String, path: String, method: String): List<String> {
    val ending = path.substringAfterLast('/').substringAfterLast('.', "").lowercase()
    return when {
        "text/html" in accept -> listOf("subdocument")
        accept.startsWith("text/css") || ending == "css" -> listOf("stylesheet")
        accept.startsWith("image/") || ending in PICTURE_ENDINGS -> listOf("image")
        ending == "js" || ending == "mjs" -> listOf("script")
        ending in MEDIA_ENDINGS -> listOf("media")
        ending in FONT_ENDINGS -> listOf("font")
        // Perhaps a "ping", but the lists stop those to every other site, and a video may be asked for this way too.
        method != "GET" -> listOf("xmlhttprequest")
        else -> listOf("script", "xmlhttprequest")
    }
}

private val PICTURE_ENDINGS = setOf("png", "jpg", "jpeg", "gif", "webp", "avif", "svg", "ico")
private val MEDIA_ENDINGS = setOf("mp4", "webm", "m4a", "mp3", "ogg")
private val FONT_ENDINGS = setOf("woff", "woff2", "ttf", "otf")

/** Whether [site] is one of the [allowed] ones, or a part of it. */
fun allowsSite(allowed: Collection<String>, site: String): Boolean = allowed.any { site == it || site.endsWith(".$it") }

/** The allowed sites once [site] is let through, or blocked again. */
fun allowing(allowed: List<String>, site: String, on: Boolean): List<String> {
    val others = allowed.filter { site != it && !site.endsWith(".$it") }
    return if (on && site.isNotEmpty()) others + site else others
}
