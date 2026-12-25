package com.gfgroyal.mediadownloader.engine

import com.gfgroyal.mediadownloader.core.DNS_A
import com.gfgroyal.mediadownloader.core.DNS_AAAA
import com.gfgroyal.mediadownloader.core.DNS_KEEP_S
import com.gfgroyal.mediadownloader.core.DnsException
import com.gfgroyal.mediadownloader.core.DnsServer
import com.gfgroyal.mediadownloader.core.dnsAnswers
import com.gfgroyal.mediadownloader.core.dnsQuery
import com.gfgroyal.mediadownloader.core.isHomeName
import okhttp3.Call
import okhttp3.Callback
import okhttp3.Dns
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import java.io.ByteArrayOutputStream
import java.io.Closeable
import java.io.IOException
import java.io.InputStream
import java.net.Authenticator
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.PasswordAuthentication
import java.net.Proxy
import java.net.ProxySelector
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketAddress
import java.net.URI
import java.net.URISyntaxException
import java.net.UnknownHostException
import java.security.SecureRandom
import java.util.Base64
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/** Looks names up with one server, and remembers the answers as long as they say. */
class DnsResolver(val server: DnsServer, private val userAgent: String, private val client: OkHttpClient = clientFor(server)) {
    private class Known(val until: Long, val addresses: List<InetAddress>)
    private val known = ConcurrentHashMap<String, Known>()

    /** A name's addresses, IPv4 first; empty when there is no such name. Throws DnsException without an answer. */
    fun addresses(name: String): List<InetAddress> {
        val host = name.trimEnd('.').lowercase()
        known[host]?.let { if (System.nanoTime() < it.until) return it.addresses }
        val asked = listOf(DNS_A, DNS_AAAA).map { kind -> kind to ask(dnsQuery(host, kind)) }
        val answers = asked.map { (kind, answer) ->
            try {
                dnsAnswers(answer.get(ANSWER_S + 1, TimeUnit.SECONDS), kind)
            } catch (error: ExecutionException) {
                throw DnsException("${server.url}: ${error.cause?.message}", error)
            } catch (error: java.util.concurrent.TimeoutException) {
                throw DnsException("it took too long to answer", error)
            }
        }
        val found = answers.flatMap { it.first }
        if (found.isNotEmpty()) {
            val seconds = answers.filter { it.first.isNotEmpty() }.minOf { it.second }.coerceIn(30, DNS_KEEP_S)
            known[host] = Known(System.nanoTime() + TimeUnit.SECONDS.toNanos(seconds.toLong()), found)
        }
        return found
    }

    /** How many milliseconds the server takes to answer. Throws DnsException when it doesn't. */
    fun measure(): Int {
        val began = System.nanoTime()
        if (addresses("example.com").isEmpty()) throw DnsException("it doesn't know example.com")
        return ((System.nanoTime() - began) / 1_000_000).toInt().coerceAtLeast(1)
    }

    private fun ask(query: ByteArray): CompletableFuture<ByteArray> {
        val answer = CompletableFuture<ByteArray>()
        val request = Request.Builder().url(server.url.toHttpUrl()).header("User-Agent", userAgent)
            .header("Accept", DNS_MESSAGE).post(query.toRequestBody(DNS_MESSAGE.toMediaType())).build()
        client.newCall(request).enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) {
                answer.completeExceptionally(e)
            }

            override fun onResponse(call: Call, response: Response) {
                try {
                    response.use {
                        if (it.code != 200) throw IOException("it answered HTTP ${it.code}")
                        answer.complete(it.peekBody(MOST_BYTES).bytes())
                    }
                } catch (error: IOException) {
                    answer.completeExceptionally(error)
                }
            }
        })
        return answer
    }

    fun close() {
        client.dispatcher.executorService.shutdown()
        client.connectionPool.evictAll()
    }

    companion object {
        private const val DNS_MESSAGE = "application/dns-message"
        private const val ANSWER_S = 6L
        private const val MOST_BYTES = 65_536L

        /** Reaches the server by its own addresses, and never through the relay that asks it. */
        private fun clientFor(server: DnsServer) = OkHttpClient.Builder().proxy(Proxy.NO_PROXY).followRedirects(false)
            .connectTimeout(ANSWER_S, TimeUnit.SECONDS).callTimeout(ANSWER_S, TimeUnit.SECONDS)
            .dns(object : Dns {
                override fun lookup(hostname: String): List<InetAddress> =
                    server.addresses.map(InetAddress::getByName).ifEmpty { Dns.SYSTEM.lookup(hostname) }
            })
            .build()
    }
}

/**
 * An HTTP proxy inside the app that finds sites with the chosen DNS server, connects there, and passes the
 * bytes on untouched: WebView, yt-dlp, and FFmpeg can be given a proxy, but no DNS server. It never falls
 * back to the phone's DNS. Only this phone reaches it, and only with its [word], which other apps don't have.
 */
