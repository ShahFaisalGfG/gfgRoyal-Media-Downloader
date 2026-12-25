package com.gfgroyal.mediadownloader.core

import java.io.ByteArrayOutputStream

/**
 * The parts of Python's `urllib.parse` the desktop engine relies on (urlsplit, parse_qs/parse_qsl,
 * urlencode, urlunsplit), with the same results, so links are cleaned and keyed alike on both.
 * java.net.URI refuses links browsers accept, so this is a plain split, as Python's is.
 */
data class UrlParts(val scheme: String, val netloc: String, val path: String, val query: String, val fragment: String) {
    /** The host in lower case, without user, password, or port; "" when the link has none. */
    val hostname: String
        get() {
            val host = netloc.substringAfterLast('@')
            val bare = if (host.startsWith("[")) host.substringBefore(']').removePrefix("[") else host.substringBefore(':')
            return bare.lowercase()
        }

    /** The link put back together (Python's urlunsplit). */
    fun unsplit(): String {
        var url = path
        if (netloc.isNotEmpty()) {
            if (url.isNotEmpty() && !url.startsWith("/")) url = "/$url"
            url = "//$netloc$url"
        }
        if (scheme.isNotEmpty()) url = "$scheme:$url"
        if (query.isNotEmpty()) url = "$url?$query"
        if (fragment.isNotEmpty()) url = "$url#$fragment"
        return url
    }
}

private val SCHEME_CHARS = Regex("^[A-Za-z][A-Za-z0-9+.-]*$")

/** Split a link into scheme, network location, path, query, and fragment (Python's urlsplit). */
fun urlSplit(url: String): UrlParts {
    var rest = url.trimStart { it <= ' ' }.filterNot { it == '\t' || it == '\r' || it == '\n' }
    var scheme = ""
    val colon = rest.indexOf(':')
    if (colon > 0 && SCHEME_CHARS.matches(rest.substring(0, colon))) {
        scheme = rest.substring(0, colon).lowercase()
        rest = rest.substring(colon + 1)
    }
    var netloc = ""
    if (rest.startsWith("//")) {
        val end = rest.indexOfAny(charArrayOf('/', '?', '#'), 2).let { if (it < 0) rest.length else it }
        netloc = rest.substring(2, end)
        rest = rest.substring(end)
    }
    var fragment = ""
    rest.indexOf('#').takeIf { it >= 0 }?.let { fragment = rest.substring(it + 1); rest = rest.substring(0, it) }
    var query = ""
    rest.indexOf('?').takeIf { it >= 0 }?.let { query = rest.substring(it + 1); rest = rest.substring(0, it) }
    return UrlParts(scheme, netloc, rest, query, fragment)
}

/** [link] as a page at [address] means it (Python's urljoin). */
fun urlJoin(address: String, link: String): String {
    if (address.isEmpty() || link.isEmpty()) return link.ifEmpty { address }
    val base = urlSplit(address)
    val to = urlSplit(link).let { if (it.scheme.isEmpty()) it.copy(scheme = base.scheme) else it }
    if (to.scheme != base.scheme) return link
    if (to.netloc.isNotEmpty()) return to.unsplit()
    if (to.path.isEmpty()) return to.copy(netloc = base.netloc, path = base.path, query = to.query.ifEmpty { base.query }).unsplit()
    val whole = to.path.startsWith("/")
    val folder = base.path.split('/').let { if (it.last().isEmpty()) it else it.dropLast(1) }
    val steps = if (whole) to.path.split('/') else folder + to.path.split('/')
    val path = mutableListOf<String>()
    steps.forEachIndexed { index, step ->
        when {
            step == ".." -> path.removeLastOrNull()
            step == "." || (!whole && step.isEmpty() && index in 1 until steps.lastIndex) -> Unit
            else -> path += step
        }
    }
    if (steps.last() == "." || steps.last() == "..") path += ""
    return to.copy(netloc = base.netloc, path = path.joinToString("/").ifEmpty { "/" }).unsplit()
}

/** The query's pairs in order, blank values kept (Python's parse_qsl with keep_blank_values). */
fun parseQsl(query: String): List<Pair<String, String>> =
    query.split('&').filter { it.isNotEmpty() }.map { part ->
        val equals = part.indexOf('=')
        if (equals < 0) unquotePlus(part) to "" else unquotePlus(part.substring(0, equals)) to unquotePlus(part.substring(equals + 1))
    }

/** The query as name -> values (Python's parse_qs with keep_blank_values). */
fun parseQs(query: String): Map<String, List<String>> =
    parseQsl(query).groupBy({ it.first }, { it.second })

/** Pairs as a query string, every unsafe character escaped (Python's urlencode). */
fun urlEncode(pairs: List<Pair<String, String>>): String =
    pairs.joinToString("&") { (key, value) -> "${quotePlus(key)}=${quotePlus(value)}" }

/** Escape text for a query: letters, digits, and "_.-~" stay, a space becomes "+" (Python's quote_plus). */
fun quotePlus(text: String): String = buildString {
    for (byte in text.toByteArray(Charsets.UTF_8)) {
        val char = (byte.toInt() and 0xff).toChar()
        when {
            char in 'A'..'Z' || char in 'a'..'z' || char in '0'..'9' || char in "_.-~" -> append(char)
            char == ' ' -> append('+')
            else -> append('%').append("%02X".format(byte.toInt() and 0xff))
        }
    }
}

/** Undo %XX escapes ("+" stays as it is); bytes that aren't UTF-8 become U+FFFD (Python's unquote). */
fun unquote(text: String): String {
    if ('%' !in text) return text
    val out = StringBuilder()
    val bytes = ByteArrayOutputStream()
    var index = 0
    fun flush() {
        if (bytes.size() > 0) {
            out.append(bytes.toByteArray().toString(Charsets.UTF_8))
            bytes.reset()
        }
    }
    while (index < text.length) {
        val char = text[index]
        val hex = if (char == '%' && index + 2 < text.length) text.substring(index + 1, index + 3) else ""
        if (hex.length == 2 && hex.all { it.isDigit() || it.lowercaseChar() in 'a'..'f' }) {
            bytes.write(hex.toInt(16))
            index += 3
        } else {
            flush()
            out.append(char)
            index++
        }
    }
    flush()
    return out.toString()
}

/** Undo query escapes: "+" is a space (Python's unquote_plus). */
fun unquotePlus(text: String): String = unquote(text.replace('+', ' '))
