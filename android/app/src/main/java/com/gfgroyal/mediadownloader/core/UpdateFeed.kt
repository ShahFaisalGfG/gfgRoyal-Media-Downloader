package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull

/*
 * Finds a newer Android release (`gfgmd/services/update_feed.py`, ported). Android releases are tagged
 * "android-vX.Y.Z" and published with --latest=false, so the desktop's update.json and "latest release"
 * stay untouched; each carries update-android.json and update-android.json.sig. The app finds the newest
 * such tag through GitHub's release list, then trusts nothing in the manifest until its signature checks
 * out against a key built into the app (the desktop's release keys).
 */

const val SCHEMA = 1
const val ANDROID_APP = "gfgRoyal Media Downloader for Android"
const val MANIFEST_NAME = "update-android.json"
const val SIGNATURE_NAME = "update-android.json.sig"
const val TAG_PREFIX = "android-v"
const val CHECK_TIMEOUT_MS = 10_000
const val MAX_MANIFEST_BYTES = 64 * 1024
const val MAX_SIGNATURE_BYTES = 1024
const val MAX_RELEASE_LIST_BYTES = 2 * 1024 * 1024
private val VERSION = Regex("(0|[1-9]\\d{0,4})\\.(0|[1-9]\\d{0,4})\\.(0|[1-9]\\d{0,4})")
private val FILE_NAME = Regex("[A-Za-z0-9][A-Za-z0-9._-]{0,199}")
private val SHA256 = Regex("[0-9a-f]{64}")
// One APK per processor type ("arm64-v8a"), or "universal".
private val KINDS = setOf("apk")
private val EDITION = Regex("[a-z0-9_-]{0,32}")

/** The update information could not be fetched or trusted; the message suits a log line. */
open class FeedError(message: String) : Exception(message)

/** The update information couldn't be downloaded: no connection, a server error, or a refused address. */
class FeedUnreachable(message: String) : FeedError(message)

/**
 * Where the app looks for updates and how it proves them genuine. [baseUrl] is the repository page
 * (https://github.com/<owner>/<repo>) and [apiUrl] its release list; a local staging build can point
 * both at http://127.0.0.1:<port> with its own test key ([allowLocalHttp]).
 */
data class UpdateSource(
    val version: String,
    val baseUrl: String,
    val apiUrl: String,
    val publicKeys: List<String>,
    val allowLocalHttp: Boolean = false,
    val app: String = ANDROID_APP,
) {
    fun fileUrl(tag: String, name: String) = "$baseUrl/releases/download/$tag/$name"
    fun releaseUrl(tag: String) = "$baseUrl/releases/tag/$tag"
    val userAgent: String get() = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
}

data class UpdateFile(val name: String, val size: Long, val sha256: String)

/** What one kind of install downloads: the APK for a processor type ([edition]) or the universal one. */
data class UpdatePackage(val kind: String, val edition: String, val runtimeId: String, val files: List<UpdateFile>) {
    val size: Long get() = files.sumOf { it.size }
}

/** A signed update manifest, with the bytes it was verified from. */
data class Release(
    val app: String, val version: String, val tag: String, val notesUrl: String, val packages: List<UpdatePackage>,
    val manifest: ByteArray = ByteArray(0), val signature: ByteArray = ByteArray(0),
) {
    override fun equals(other: Any?): Boolean = other is Release && app == other.app && version == other.version &&
        tag == other.tag && notesUrl == other.notesUrl && packages == other.packages

    override fun hashCode(): Int = listOf(app, version, tag, notesUrl, packages).hashCode()
}

/** Checks a signature (the .sig text) over data against PEM keys; [verifySignature] outside tests. */
typealias Verifier = (ByteArray, String, List<String>) -> Boolean

/** Reads a URL: the body (at most `limit` + 1 bytes), null for a 404; throws FeedUnreachable otherwise. */
fun interface Opener {
    fun read(source: UpdateSource, url: String, limit: Int): ByteArray?
}