class DnsRelay(@Volatile var resolver: DnsResolver, private val system: (String) -> List<InetAddress> = ::systemAddresses) : Closeable {
    private class Refused(val code: Int, reason: String) : IOException(reason)

    private val server = ServerSocket(0, BACKLOG, LOOPBACK)
    private val workers = Executors.newCachedThreadPool { work -> Thread(work, "dns-relay").apply { isDaemon = true } }
    private val failed = ConcurrentHashMap<String, Long>()
    val port: Int get() = server.localPort
    val word: String = ByteArray(16).also(SecureRandom()::nextBytes).joinToString("") { "%02x".format(it) }
    /** Its address for yt-dlp. */
    val url: String get() = "http://$USER:$word@$HOST:$port"
    private val authorization = "Basic " + Base64.getEncoder().encodeToString("$USER:$word".toByteArray())

    init {
        thread(name = "dns-relay-door", isDaemon = true) {
            while (!server.isClosed) {
                val client = try {
                    server.accept()
                } catch (_: IOException) {
                    continue // closed, or a visitor that left at once
                }
                workers.execute {
                    try {
                        client.use(::serve)
                    } catch (_: IOException) {
                        // Either side hung up, as pages and downloads do when they are stopped.
                    }
                }
            }
        }
    }

    /** Whether the DNS server failed to look [host] up a moment ago, which is why it couldn't be reached. */
    fun failedFor(host: String): Boolean = failed[host.lowercase()]?.let { System.nanoTime() - it < FAILED_NS } == true

    override fun close() {
        server.close()
        workers.shutdown()
    }

    private fun serve(client: Socket) {
        client.soTimeout = CONNECT_MS
        client.tcpNoDelay = true
        val input = client.getInputStream()
        while (true) {
            val lines = readHead(input) ?: return
            val method = lines[0].substringBefore(' ')
            try {
                if (fields(lines).none { (name, value) -> name == "proxy-authorization" && value == authorization }) {
                    throw Refused(407, "Proxy Authentication Required")
                }
                connectFor(lines).use { site ->
                    if (method == "CONNECT") client.getOutputStream().write("HTTP/1.1 200 Connection established\r\n\r\n".toByteArray())
                    else site.getOutputStream().write(plainRequest(lines))
                    passOn(client, input, site)
                }
                return
            } catch (refusal: Refused) {
                // Programs ask again on the same connection once they know a name and a word are wanted.
                val again = refusal.code == 407 && (method == "CONNECT" || method == "GET" || method == "HEAD")
                val body = if (refusal.code == DNS_FAILED) DNS_SILENT else ""
                client.getOutputStream().write(("HTTP/1.1 ${refusal.code} ${refusal.message}\r\n" +
                    (if (refusal.code == 407) "Proxy-Authenticate: Basic realm=\"$USER\"\r\n" else "") +
                    (if (again) "" else "Connection: close\r\n") +
                    "Content-Type: text/plain\r\nContent-Length: ${body.length}\r\n\r\n$body").toByteArray())
                if (!again) return
            }
        }
    }

    /** A connection to the site a request is for. */
    private fun connectFor(lines: List<String>): Socket {
        val (method, target) = lines[0].split(' ').let { it[0] to it.getOrElse(1) { "" } }
        val tunnel = method == "CONNECT"
        val address = try {
            URI(if (tunnel) "tunnel://$target" else target.substringBefore('?').substringBefore('#'))
        } catch (error: URISyntaxException) {
            throw Refused(400, "Bad Request")
        }
        val host = address.host?.removeSurrounding("[", "]").orEmpty()
        if (host.isEmpty() || !tunnel && address.scheme != "http") throw Refused(400, "Bad Request")
        return connect(host, if (address.port > 0) address.port else if (tunnel) 443 else 80)
    }

    private fun connect(host: String, port: Int): Socket {
        val addresses = try {
            when {
                host.all { it.isDigit() || it == '.' } || ':' in host -> listOf(InetAddress.getByName(host))
                isHomeName(host) -> system(host)
                else -> resolver.addresses(host)
            }
        } catch (error: DnsException) {
            failed[host.lowercase()] = System.nanoTime()
            throw Refused(DNS_FAILED, "DNS server failed")
        }
        if (addresses.isEmpty()) throw Refused(502, "No such site")
        addresses.forEachIndexed { place, address ->
            val site = Socket()
            try {
                site.connect(InetSocketAddress(address, port), if (place == addresses.lastIndex) CONNECT_MS else NEXT_ADDRESS_MS)
                site.tcpNoDelay = true
                return site
            } catch (_: IOException) {
                site.close()
            }
        }
        throw Refused(504, "The site didn't answer")
    }

    /** A plain http:// request as the site itself takes it, one to a connection. */
    private fun plainRequest(lines: List<String>): ByteArray {
        val (method, target) = lines[0].split(' ')
        val path = target.substringAfter("://").let { rest -> rest.indexOfFirst { it == '/' || it == '?' }.let { if (it < 0) "/" else rest.substring(it) } }
        val kept = lines.drop(1).filter { it.substringBefore(':').trim().lowercase() !in HOP_FIELDS }
        return (listOf("$method ${if (path.startsWith("?")) "/$path" else path} HTTP/1.1") + kept + listOf("Connection: close", "", ""))
            .joinToString("\r\n").toByteArray(Charsets.ISO_8859_1)
    }

