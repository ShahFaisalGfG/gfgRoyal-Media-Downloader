package com.gfgroyal.mediadownloader.core

/**
 * What the app knows about one site (`gfgmd/core/sites.py`): its hosts, sign-in cookie domains, login
 * page, and which link paths are a short, a post, or a profile. Any site yt-dlp supports downloads;
 * a profile only adds what the app knows. [photos] and [galleryOnly] describe gallery-dl, which the
 * phone app doesn't ship, so a picture site's posts go to yt-dlp as they are.
 */
data class Site(
    val key: String,
    val label: String,
    val hosts: List<String>,
    val cookieDomains: List<String>,
    val loginUrl: String,
    val maxConcurrent: Int = 3,
    val authCookies: List<String> = emptyList(),
    val shorts: List<String> = emptyList(),
    val posts: List<String> = emptyList(),
    val profiles: List<String> = emptyList(),
    val shortHosts: List<String> = emptyList(),
    val postHosts: List<String> = emptyList(),
    val tracking: List<String> = emptyList(),
    val checkUrl: String = "",
    val library: List<Pair<String, String>> = emptyList(),
    val photos: Boolean = false,
    val galleryOnly: Boolean = false,
    val signsIn: Boolean = true,
) {
    /** "short", "post", "profile", or "" for a link on this site (patterns match from the path's start). */
    fun linkKind(host: String, path: String): String {
        val lower = host.lowercase()
        if (lower in shortHosts) return "short"
        if (lower in postHosts) return "post"
        for ((kind, patterns) in listOf("short" to shorts, "post" to posts, "profile" to profiles)) {
            // No (?U) flag: Android's regex engine refuses it, and its \w already matches every letter, as Python's does.
            if (patterns.any { Regex("^(?:$it)").containsMatchIn(path) }) return kind
        }
        return ""
    }
}

