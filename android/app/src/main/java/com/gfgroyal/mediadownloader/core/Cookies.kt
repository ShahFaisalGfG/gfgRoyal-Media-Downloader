package com.gfgroyal.mediadownloader.core

/*
 * Website sign-ins as cookie jars (`gfgmd/core/auth.py`): Netscape cookies.txt read and written as
 * yt-dlp does, a site's own cookies picked out, a sign-in told from a signed-out jar, and the cookies a
 * run changed merged back into the stored jar.
 */

const val COOKIES_HEADER = "# Netscape HTTP Cookie File"
private const val HTTP_ONLY = "#HttpOnly_"

/** One cookie in Netscape cookies.txt terms; [expires] is Unix seconds, 0 for a session cookie. */
data class Cookie(
    val domain: String,
    val path: String,
    val name: String,
    val value: String,
    val secure: Boolean = true,
    val expires: Long = 0,
    val httpOnly: Boolean = false,
) {
    /** True for a cookie its site's subdomains get too; yt-dlp refuses a file where this and the dot disagree. */
    val includeSubdomains: Boolean get() = domain.startsWith(".")

    /** What makes two cookies the same cookie. */
    val key: Triple<String, String, String> get() = Triple(domain.lowercase(), path, name)
}

/** Cookies from a Netscape cookies.txt; malformed lines are skipped. */
fun parseNetscape(text: String): List<Cookie> = text.lines().mapNotNull { raw ->
    var line = raw.trimEnd('\r', '\n')
    val httpOnly = line.startsWith(HTTP_ONLY)
    if (httpOnly) line = line.removePrefix(HTTP_ONLY)
    else if (line.isBlank() || line.trimStart().startsWith("#")) return@mapNotNull null
    val fields = line.split('\t')
    if (fields.size != 7) return@mapNotNull null
    val (domain, _, path, secure, expires) = fields
    val name = fields[5]
    val expiry = if (expires.isEmpty()) 0L else expires.toDoubleOrNull()?.takeIf { it.isFinite() }?.toLong() ?: return@mapNotNull null
    if (domain.isEmpty() || name.isEmpty()) return@mapNotNull null
    Cookie(domain, path.ifEmpty { "/" }, name, fields[6], secure.uppercase() == "TRUE", maxOf(expiry, 0), httpOnly)
}

/** A Netscape cookies.txt that yt-dlp reads. */
fun formatNetscape(cookies: Iterable<Cookie>): String = buildString {
    append(COOKIES_HEADER).append('\n')
    append("# Written by gfgRoyal Media Downloader for one download; deleted afterwards.\n\n")
    for (cookie in cookies) {
        if (cookie.httpOnly) append(HTTP_ONLY)
        append(listOf(cookie.domain, if (cookie.includeSubdomains) "TRUE" else "FALSE", cookie.path,
            if (cookie.secure) "TRUE" else "FALSE", cookie.expires.toString(), cookie.name, cookie.value).joinToString("\t"))
        append('\n')
    }
}

/** True when the cookie's domain is one of [domains] or under one of them. */
fun belongsTo(cookie: Cookie, domains: Iterable<String>): Boolean {
    val host = cookie.domain.lowercase().trimStart('.')
    return domains.any { domain ->
        val base = domain.lowercase().trimStart('.')
        host == base || host.endsWith(".$base")
    }
}

/** Only the cookies of the site's own domains. */
fun forSite(cookies: Iterable<Cookie>, site: Site): List<Cookie> = cookies.filter { belongsTo(it, site.cookieDomains) }

/** Cookies that haven't expired (session cookies are kept). */
fun dropExpired(cookies: Iterable<Cookie>, nowSeconds: Long = System.currentTimeMillis() / 1000): List<Cookie> =
    cookies.filter { it.expires == 0L || it.expires > nowSeconds }

/** True when the jar holds one of the cookies that mark a signed-in session for the site. */
fun signedIn(cookies: Iterable<Cookie>, site: Site): Boolean {
    if (site.authCookies.isEmpty()) return cookies.any()
    val names = cookies.map { it.name }.toSet()
    return site.authCookies.any { it in names }
}

// Of the cookies that mark a sign-in, those that guests of the site get too.
private val GUEST_COOKIES = setOf("token_v2", "PHPSESSID")

/** Whether a site's cookies alone tell that someone is signed in there; elsewhere only the user knows. */
val Site.showsAccount: Boolean get() = authCookies.any { it !in GUEST_COOKIES }

private fun accountCookies(cookies: Iterable<Cookie>, site: Site): Set<Pair<String, String>> =
    cookies.filter { it.name in site.authCookies && it.name !in GUEST_COOKIES }.map { it.name to it.value }.toSet()

/** How the Browser's session at a site stands to the sign-in its downloads use. */
enum class WebSession { NONE, NEW, SAME, CHANGED }

/** Compare the Browser's cookies for a site, [web], with those its downloads use, [kept] (null without a sign-in). */
fun compareSession(web: List<Cookie>, kept: List<Cookie>?, site: Site): WebSession {
    val now = accountCookies(web, site)
    return when {
        now.isEmpty() -> WebSession.NONE
        kept == null -> WebSession.NEW
        now == accountCookies(kept, site) -> WebSession.SAME
        else -> WebSession.CHANGED
    }
}

/** When the sign-in ends: the earliest expiry among its session-marking cookies (0 = unknown). */
fun sessionExpiry(cookies: Iterable<Cookie>, site: Site): Long =
    cookies.filter { it.name in site.authCookies && it.expires != 0L }.minOfOrNull { it.expires } ?: 0

/** Three-way merge: apply what a run changed (base to theirs) on top of the current jar (ours). */
fun mergeCookies(base: List<Cookie>, theirs: List<Cookie>, ours: List<Cookie>): List<Cookie> {
    val baseMap = base.associateBy { it.key }
    val theirMap = theirs.associateBy { it.key }
    val result = LinkedHashMap(ours.associateBy { it.key })
    for ((key, cookie) in theirMap) if (baseMap[key] != cookie) result[key] = cookie // added or changed during the run
    for (key in baseMap.keys - theirMap.keys) result.remove(key) // deleted during the run
    return result.values.toList()
}

/**
 * Cookies from Android's WebView: its "name=value; name2=value2" text for one address carries no
 * domain or expiry, so each cookie is kept for [domain] (its subdomains too when it starts with a dot)
 * until [expires].
 */
fun cookiesFromHeader(header: String, domain: String, expires: Long): List<Cookie> =
    header.split(';').mapNotNull { part ->
        val text = part.trim()
        val equals = text.indexOf('=')
        if (equals <= 0) null else Cookie(domain, "/", text.substring(0, equals), text.substring(equals + 1), true, expires)
    }