    /** Carry bytes both ways until the site is done. */
    private fun passOn(client: Socket, input: InputStream, site: Socket) {
        client.soTimeout = 0
        workers.execute {
            try {
                copy(input, site)
                site.shutdownOutput()
            } catch (_: IOException) {
                site.close()
            }
        }
        copy(site.getInputStream(), client)
    }

    private fun copy(from: InputStream, to: Socket) {
        val buffer = ByteArray(PIECE)
        val out = to.getOutputStream()
        while (true) {
            val read = from.read(buffer)
            if (read < 0) return
            out.write(buffer, 0, read)
        }
    }

    companion object {
        const val HOST = "127.0.0.1"
        const val USER = "app"
        /** What a connection is refused with when the DNS server didn't answer: no web server uses it. */
        const val DNS_FAILED = 597
        const val DNS_SILENT = "The DNS server chosen in Settings didn't answer."
        private val LOOPBACK = InetAddress.getByAddress(byteArrayOf(127, 0, 0, 1))
        private const val BACKLOG = 128
        private const val CONNECT_MS = 15_000
        private const val NEXT_ADDRESS_MS = 4_000
        private const val PIECE = 64 * 1024
        private const val MOST_HEAD = 64 * 1024
        private const val FAILED_NS = 60_000_000_000L
        private val HOP_FIELDS = setOf("proxy-authorization", "proxy-connection", "connection", "keep-alive")

        private fun fields(lines: List<String>): List<Pair<String, String>> =
            lines.drop(1).map { it.substringBefore(':').trim().lowercase() to it.substringAfter(':', "").trim() }

        private fun systemAddresses(host: String): List<InetAddress> = try {
            InetAddress.getAllByName(host).toList()
        } catch (_: UnknownHostException) {
            emptyList()
        }

        /** A request's first lines, read a byte at a time so that what follows stays; null when there is none. */
        private fun readHead(input: InputStream): List<String>? {
            val head = ByteArrayOutputStream()
            var ended = 0
            while (ended < 4) {
                val next = input.read()
                if (next < 0 || head.size() > MOST_HEAD) return null
                head.write(next)
                ended = if (next == (if (ended % 2 == 0) '\r' else '\n').code) ended + 1 else if (next == '\r'.code) 1 else 0
            }
            return head.toString("ISO-8859-1").split("\r\n").filter { it.isNotEmpty() }.takeIf { it.isNotEmpty() && ' ' in it[0] }
        }
    }
}

/**
 * The DNS server chosen in Settings, for everything the app fetches: its own requests ([install]), yt-dlp
 * ([proxy]), and the Browser (browser/WebRoute.kt). [chosen] says which, null for the phone's own.
 */
class SecureDns(private val userAgent: String, private val chosen: () -> DnsServer?) {
    private var relay: DnsRelay? = null

    /** The relay, asking the server chosen now; null for the phone's own DNS. */
    @Synchronized
    fun relay(): DnsRelay? {
        val server = chosen() ?: return null
        val running = relay ?: return DnsRelay(DnsResolver(server, userAgent)).also { relay = it }
        if (running.resolver.server != server) running.resolver = DnsResolver(server, userAgent).also { running.resolver.close() }
        return running
    }

    /** The proxy for yt-dlp, or "". */
    fun proxy(): String = relay()?.url.orEmpty()

    /** How long the chosen server takes to answer, in milliseconds. Throws DnsException when it doesn't. */
    fun measure(server: DnsServer): Int = DnsResolver(server, userAgent).run {
        try {
            measure()
        } finally {
            close()
        }
    }

    /** Send the app's own requests through the relay while a server is chosen, and as before otherwise. */
    fun install() {
        val before = ProxySelector.getDefault()
        ProxySelector.setDefault(object : ProxySelector() {
            override fun select(uri: URI): List<Proxy> {
                val host = uri.host.orEmpty()
                val relay = if (host == DnsRelay.HOST || host == "localhost") null else relay()
                return if (relay == null) before?.select(uri) ?: listOf(Proxy.NO_PROXY)
                    else listOf(Proxy(Proxy.Type.HTTP, InetSocketAddress(DnsRelay.HOST, relay.port)))
            }

            override fun connectFailed(uri: URI, address: SocketAddress, error: IOException) {
                before?.connectFailed(uri, address, error)
            }
        })
        Authenticator.setDefault(object : Authenticator() {
            override fun getPasswordAuthentication(): PasswordAuthentication? {
                val running = synchronized(this@SecureDns) { relay } ?: return null
                val ours = requestorType == RequestorType.PROXY && requestingPort == running.port
                return if (ours) PasswordAuthentication(DnsRelay.USER, running.word.toCharArray()) else null
            }
        })
    }
}
