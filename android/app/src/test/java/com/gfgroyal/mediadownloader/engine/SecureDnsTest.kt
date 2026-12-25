package com.gfgroyal.mediadownloader.engine

import com.gfgroyal.mediadownloader.core.CUSTOM
import com.gfgroyal.mediadownloader.core.DNS_A
import com.gfgroyal.mediadownloader.core.DNS_AAAA
import com.gfgroyal.mediadownloader.core.DNS_AUTO
import com.gfgroyal.mediadownloader.core.DnsException
import com.gfgroyal.mediadownloader.core.DnsServer
import com.gfgroyal.mediadownloader.core.SEARCH_PAGE
import com.gfgroyal.mediadownloader.core.browseAddress
import com.gfgroyal.mediadownloader.core.shownAddress
import com.gfgroyal.mediadownloader.core.checkDnsServer
import com.gfgroyal.mediadownloader.core.checkSearch
import com.gfgroyal.mediadownloader.core.chosenDns
import com.gfgroyal.mediadownloader.core.classify
import com.gfgroyal.mediadownloader.core.dnsAnswers
import com.gfgroyal.mediadownloader.core.dnsQuery
import com.gfgroyal.mediadownloader.core.searchPage
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.Closeable
import java.io.DataOutputStream
import java.net.Authenticator
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.ProxySelector
import java.net.ServerSocket
import java.net.Socket
import java.net.URL
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread

/** The chosen DNS server and the relay that uses it, with a made-up DNS server and site on this PC. */
class SecureDnsTest {
    private val asked = CopyOnWriteArrayList<Pair<String, Int>>()
    private val heard = CopyOnWriteArrayList<String>()
    @Volatile private var status = 200
    @Volatile private var code = 0

    private val dns = TinyServer { path, body, _ ->
        check(path == "/dns-query")
        status to answer(body)
    }
    private val site = TinyServer { path, _, headers ->
        heard += "$path ${headers["host"]} ${headers["proxy-authorization"]}"
        200 to ByteArray(800_000) { 7 }
    }
    private val chosen = DnsServer("http://127.0.0.1:${dns.port}/dns-query")
    private val relay = DnsRelay(DnsResolver(chosen, AGENT, OkHttpClient())) { listOf(InetAddress.getByName("127.0.0.1")).filter { _ -> it == "router" } }

    /** Knows site.test, by way of another name; has no other names. */
    private fun answer(query: ByteArray): ByteArray {
        var at = 12
        val labels = mutableListOf<String>()
        while (query[at].toInt() != 0) {
            labels += String(query, at + 1, query[at].toInt())
            at += query[at] + 1
        }
        val (name, kind) = labels.joinToString(".") to query[at + 2].toInt()
        asked += name to kind
        val known = name == "site.test" && kind == DNS_A
        val out = ByteArrayOutputStream()
        DataOutputStream(out).apply {
            writeShort(0)
            writeShort(0x8180 or if (code != 0) code else if (name == "site.test") 0 else 3)
            writeShort(1)
            writeShort(if (known) 2 else 0)
            writeInt(0)
            write(query, 12, query.size - 12)
            if (known) {
                val alias = byteArrayOf(3) + "cdn".toByteArray() + byteArrayOf(4) + "test".toByteArray() + byteArrayOf(0)
                writeShort(0xC00C); writeShort(5); writeShort(1); writeInt(300); writeShort(alias.size); write(alias)
                write(alias); writeShort(1); writeShort(1); writeInt(60); writeShort(4); write(byteArrayOf(127, 0, 0, 1))
            }
        }
        return out.toByteArray()
    }

    @After
    fun stop() {
        relay.close()
        dns.close()
        site.close()
        ProxySelector.setDefault(BEFORE)
        Authenticator.setDefault(null)
    }

    /** What the relay answers one request with, up to the end of the connection or [most] bytes. */
    private fun ask(request: String, most: Int = 200): String = Socket("127.0.0.1", relay.port).use { socket ->
        socket.soTimeout = 5_000
        socket.getOutputStream().write(request.toByteArray())
        String(ByteArray(most).let { it.copyOf(socket.getInputStream().read(it).coerceAtLeast(0)) })
    }

    private val word get() = "Proxy-Authorization: Basic " + java.util.Base64.getEncoder().encodeToString("app:${relay.word}".toByteArray())