/** (major, minor, patch) of "X.Y.Z"; anything else throws IllegalArgumentException. */
fun parseVersion(text: String): Triple<Int, Int, Int> {
    val match = VERSION.matchEntire(text) ?: throw IllegalArgumentException("not a version: '$text'")
    val (major, minor, patch) = match.destructured
    return Triple(major.toInt(), minor.toInt(), patch.toInt())
}

/** True when version [candidate] comes after [current]. */
fun isNewer(candidate: String, current: String): Boolean {
    val pairs = parseVersion(candidate).toList().zip(parseVersion(current).toList())
    return pairs.firstOrNull { (new, old) -> new != old }?.let { (new, old) -> new > old } ?: false
}

/** Only HTTPS, or plain HTTP to 127.0.0.1 for a staging build, may be used. */
fun checkFeedUrl(source: UpdateSource, url: String) {
    val parts = urlSplit(url)
    if (parts.scheme == "https" && parts.hostname.isNotEmpty()) return
    if (source.allowLocalHttp && parts.scheme == "http" && parts.hostname == "127.0.0.1") return
    throw FeedUnreachable("refused to open $url: updates are only fetched over HTTPS")
}

/**
 * The newest "android-vX.Y.Z" tag in GitHub's release list (drafts and pre-releases left out), or null
 * when there is none. The list is only a pointer: the manifest's signature decides what is trusted.
 */
fun newestAndroidTag(releases: JsonElement): String? =
    (releases as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }
        .filter { (it["draft"] as? JsonPrimitive)?.booleanOrNull != true && (it["prerelease"] as? JsonPrimitive)?.booleanOrNull != true }
        .mapNotNull { release ->
            val tag = release["tag_name"].text()
            val version = tag.removePrefix(TAG_PREFIX).takeIf { tag.startsWith(TAG_PREFIX) }
            version?.takeIf { runCatching { parseVersion(it) }.isSuccess }?.let { it to tag }
        }
        .reduceOrNull { best, next -> if (isNewer(next.first, best.first)) next else best }?.second

/**
 * The newest signed release, or null when the repository publishes no Android update information.
 * Throws FeedError when the manifest or its signature can't be fetched, doesn't verify, or doesn't
 * describe this app.
 */
fun fetchRelease(source: UpdateSource, opener: Opener, verify: Verifier = ::verifySignature): Release? {
    val list = read(source, source.apiUrl, MAX_RELEASE_LIST_BYTES, opener, missingOk = true) ?: return null
    val listed = runCatching { STRICT_JSON.parseToJsonElement(list.toString(Charsets.UTF_8)) }
        .getOrElse { throw FeedError("the release list is not valid JSON: ${it.message}") }
    val tag = newestAndroidTag(listed) ?: return null
    val data = read(source, source.fileUrl(tag, MANIFEST_NAME), MAX_MANIFEST_BYTES, opener, missingOk = true) ?: return null
    val signature = read(source, source.fileUrl(tag, SIGNATURE_NAME), MAX_SIGNATURE_BYTES, opener) ?: ByteArray(0)
    val release = verifyRelease(source, data, signature, verify)
    if (release.tag != tag) throw FeedError("the update information in $tag describes ${release.tag}")
    return release
}

/** The release in [data] once [signature] proves the publisher signed it; throws FeedError otherwise. */
fun verifyRelease(source: UpdateSource, data: ByteArray, signature: ByteArray, verify: Verifier = ::verifySignature): Release {
    if (signature.isEmpty() || source.publicKeys.isEmpty()) throw FeedError("the update can't be verified: no signature or no signing key")
    val trusted = try {
        verify(data, signature.toString(Charsets.US_ASCII), source.publicKeys)
    } catch (error: SignatureError) {
        throw FeedError("the update signature can't be checked: ${error.message}")
    }
    if (!trusted) throw FeedError("the update information is not signed by the publisher")
    return parseManifest(data, source.app).copy(manifest = data, signature = signature)
}