val SITES: List<Site> = listOf(
    Site("youtube", "YouTube", listOf("youtube.com", "youtu.be", "youtube-nocookie.com"),
        listOf(".youtube.com", ".google.com", "accounts.google.com"),
        "https://accounts.google.com/ServiceLogin?service=youtube&continue=https://www.youtube.com/",
        authCookies = listOf("SAPISID", "__Secure-3PSID", "__Secure-1PSID", "LOGIN_INFO", "SID"),
        tracking = listOf("si", "pp"), checkUrl = "https://www.youtube.com/playlist?list=WL",
        library = listOf("Watch later" to "https://www.youtube.com/playlist?list=WL",
            "Liked videos" to "https://www.youtube.com/playlist?list=LL",
            "Your playlists" to "https://www.youtube.com/feed/playlists")),
    Site("instagram", "Instagram", listOf("instagram.com"), listOf(".instagram.com"),
        "https://www.instagram.com/accounts/login/", 2, listOf("sessionid"),
        shorts = listOf("/(?:[\\w.]+/)?(?:reels?|tv)/[\\w-]+"),
        posts = listOf("/(?:[\\w.]+/)?p/[\\w-]+", "/stories/[\\w.]+"),
        tracking = listOf("igsh", "igshid", "img_index"), photos = true),
    Site("facebook", "Facebook", listOf("facebook.com", "fb.watch", "fb.com"), listOf(".facebook.com"),
        "https://www.facebook.com/login/", 2, listOf("c_user", "xs"),
        shorts = listOf("/reel/\\d+", "/share/r/\\w+"),
        posts = listOf("/watch/?$", "/[\\w.]+/videos/", "/videos/\\d+", "/video\\.php", "/share/v/\\w+",
            "/photo/?$", "/[\\w.]+/posts/"),
        postHosts = listOf("fb.watch"), tracking = listOf("mibextid", "rdid", "sfnsn"), photos = true),
    Site("x", "X (Twitter)", listOf("x.com", "twitter.com", "t.co"), listOf(".x.com", ".twitter.com"),
        "https://x.com/i/flow/login", 2, listOf("auth_token"),
        posts = listOf("/[\\w]+/status/\\d+", "/i/(?:web/)?status/\\d+"),
        postHosts = listOf("t.co"), tracking = listOf("s", "t", "ref_src", "ref_url"), photos = true),
    Site("tiktok", "TikTok", listOf("tiktok.com"), listOf(".tiktok.com"),
        "https://www.tiktok.com/login", 2, listOf("sessionid", "sid_tt"),
        shorts = listOf("/@[\\w.-]+/(?:video|photo)/\\d+", "/v/\\d+", "/t/\\w+"),
        profiles = listOf("/@[\\w.-]+/?$"),
        shortHosts = listOf("vm.tiktok.com", "vt.tiktok.com"),
        tracking = listOf("_r", "_t", "is_from_webapp", "sender_device", "sender_web_id", "share_app_id",
            "share_link_id", "web_id", "is_copy_url"), photos = true),
    Site("snapchat", "Snapchat", listOf("snapchat.com"), listOf(".snapchat.com"),
        "https://accounts.snapchat.com/accounts/v2/login", 2, shorts = listOf("/spotlight/[\\w-]+"),
        tracking = listOf("share_id", "locale")),
    Site("pinterest", "Pinterest", listOf("pinterest.com", "pin.it"), listOf(".pinterest.com"),
        "https://www.pinterest.com/login/", 2, listOf("_pinterest_sess"), posts = listOf("/pin/\\d+"),
        postHosts = listOf("pin.it"), photos = true),
    Site("vimeo", "Vimeo", listOf("vimeo.com"), listOf(".vimeo.com"), "https://vimeo.com/log_in",
        authCookies = listOf("vimeo")),
    Site("twitch", "Twitch", listOf("twitch.tv"), listOf(".twitch.tv"), "https://www.twitch.tv/login",
        authCookies = listOf("auth-token")),
    Site("reddit", "Reddit", listOf("reddit.com", "redd.it"), listOf(".reddit.com"), "https://www.reddit.com/login/",
        authCookies = listOf("reddit_session", "token_v2"),
        posts = listOf("/r/\\w+/comments/", "/comments/", "/r/\\w+/s/\\w+", "/gallery/\\w+"),
        postHosts = listOf("v.redd.it", "redd.it", "i.redd.it"), tracking = listOf("share_id", "ref", "ref_source"),
        photos = true),
    Site("dailymotion", "Dailymotion", listOf("dailymotion.com", "dai.ly"), listOf(".dailymotion.com"),
        "https://www.dailymotion.com/signin"),
    Site("soundcloud", "SoundCloud", listOf("soundcloud.com"), listOf(".soundcloud.com"), "https://soundcloud.com/signin"),
    Site("tumblr", "Tumblr", listOf("tumblr.com"), listOf(".tumblr.com"), "https://www.tumblr.com/login",
        posts = listOf("/post/\\d+", "/[\\w-]+/\\d{6,}"), photos = true),
    Site("bluesky", "Bluesky", listOf("bsky.app"), listOf(".bsky.app"), "https://bsky.app/",
        posts = listOf("/profile/[\\w.:-]+/post/\\w+"), photos = true),
    Site("spotify", "Spotify", listOf("spotify.com", "spotify.link"), listOf(".spotify.com"),
        "https://accounts.spotify.com/login", tracking = listOf("si", "context", "nd", "pi"), signsIn = false),
    Site("pixiv", "pixiv", listOf("pixiv.net"), listOf(".pixiv.net"), "https://accounts.pixiv.net/login", 2, listOf("PHPSESSID"),
        posts = listOf("/(?:\\w{2}/)?artworks/\\d+"), profiles = listOf("/(?:\\w{2}/)?users/\\d+"), galleryOnly = true),
    Site("deviantart", "DeviantArt", listOf("deviantart.com"), listOf(".deviantart.com"),
        "https://www.deviantart.com/users/login",
        posts = listOf("/[\\w-]+/art/"), profiles = listOf("/[\\w-]+/?$", "/[\\w-]+/gallery"), galleryOnly = true),
    Site("imgur", "Imgur", listOf("imgur.com"), listOf(".imgur.com"), "https://imgur.com/signin",
        posts = listOf("/(?:a|gallery|t/\\w+)/\\w+", "/\\w{5,8}(?:\\.\\w+)?/?$"), profiles = listOf("/user/[\\w-]+"),
        postHosts = listOf("i.imgur.com"), galleryOnly = true),
    Site("artstation", "ArtStation", listOf("artstation.com"), listOf(".artstation.com"),
        "https://www.artstation.com/users/sign_in",
        posts = listOf("/artwork/\\w+"), profiles = listOf("/[\\w-]+/?$"), galleryOnly = true),
    Site("flickr", "Flickr", listOf("flickr.com", "flic.kr"), listOf(".flickr.com"), "https://identity.flickr.com/login",
        posts = listOf("/photos/[\\w@-]+/\\d+", "/photos/[\\w@-]+/(?:albums|sets)/\\d+"),
        profiles = listOf("/photos/[\\w@-]+/?$"), postHosts = listOf("flic.kr"), galleryOnly = true),
)

