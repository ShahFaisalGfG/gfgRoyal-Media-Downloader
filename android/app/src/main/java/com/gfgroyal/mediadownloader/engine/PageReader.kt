package com.gfgroyal.mediadownloader.engine

import com.gfgroyal.mediadownloader.core.LIST_MAX_BYTES
import com.gfgroyal.mediadownloader.core.Page
import com.gfgroyal.mediadownloader.core.PageFetcher
import com.gfgroyal.mediadownloader.core.PageFile
import com.gfgroyal.mediadownloader.core.PageRequest
import com.gfgroyal.mediadownloader.core.pageHeaders
import com.gfgroyal.mediadownloader.core.urlSplit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runInterruptible
import java.io.IOException

/**
 * Reads what a page in the Browser asked for as its player did: the browser's own User-Agent, the page's
 * headers, and each site's own cookies ([cookies] gives them for an address, as the browser would send them).
 */
class PageReader(private val page: Page, private val cookies: (String) -> String) : PageFetcher {
    // A page served over HTTPS may use no plain-HTTP stream; the browser wouldn't load it either.
    private val schemes = if (page.address.startsWith("https://")) setOf("https") else setOf("https", "http")

    override suspend fun text(address: String, request: PageRequest): Pair<String, String>? = attempt {
        open(address, request).use { response ->
            // A video whose address looks like a list's ends at its first bytes: several at once would fill the app's memory.
            if (response.code == 404) null else response.readText(LIST_MAX_BYTES)?.let { response.finalUrl to it }
        }
    }

    override suspend fun file(request: PageRequest): PageFile =
        attempt { open(request.address, request, "HEAD").use { if (it.code == 200) PageFile(it.type, maxOf(it.length, 0)) else null } }
            // Some servers give a signed address only to the kind of request it was signed for.
            ?: attempt {
                open(request.address, request, range = true).use {
                    if (it.code == 404) null else PageFile(it.type, it.header("Content-Range").substringAfterLast('/').toLongOrNull() ?: 0)
                }
            } ?: PageFile()

    private fun open(address: String, request: PageRequest, method: String = "GET", range: Boolean = false): Http.Response {
        val headers = pageHeaders(page.userAgent, request) - "User-Agent" + if (range) mapOf("Range" to "bytes=0-1") else emptyMap()
        // Unpacked on the way, a file's length wouldn't be its own.
        val plain = if (method == "HEAD" || range) headers + ("Accept-Encoding" to "identity") else headers
        return Http.get(address, page.userAgent, { urlSplit(it).scheme in schemes }, plain, TIMEOUT_MS, method, cookies)
    }

    /** [read] on an IO thread; null when the server can't be read, which the page's player may have met too. */
    private suspend fun <T> attempt(read: () -> T?): T? = runInterruptible(Dispatchers.IO) {
        try {
            read()
        } catch (error: IOException) {
            null
        } catch (error: IllegalArgumentException) {
            null // no address at all
        }
    }

    private companion object {
        const val TIMEOUT_MS = 15_000
    }
}
