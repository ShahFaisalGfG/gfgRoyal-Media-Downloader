package com.gfgroyal.mediadownloader.core

import java.security.MessageDigest

/**
 * What a link points to, and the stable key its download archive is named after (`gfgmd/core/sources.py`).
 * [kind] is "playlist", "video", "short", "channel", "post", "profile", or "generic"; [videoId] is the
 * video a YouTube playlist link was opened on ("watch?v=VIDEO&list=..."), so the app can ask which is meant.
 */
data class Source(
    val kind: String,
    val sourceId: String,
    val site: String = "youtube",
    val tab: String = "",
    val videoId: String = "",
) {
    /** The archive file's name stem, matching the desktop app (and the original script for YouTube). */
    val archiveKey: String
        get() = when (kind) {
            "video" -> "single-videos"
            "short" -> if (site == "youtube") "shorts" else "$site-shorts"
            "post" -> "$site-posts"
            else -> sha256Hex(sourceId).take(16).let { if (kind == "playlist") it else "$kind-$it" }
        }

    /** True when the link can hold many videos: a playlist, channel, profile, post, or unknown page. */
    val isCollection: Boolean get() = kind in COLLECTIONS

    override fun equals(other: Any?): Boolean =
        other is Source && kind == other.kind && sourceId == other.sourceId && site == other.site && tab == other.tab

    override fun hashCode(): Int = listOf(kind, sourceId, site, tab).hashCode()
}

private val VIDEO_ID = Regex("^[A-Za-z0-9_-]{11}$")
val YOUTUBE_HOSTS = setOf("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com")
private val SHORT_HOSTS = setOf("youtu.be", "www.youtu.be")
val CHANNEL_TABS = linkedMapOf("videos" to "Videos", "shorts" to "Shorts", "streams" to "Live")
const val MAX_URL_LENGTH = 4096
private val CONTROL = Regex("[\\x00-\\x20\\x7f]")
private val TRACKING = listOf("fbclid", "gclid", "igshid")
private val COLLECTIONS = setOf("playlist", "channel", "post", "profile", "generic")
private const val BROKEN_PLAYLIST = "This YouTube playlist link looks broken. Copy the playlist's link again."
private const val BROKEN_VIDEO = "This YouTube link looks incomplete. Copy the video's link again."
private val BARE_LINK = Regex("^[a-z0-9-]+(?:\\.[a-z0-9-]+)+/\\S", RegexOption.IGNORE_CASE)
private val MEDIA_FILE = Regex("\\.(?:mp4|m4v|mkv|webm|mov|mp3|m4a|aac|opus|ogg|flac|wav|m3u8|mpd)$", RegexOption.IGNORE_CASE)
private val IMAGE_FILE = Regex("\\.(?:jpe?g|png|gif|webp|avif|bmp|tiff?)$", RegexOption.IGNORE_CASE)
private val SPOTIFY = Regex(
    "^/(?:intl-[a-z]{2}(?:-[a-z]{2,4})?/)?(?:embed/)?(track|album|playlist)/([A-Za-z0-9]{22})(?:/|$)",
    RegexOption.IGNORE_CASE,
)
private val LINK_IN_TEXT = Regex("https?://\\S+", RegexOption.IGNORE_CASE)

internal fun sha256Hex(text: String): String =
    MessageDigest.getInstance("SHA-256").digest(text.toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }

/** The text with "https://" in front when it is a site's address and path typed without it. */
fun asLink(text: String): String {
    val trimmed = text.trim()
    return if (BARE_LINK.containsMatchIn(trimmed)) "https://$trimmed" else trimmed
}

/**
 * The first link in shared or pasted text ("Watch this! https://youtu.be/x"), or the text itself made a
 * link when it is one typed without "https://"; "" when there is none. Apps share a title with the link.
 */
fun findLink(text: String): String {
    LINK_IN_TEXT.find(text)?.let { return it.value.trimEnd('.', ',', ')', ']', '"', '\'') }
    val bare = asLink(text)
    return if (bare.startsWith("https://")) bare else ""
}