private val BY_KEY = SITES.associateBy { it.key }

/** The profile whose hosts include `host` or a parent domain of it, if any. */
fun siteForHost(host: String): Site? {
    val bare = host.lowercase().trimEnd('.')
    return SITES.firstOrNull { site -> site.hosts.any { bare == it || bare.endsWith(".$it") } }
}

/** The profile with this key, if any. */
fun siteByKey(key: String): Site? = BY_KEY[key]

// Names of well-known sites the app keeps no profile for; any other site is named by its host.
private val NAMES = linkedMapOf(
    "bandcamp.com" to "Bandcamp", "bilibili.com" to "Bilibili", "b23.tv" to "Bilibili", "archive.org" to "Internet Archive",
    "streamable.com" to "Streamable", "odysee.com" to "Odysee", "rumble.com" to "Rumble", "kick.com" to "Kick",
    "mixcloud.com" to "Mixcloud", "audiomack.com" to "Audiomack",
    "bitchute.com" to "BitChute", "ted.com" to "TED", "nebula.tv" to "Nebula", "loom.com" to "Loom", "9gag.com" to "9GAG",
    "threads.net" to "Threads", "threads.com" to "Threads", "linkedin.com" to "LinkedIn", "vk.com" to "VK", "ok.ru" to "OK",
    "rutube.ru" to "RUTUBE", "nicovideo.jp" to "Niconico", "bbc.co.uk" to "BBC", "cnn.com" to "CNN",
    "nytimes.com" to "The New York Times", "dropbox.com" to "Dropbox", "drive.google.com" to "Google Drive",
    "patreon.com" to "Patreon", "deezer.com" to "Deezer", "tidal.com" to "TIDAL", "apple.com" to "Apple",
    "kakao.com" to "Kakao", "naver.com" to "NAVER", "weibo.com" to "Weibo", "douyin.com" to "Douyin",
    "kuaishou.com" to "Kuaishou", "likee.video" to "Likee", "triller.co" to "Triller", "trovo.live" to "Trovo",
    "dlive.tv" to "DLive", "vidio.com" to "Vidio", "iq.com" to "iQIYI", "youku.com" to "Youku",
    "peertube.tv" to "PeerTube", "jiosaavn.com" to "JioSaavn", "gaana.com" to "Gaana",
)

private fun withoutWww(host: String): String = host.lowercase().trimEnd('.').removePrefix("www.")

/** A site's name for its host: a well-known one's name, else the host itself. */
fun siteName(host: String): String {
    val bare = withoutWww(host)
    return NAMES.entries.firstOrNull { (domain, _) -> bare == domain || bare.endsWith(".$domain") }?.value ?: bare
}

/** A profile for a site the app has no data for, keyed by its host. */
fun genericSite(host: String): Site {
    val bare = withoutWww(host)
    return Site(bare, siteName(bare), listOf(bare), listOf(".$bare"), "https://$bare/")
}

/** The known profile for a host, or a generic one. */
fun resolveSite(host: String): Site = siteForHost(host) ?: genericSite(host)