    @Test
    fun namesAreLookedUpOnceWithTheChosenServer() {
        val resolver = DnsResolver(chosen, AGENT, OkHttpClient())
        val here = listOf(InetAddress.getByName("127.0.0.1"))
        assertEquals(here, resolver.addresses("Site.test."))
        assertEquals(here, resolver.addresses("site.test"))
        assertEquals(setOf("site.test" to DNS_A, "site.test" to DNS_AAAA), asked.toSet())
        assertEquals(2, asked.size)
        assertEquals(emptyList<InetAddress>(), resolver.addresses("nowhere.test"))
    }

    @Test
    fun aServerThatFailsIsNotReplacedByThePhonesDns() {
        for ((answered, failure) in listOf(500 to 0, 200 to 2)) {
            status = answered
            code = failure
            assertThrows(DnsException::class.java) { DnsResolver(chosen, AGENT, OkHttpClient()).addresses("site.test") }
            val tunnel = ask("CONNECT site.test:443 HTTP/1.1\r\n$word\r\n\r\n")
            assertTrue(tunnel, tunnel.startsWith("HTTP/1.1 597 "))
            assertTrue(relay.failedFor("Site.test") && !relay.failedFor("other.test"))
        }
        assertEquals(emptyList<String>(), heard)
        for (line in listOf("Tunnel connection failed: 597 DNS server failed", "HTTP Error 597: x", "Unexpected response code for CONNECT: 597")) {
            assertEquals("dns", classify(line).category.key)
        }
    }

    @Test
    fun theAppsOwnRequestsGoThroughIt() {
        var server: DnsServer? = null
        val secure = SecureDns(AGENT) { server }
        secure.install()
        assertEquals("", secure.proxy())
        server = chosen
        val connection = URL("http://site.test:${site.port}/film?part=1").openConnection() as HttpURLConnection
        assertEquals(800_000, connection.inputStream.use { it.readBytes().size })
        assertEquals("the relay's own word stays with it", listOf("/film?part=1 site.test:${site.port} null"), heard.toList())
        val proxy = secure.proxy()
        server = DnsServer("http://127.0.0.1:1/dns-query")
        assertEquals("a download that has started keeps its proxy", proxy, secure.proxy())
        val refused = URL("http://site.test:${site.port}/").openConnection() as HttpURLConnection
        assertEquals(DnsRelay.DNS_FAILED, refused.responseCode)
    }

    @Test
    fun aTunnelPassesBytesOnUntouched() {
        Socket("127.0.0.1", relay.port).use { socket ->
            socket.soTimeout = 5_000
            val (input, output) = socket.getInputStream() to socket.getOutputStream()
            // As WebView and Java do it: asked for the word, they send it on the same connection.
            output.write("CONNECT site.test:${site.port} HTTP/1.1\r\nHost: site.test\r\n\r\n".toByteArray())
            fun head() = buildString { while (!endsWith("\r\n\r\n")) append(input.read().also { check(it >= 0) }.toChar()) }
            assertTrue(head().startsWith("HTTP/1.1 407 "))
            output.write("CONNECT site.test:${site.port} HTTP/1.1\r\n$word\r\n\r\n".toByteArray())
            assertTrue(head().startsWith("HTTP/1.1 200 "))
            output.write("GET /tunnelled HTTP/1.1\r\nHost: site.test\r\nConnection: close\r\n\r\n".toByteArray())
            assertTrue(head().startsWith("HTTP/1.1 200 "))
            assertEquals(800_000, input.readBytes().size)
        }
    }

    @Test
    fun homeNamesAndAddressesNeedNoServer() {
        for (host in listOf("router", "127.0.0.1")) {
            assertTrue(ask("GET http://$host:${site.port}/ HTTP/1.1\r\n$word\r\n\r\n").startsWith("HTTP/1.1 200"))
        }
        assertTrue(asked.isEmpty())
    }

    @Test
    fun otherAppsCantUseIt() {
        for (request in listOf("GET http://site.test:${site.port}/ HTTP/1.1\r\n\r\n", "POST http://site.test/ HTTP/1.1\r\n$word-\r\n\r\n",
            "CONNECT site.test:443 HTTP/1.1\r\n\r\n")) {
            assertTrue(ask(request).startsWith("HTTP/1.1 407 "))
        }
        assertTrue(ask("GET / HTTP/1.1\r\n$word\r\n\r\n").startsWith("HTTP/1.1 400 "))
        assertTrue(asked.isEmpty() && heard.isEmpty())
    }