// Typed without "https://": a server's name ("site.com", "site.com/video"), and one on the local network,
// which rarely has a certificate ("localhost:8000", "192.168.1.5/film").
private val SERVER = Regex("^(?:[a-z0-9-]+\\.)+[a-z][a-z0-9-]*\\.?(?::\\d+)?(?:[/?#]\\S*)?$", RegexOption.IGNORE_CASE)
private val LOCAL_SERVER = Regex("^(?:localhost|\\d{1,3}(?:\\.\\d{1,3}){3})(?::\\d+)?(?:[/?#]\\S*)?$", RegexOption.IGNORE_CASE)
private val SCHEME = Regex("^[a-z][a-z0-9+.-]*:", RegexOption.IGNORE_CASE)

/** The Browser's search engines, and where each searches: %s stands for the words. */
val SEARCH_OPTIONS = listOf("google" to "Google", "bing" to "Bing", "duckduckgo" to "DuckDuckGo", "brave" to "Brave",
    "startpage" to "Startpage", "ecosia" to "Ecosia", CUSTOM to "Custom")
const val DEFAULT_SEARCH = "duckduckgo"
private val SEARCH_PAGES = mapOf(
    "google" to "https://www.google.com/search?q=%s",
    "bing" to "https://www.bing.com/search?q=%s",
    "duckduckgo" to "https://duckduckgo.com/?q=%s",
    "brave" to "https://search.brave.com/search?q=%s",
    "startpage" to "https://www.startpage.com/sp/search?query=%s",
    "ecosia" to "https://www.ecosia.org/search?q=%s",
)
val SEARCH_PAGE = SEARCH_PAGES.getValue(DEFAULT_SEARCH)

/** A custom search engine's address without surrounding spaces, or throw IllegalArgumentException when it can't be one. */
fun checkSearch(typed: String): String {
    val address = typed.trim()
    require("%s" in address && webAddress(address) == address && "%s" !in address.substringAfter("://").substringBefore('/').substringBefore('?')) {
        "Type the search page's address with %s for the words, such as https://site.example/?q=%s."
    }
    return address
}

/** Where a choice in Settings searches, as an address with %s for the words. */
fun searchPage(code: String, custom: String): String =
    if (code == CUSTOM) runCatching { checkSearch(custom) }.getOrDefault(SEARCH_PAGE) else SEARCH_PAGES[code] ?: SEARCH_PAGE

/** The web page's address that was typed, made whole; "" when it is none. */
fun webAddress(typed: String): String {
    val text = typed.trim()
    return when {
        LOCAL_SERVER.containsMatchIn(text) -> "http://$text"
        SERVER.containsMatchIn(text) -> "https://$text"
        text.startsWith("https://", ignoreCase = true) || text.startsWith("http://", ignoreCase = true) ->
            runCatching { checkUrl(text) }.getOrDefault("")
        else -> ""
    }
}

/**
 * An address as the bar shows it while nobody types: "m.site.test" for "https://m.site.test/". One that isn't
 * encrypted keeps its "http://".
 */
fun shownAddress(address: String): String {
    if (!address.startsWith("https://")) return address
    val rest = address.removePrefix("https://").removePrefix("www.")
    return if (rest.substringAfter('/', "").isEmpty()) rest.substringBefore('/') else rest
}

/**
 * The page an address bar opens for what was typed: the address, or a web search for words. "" for nothing,
 * and for addresses that aren't web pages ("file:", "javascript:").
 */
fun browseAddress(typed: String, search: String = SEARCH_PAGE): String {
    val text = typed.trim()
    return webAddress(text).ifEmpty { if (text.isEmpty() || SCHEME.containsMatchIn(text)) "" else search.replace("%s", quotePlus(text)) }
}

/** The link without surrounding spaces, or throw IllegalArgumentException when it can't be a web link. */
fun checkUrl(url: String): String {
    val trimmed = url.trim()
    require(trimmed.isNotEmpty()) { "Paste a link to a video, playlist, or channel." }
    require(trimmed.length <= MAX_URL_LENGTH) { "This link is too long. Copy it again from your browser." }
    require(!CONTROL.containsMatchIn(trimmed)) { "The link has spaces or hidden characters in it. Copy it again." }
    val parts = urlSplit(trimmed)
    require(parts.scheme in setOf("http", "https") && parts.hostname.isNotEmpty()) {
        "Paste a link that starts with https:// (copy it from your browser's address bar)."
    }
    return trimmed
}