/** Validate a verified update-android.json; anything unexpected throws FeedError. */
fun parseManifest(data: ByteArray, app: String): Release {
    val raw = runCatching { STRICT_JSON.parseToJsonElement(Charsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(data)).toString()) }
        .getOrElse { throw FeedError("the update information is not valid JSON: ${it.message}") }
    if (raw !is JsonObject || raw["schema"].integer() != SCHEMA.toLong()) throw FeedError("the update information has an unknown format")
    if (raw["app"].text() != app) throw FeedError("the update information is for '${raw["app"].text()}', not $app")
    val version = text(raw, "version")
    try {
        parseVersion(version)
    } catch (error: IllegalArgumentException) {
        throw FeedError(error.message.orEmpty())
    }
    val tag = text(raw, "tag")
    if (tag != "$TAG_PREFIX$version") throw FeedError("the release tag '$tag' doesn't match version $version")
    val notesUrl = text(raw, "notes_url")
    if (!notesUrl.startsWith("https://")) throw FeedError("the release notes address is not https")
    val packages = raw["packages"] as? JsonArray ?: throw FeedError("the update information lists no packages")
    return Release(app, version, tag, notesUrl, packages.map(::parsePackage))
}

/** The package for this install: the APK for [edition] (a processor type), or null. */
fun pickPackage(release: Release, kind: String, edition: String = ""): UpdatePackage? =
    release.packages.firstOrNull { it.kind == kind && it.edition == edition }

private fun parsePackage(raw: JsonElement): UpdatePackage {
    if (raw !is JsonObject) throw FeedError("a package entry is not an object")
    val kind = text(raw, "kind")
    if (kind !in KINDS) throw FeedError("unknown package kind '$kind'")
    val edition = raw["edition"] ?: JsonPrimitive("")
    val runtimeId = raw["runtime_id"] ?: JsonPrimitive("")
    if (edition !is JsonPrimitive || !edition.isString || !EDITION.matches(edition.content)) throw FeedError("unusable edition $edition")
    if (runtimeId !is JsonPrimitive || !runtimeId.isString || (runtimeId.content.isNotEmpty() && !SHA256.matches(runtimeId.content))) {
        throw FeedError("unusable runtime id $runtimeId")
    }
    val files = raw["files"] as? JsonArray
    if (files.isNullOrEmpty()) throw FeedError("the $kind package lists no files")
    return UpdatePackage(kind, edition.content, runtimeId.content, files.map(::parseFile))
}

private fun parseFile(raw: JsonElement): UpdateFile {
    if (raw !is JsonObject) throw FeedError("a file entry is not an object")
    val name = (raw["name"] as? JsonPrimitive)?.takeIf { it.isString }?.content
    if (name == null || !FILE_NAME.matches(name) || ".." in name) throw FeedError("unsafe file name ${raw["name"]}")
    val size = raw["size"].integer()
    if (size == null || size <= 0) throw FeedError("unusable size for $name")
    val digest = (raw["sha256"] as? JsonPrimitive)?.takeIf { it.isString }?.content
    if (digest == null || !SHA256.matches(digest)) throw FeedError("unusable SHA-256 for $name")
    return UpdateFile(name, size, digest)
}

private fun text(raw: JsonObject, key: String): String {
    val value = raw[key] as? JsonPrimitive
    if (value == null || !value.isString || value.content.isEmpty()) throw FeedError("the update information has no $key")
    return value.content
}

private fun read(source: UpdateSource, url: String, limit: Int, opener: Opener, missingOk: Boolean = false): ByteArray? {
    checkFeedUrl(source, url)
    val data = opener.read(source, url, limit)
    if (data == null) {
        if (missingOk) return null
        throw FeedUnreachable("$url answered HTTP 404")
    }
    if (data.size > limit) throw FeedError("$url is larger than $limit bytes")
    return data
}