    @Test
    fun theSettingsChooseTheServer() {
        assertNull(chosenDns(DNS_AUTO, ""))
        assertNull(chosenDns(CUSTOM, "dns.test"))
        assertEquals("9.9.9.10", chosenDns("quad9", "")?.addresses?.first())
        assertEquals(DnsServer("https://dns.test/q"), chosenDns(CUSTOM, " https://dns.test/q "))
        for (address in listOf("", "dns.test", "http://dns.test/q", "https://", "https://a@dns.test/", "https://dns.test/ q", "https://dns.test/{?dns}")) {
            assertThrows(address, IllegalArgumentException::class.java) { checkDnsServer(address) }
        }
    }

    @Test
    fun questionsAndDamagedAnswers() {
        assertArrayEquals(byteArrayOf(0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1, 'a'.code.toByte(), 2, 'b'.code.toByte(), 'c'.code.toByte(), 0, 0, 28, 0, 1),
            dnsQuery("a.bc", DNS_AAAA))
        assertThrows(DnsException::class.java) { dnsQuery("a..b", DNS_A) }
        val whole = answer(dnsQuery("site.test", DNS_A))
        assertEquals(60, dnsAnswers(whole, DNS_A).second)
        for (size in listOf(0, 5, whole.size - 2)) assertThrows(DnsException::class.java) { dnsAnswers(whole.copyOf(size), DNS_A) }
    }

    @Test
    fun theBarLeavesOutWhatTheLockSays() {
        val shown = mapOf("https://m.site.test/" to "m.site.test", "https://www.site.test/watch?v=1" to "site.test/watch?v=1",
            "https://site.test/a/" to "site.test/a/", "https://site.test" to "site.test", "http://site.test/" to "http://site.test/", "" to "")
        shown.forEach { (address, text) -> assertEquals(text, shownAddress(address)) }
    }

    @Test
    fun theSearchEngineChosenInSettings() {
        assertEquals(SEARCH_PAGE, searchPage("gone", ""))
        assertEquals("https://search.brave.com/search?q=a+b", browseAddress("a b", searchPage("brave", "")))
        assertEquals("https://find.test/?q=a+b&lang=en", browseAddress("a b", searchPage(CUSTOM, "https://find.test/?q=%s&lang=en")))
        assertEquals(SEARCH_PAGE, searchPage(CUSTOM, "find.test"))
        for (address in listOf("", "https://find.test/", "find.test/?q=%s", "javascript:%s", "https://%s.test/")) {
            assertThrows(address, IllegalArgumentException::class.java) { checkSearch(address) }
        }
        assertFalse("%s" in browseAddress("a b"))
    }

    private companion object {
        const val AGENT = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
        val BEFORE: ProxySelector? = ProxySelector.getDefault()
    }
}

/** An HTTP server on this PC that answers one request to a connection: the path, the body, and the headers in; a status and a body out. */
private class TinyServer(private val answer: (String, ByteArray, Map<String, String>) -> Pair<Int, ByteArray>) : Closeable {
    private val server = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    val port: Int get() = server.localPort

    init {
        thread(isDaemon = true) {
            while (!server.isClosed) {
                val client = runCatching { server.accept() }.getOrNull() ?: break
                thread(isDaemon = true) { runCatching { client.use(::serve) } }
            }
        }
    }

    private fun serve(client: Socket) {
        val input = client.getInputStream()
        val head = buildString { while (!endsWith("\r\n\r\n")) append(input.read().also { check(it >= 0) }.toChar()) }.trim().split("\r\n")
        val headers = head.drop(1).associate { it.substringBefore(':').lowercase() to it.substringAfter(':').trim() }
        val body = ByteArray(headers["content-length"]?.toInt() ?: 0).also { java.io.DataInputStream(input).readFully(it) }
        val (status, bytes) = answer(head[0].split(' ')[1], body, headers)
        client.getOutputStream().write("HTTP/1.1 $status OK\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n\r\n".toByteArray() + bytes)
    }

    override fun close() = server.close()
}