/** Classify a link; YouTube links are checked strictly, other sites are left to yt-dlp. */
fun sourceFromUrl(url: String): Source {
    val checked = checkUrl(url)
    val parts = urlSplit(checked)
    val host = parts.hostname
    if (host in YOUTUBE_HOSTS || host in SHORT_HOSTS) return youtubeSource(parts.path, parts.query, host)
    val site = resolveSite(host)
    if (site.key == "youtube") return youtubeSource(parts.path, parts.query, "www.youtube.com")
    if (site.key == "spotify") return spotifySource(parts.path, host)
    val link = cleanUrl(checked, site)
    val kind = site.linkKind(host, parts.path.ifEmpty { "/" })
    if (kind in setOf("short", "post", "profile")) return Source(kind, link, site.key)
    return Source("generic", link, site.key)
}

/** True for a direct link to a picture file ("https://.../photo.jpg"). */
fun isImageLink(url: String): Boolean = IMAGE_FILE.containsMatchIn(urlSplit(url.trim()).path)

/** True for a link worth offering to download: a known media site, or a direct media file. */
fun likelyMedia(url: String): Boolean {
    val source = runCatching { sourceFromUrl(url) }.getOrNull() ?: return false
    return siteByKey(source.site) != null || MEDIA_FILE.containsMatchIn(urlSplit(url).path) || isImageLink(url)
}

/** The link without its #fragment and share-tracking parameters, so one video has one link. */
fun cleanUrl(url: String, site: Site? = null): String {
    val parts = urlSplit(url.trim())
    val known = site ?: resolveSite(parts.hostname)
    val drop = TRACKING.toSet() + known.tracking
    val query = parseQsl(parts.query).filter { (key, _) -> key !in drop && !key.startsWith("utm_") }
    return parts.copy(query = urlEncode(query), fragment = "").unsplit()
}

private fun spotifySource(path: String, host: String): Source {
    val match = SPOTIFY.find(path)
    if (match == null) {
        require(host != "spotify.link") {
            "Open this Spotify share link in your browser, then copy the open.spotify.com address it shows."
        }
        throw IllegalArgumentException("Only Spotify playlists, albums, and songs can be downloaded. Copy a link to one of them.")
    }
    val kind = match.groupValues[1].lowercase()
    val itemId = match.groupValues[2]
    return Source(if (kind == "track") "video" else "playlist", "https://open.spotify.com/$kind/$itemId", "spotify")
}

private fun youtubeSource(path: String, queryText: String, host: String): Source {
    val query = parseQs(queryText)
    val parts = path.split("/").filter { it.isNotEmpty() }
    query["list"]?.let { playlistIds ->
        val videoId = listedVideo(parts, query, host)
        if (playlistIds.size != 1 || playlistIds[0].isEmpty()) {
            // A video link that picked up a broken list= is still that video.
            if (videoId.isNotEmpty()) return Source("video", videoId)
            throw IllegalArgumentException(BROKEN_PLAYLIST)
        }
        return Source("playlist", playlistIds[0], videoId = videoId)
    }
    if (host in SHORT_HOSTS) {
        require(parts.size == 1) { BROKEN_VIDEO }
        return video(parts[0], "video")
    }
    if (parts == listOf("watch")) {
        val ids = query["v"].orEmpty()
        return video(if (ids.size == 1) ids[0] else "", "video")
    }
    if (parts.size == 2 && parts[0] in setOf("shorts", "live", "embed", "v")) {
        return video(parts[1], if (parts[0] == "shorts") "short" else "video")
    }
    require(parts != listOf("playlist")) { BROKEN_PLAYLIST }
    // A signed-in account's own playlists; each one downloads into its own folder.
    if (parts == listOf("feed", "playlists")) return Source("playlist", "feed-playlists")
    return channel(parts)
        ?: throw IllegalArgumentException("This YouTube link isn't a video, Short, playlist, or channel. Copy the link of one of those.")
}

