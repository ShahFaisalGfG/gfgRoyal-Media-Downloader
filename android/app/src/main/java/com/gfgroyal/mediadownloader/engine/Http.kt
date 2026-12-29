package com.gfgroyal.mediadownloader.engine

import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/** The server was reached and answered [code], so trying the connection again won't help. */
class HttpRefused(address: String, val code: Int) : IOException("$address answered HTTP $code")

/**
 * A GET that follows redirects itself, so each address on the way is checked ([allowed]) before it is
 * opened: GitHub's release links redirect to its download servers, never to plain HTTP.
 */
object Http {
    const val TIMEOUT_MS = 30_000
    private const val MAX_REDIRECTS = 8

    /** An open response: its final address (after redirects) and its body. */
    class Response(val finalUrl: String, val code: Int, private val connection: HttpURLConnection) : AutoCloseable {
        val body: InputStream get() = connection.inputStream
        val length: Long get() = connection.contentLengthLong
        val type: String get() = connection.contentType.orEmpty()

        fun header(name: String): String = connection.getHeaderField(name).orEmpty()
        private var finished = false

        /** The body as text; null when it is longer than [limit] bytes, or no text, which its first zero byte tells. */
        fun readText(limit: Int): String? = readLimited(limit) { chunk, size -> (0 until size).none { chunk[it] == 0.toByte() } }
            ?.takeIf { it.size <= limit }?.toString(Charsets.UTF_8)

        /** At most [limit] + 1 bytes, so a caller can tell a body that was too large. */
        fun readLimited(limit: Int): ByteArray = checkNotNull(readLimited(limit) { _, _ -> true })

        /** The same, or null as soon as [wanted] turns down what was just read. */
        private fun readLimited(limit: Int, wanted: (ByteArray, Int) -> Boolean): ByteArray? = body.use { input ->
            val out = java.io.ByteArrayOutputStream()
            val buffer = ByteArray(16 * 1024)
            while (out.size() <= limit) {
                val read = input.read(buffer)
                if (read < 0) {
                    finished = true
                    break
                }
                if (!wanted(buffer, read)) return null
                out.write(buffer, 0, read)
            }
            out.toByteArray()
        }

        /**
         * Write the body to [target], at most [limit] bytes of it, and check it against [sha256]. Anything else than
         * the file that was meant throws IOException and leaves none. [progress] gets the bytes written so far.
         */
        fun save(target: File, limit: Long, sha256: String, progress: (Long) -> Unit = {}) {
            val name = finalUrl.substringBefore('?').substringAfterLast('/')
            val digest = MessageDigest.getInstance("SHA-256")
            try {
                if (code != 200) throw IOException("$name answered HTTP $code")
                var total = 0L
                target.outputStream().use { out ->
                    body.use { input ->
                        val buffer = ByteArray(256 * 1024)
                        while (true) {
                            val read = input.read(buffer)
                            if (read < 0) break
                            total += read
                            if (total > limit) throw IOException("$name is unexpectedly large")
                            digest.update(buffer, 0, read)
                            out.write(buffer, 0, read)
                            progress(total)
                        }
                    }
                }
                if (digest.digest().joinToString("") { "%02x".format(it) } != sha256) throw IOException("the download doesn't match its published checksum")
            } catch (error: IOException) {
                target.delete()
                throw error
            }
        }

        /** A body read to its end leaves the connection open, for the next request to the same server. */
        override fun close() {
            if (!finished) connection.disconnect()
        }
    }

    /**
     * Open [url]; 2xx and 404 are returned (check [Response.code]), anything else throws IOException,
     * as does an address [allowed] refuses. Each address on the way gets its own [cookies].
     */
    fun get(url: String, userAgent: String, allowed: (String) -> Boolean, headers: Map<String, String> = emptyMap(),
            timeoutMs: Int = TIMEOUT_MS, method: String = "GET", cookies: (String) -> String = { "" }): Response {
        var address = url
        repeat(MAX_REDIRECTS) {
            if (!allowed(address)) throw IOException("refused to open $address")
            val connection = (URL(address).openConnection() as HttpURLConnection).apply {
                requestMethod = method
                instanceFollowRedirects = false
                connectTimeout = timeoutMs
                readTimeout = timeoutMs
                setRequestProperty("User-Agent", userAgent)
                headers.forEach { (name, value) -> setRequestProperty(name, value) }
                cookies(address).let { if (it.isNotEmpty()) setRequestProperty("Cookie", it) }
            }
            val code = connection.responseCode
            if (code in 300..399) {
                val location = connection.getHeaderField("Location") ?: throw IOException("$address redirected nowhere")
                connection.disconnect()
                address = URL(URL(address), location).toString()
                return@repeat
            }
            if (code in 200..299 || code == 404) return Response(address, code, connection)
            connection.disconnect()
            throw HttpRefused(address, code)
        }
        throw IOException("$url redirected too many times")
    }

    /** Where [url] redirects to, without going there; null when it doesn't. */
    fun redirect(url: String, userAgent: String, timeoutMs: Int = TIMEOUT_MS): String? {
        val connection = head(url, userAgent, timeoutMs)
        return try {
            if (connection.responseCode in 300..399) connection.getHeaderField("Location")?.let { URL(URL(url), it).toString() } else null
        } finally {
            connection.disconnect()
        }
    }

    /** How many bytes the file at [url] has, from its headers; null when the server doesn't say. */
    fun size(url: String, userAgent: String, timeoutMs: Int = TIMEOUT_MS): Long? {
        val connection = head(url, userAgent, timeoutMs)
        return try {
            // Unpacked on the way, a file's length wouldn't be its own.
            if (connection.responseCode == 200) connection.contentLengthLong.takeIf { it > 0 } else null
        } catch (error: IOException) {
            null
        } finally {
            connection.disconnect()
        }
    }

    private fun head(url: String, userAgent: String, timeoutMs: Int): HttpURLConnection = (URL(url).openConnection() as HttpURLConnection).apply {
        requestMethod = "HEAD"
        instanceFollowRedirects = false
        connectTimeout = timeoutMs
        readTimeout = timeoutMs
        setRequestProperty("User-Agent", userAgent)
        setRequestProperty("Accept-Encoding", "identity")
    }

    /** Send [body] as JSON to [url] (HTTPS, no redirects followed); anything but 2xx throws IOException. */
    fun postJson(url: String, userAgent: String, body: String, headers: Map<String, String> = emptyMap(), timeoutMs: Int = TIMEOUT_MS): Response {
        val connection = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            instanceFollowRedirects = false
            connectTimeout = timeoutMs
            readTimeout = timeoutMs
            doOutput = true
            setRequestProperty("User-Agent", userAgent)
            setRequestProperty("Content-Type", "application/json")
            headers.forEach { (name, value) -> setRequestProperty(name, value) }
        }
        val bytes = body.toByteArray(Charsets.UTF_8)
        connection.setFixedLengthStreamingMode(bytes.size)
        connection.outputStream.use { it.write(bytes) }
        val code = connection.responseCode
        if (code in 200..299) return Response(url, code, connection)
        connection.disconnect()
        throw HttpRefused(url, code)
    }
}