private fun listedVideo(parts: List<String>, query: Map<String, List<String>>, host: String): String {
    val candidates = when {
        host in SHORT_HOSTS -> if (parts.size == 1) parts else emptyList()
        parts == listOf("watch") -> query["v"].orEmpty()
        else -> emptyList()
    }
    return if (candidates.size == 1 && VIDEO_ID.matches(candidates[0])) candidates[0] else ""
}

/** The video a playlist link was opened on, as a source of its own. */
fun singleVideo(source: Source): Source {
    require(source.videoId.isNotEmpty()) { "This link isn't a video in a playlist." }
    return Source("video", source.videoId, source.site)
}

/** What a link is read as first: a video opened inside a playlist as that video alone, any other as it is. */
fun readFirst(source: Source): Source = if (source.videoId.isEmpty()) source else singleVideo(source)

/** How many of a YouTube mix's videos are read and downloaded: YouTube goes on making more without end. */
const val MIX_LIMIT = 50

/** True for a mix YouTube makes up from a video or song; "RDCLAK" lists are YouTube Music's own, which end. */
fun isMix(source: Source): Boolean = source.site == "youtube" && source.kind == "playlist" &&
    source.sourceId.startsWith("RD") && !source.sourceId.startsWith("RDCLAK")

/** The link to the video a playlist link was opened on, on the same YouTube site, without the playlist. */
fun videoLink(source: Source, url: String): String {
    val host = urlSplit(url.trim()).hostname.takeIf { it in YOUTUBE_HOSTS } ?: "www.youtube.com"
    return "https://$host/watch?v=${singleVideo(source).sourceId}"
}

/** The playlist page a YouTube playlist link (or a video opened inside one) belongs to. */
fun playlistLink(source: Source): String {
    require(source.kind == "playlist" && source.site == "youtube") { "This link isn't a YouTube playlist." }
    return "https://www.youtube.com/playlist?${urlEncode(listOf("list" to source.sourceId))}"
}

private fun video(videoId: String, kind: String): Source {
    require(VIDEO_ID.matches(videoId)) { BROKEN_VIDEO }
    return Source(kind, videoId)
}

private fun channel(parts: List<String>): Source? {
    if (parts.isEmpty()) return null
    val (name, rest) = when {
        parts[0].startsWith("@") && parts[0].length > 1 -> parts[0] to parts.drop(1)
        parts[0] in setOf("channel", "c", "user") && parts.size >= 2 -> "${parts[0]}/${parts[1]}" to parts.drop(2)
        else -> return null
    }
    if (rest.isEmpty()) return Source("channel", name)
    if (rest.size == 1 && rest[0] in CHANNEL_TABS) return Source("channel", "$name/${rest[0]}", tab = rest[0])
    return null
}

/** The link yt-dlp is given: YouTube links as typed (without tracking), which keeps playlist positions. */
fun canonicalUrl(source: Source, original: String): String = when {
    source.kind == "channel" -> "https://www.youtube.com/${source.sourceId}"
    source.site == "youtube" -> cleanUrl(original, resolveSite("youtube.com"))
    else -> source.sourceId
}

// Music sites whose links are songs: "Auto" saves them as audio.
private val MUSIC_SITES = setOf("spotify", "soundcloud")
private val MUSIC_HOSTS = listOf(
    "music.youtube.com", "bandcamp.com", "mixcloud.com", "audiomack.com", "deezer.com", "tidal.com",
    "jiosaavn.com", "gaana.com", "music.apple.com",
)

/** "audio" for a music link (YouTube Music, Spotify, SoundCloud, Bandcamp, ...), else "video": Save as Auto. */
fun autoKind(url: String): String {
    val source = runCatching { sourceFromUrl(url) }.getOrNull() ?: return "video"
    if (source.site in MUSIC_SITES) return "audio"
    val host = urlSplit(url.trim()).hostname
    return if (MUSIC_HOSTS.any { host == it || host.endsWith(".$it") }) "audio" else "video"
}
