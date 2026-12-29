package com.gfgroyal.mediadownloader.core

import java.net.IDN
import java.net.InetAddress
import java.net.URI
import java.net.URISyntaxException
import java.nio.BufferUnderflowException
import java.nio.ByteBuffer

// The DNS server chosen in Settings (the desktop's core/secure_dns.py): which one, and its questions and
// answers as RFC 8484 sends them. engine/SecureDns.kt asks them.

const val DNS_AUTO = "auto"
const val CUSTOM = "custom"
const val DNS_A = 1
const val DNS_AAAA = 28
/** The longest an address is remembered, in seconds. */
const val DNS_KEEP_S = 3600

/** The choices, in order. None of them blocks anything itself. */
val DNS_OPTIONS = listOf(DNS_AUTO to "Automatic", "cloudflare" to "Cloudflare", "google" to "Google", "quad9" to "Quad9 (unfiltered)",
    "adguard" to "AdGuard (unfiltered)", "mullvad" to "Mullvad", CUSTOM to "Custom")

/** A DNS server reached over HTTPS, with its own [addresses] where they are known, so that finding it doesn't depend on the DNS it replaces. */
data class DnsServer(val url: String, val addresses: List<String> = emptyList())

private val DNS_SERVERS = mapOf(
    "cloudflare" to DnsServer("https://cloudflare-dns.com/dns-query", listOf("1.1.1.1", "1.0.0.1")),
    "google" to DnsServer("https://dns.google/dns-query", listOf("8.8.8.8", "8.8.4.4")),
    "quad9" to DnsServer("https://dns10.quad9.net/dns-query", listOf("9.9.9.10", "149.112.112.10")),
    "adguard" to DnsServer("https://unfiltered.adguard-dns.com/dns-query", listOf("94.140.14.140", "94.140.14.141")),
    "mullvad" to DnsServer("https://dns.mullvad.net/dns-query", listOf("194.242.2.2")),
)

/** The chosen DNS server didn't answer, or not as a DNS server does. */
class DnsException(message: String, cause: Throwable? = null) : java.io.IOException(message, cause)

/** A DNS server's address without surrounding spaces, or throw IllegalArgumentException when it can't be one. */
fun checkDnsServer(typed: String): String {
    val url = typed.trim()
    val parts = try {
        URI(url)
    } catch (_: URISyntaxException) {
        null
    }
    require(parts != null && parts.scheme == "https" && !parts.host.isNullOrEmpty() && parts.userInfo == null && parts.port != 0 && parts.port <= 65_535 &&
        url.length <= 500 && url.all { it in '!'..'~' }) { "Type an address that starts with https://, such as https://dns.example/dns-query." }
    return url
}

/** The server a choice in Settings means; null for the phone's own DNS. */
fun chosenDns(code: String, custom: String): DnsServer? =
    if (code == CUSTOM) runCatching { DnsServer(checkDnsServer(custom)) }.getOrNull() else DNS_SERVERS[code]

private val HOME_NAMES = listOf(".local", ".lan", ".home", ".internal", ".home.arpa", ".localhost")

/** Whether a name is one of the home network's or the phone's own, which no DNS server on the internet knows. */
fun isHomeName(host: String): Boolean = '.' !in host || HOME_NAMES.any { host.lowercase().endsWith(it) }

/** A DNS question (RFC 1035) for a name's addresses of one kind. */
fun dnsQuery(name: String, kind: Int): ByteArray {
    val labels = try {
        IDN.toASCII(name, IDN.ALLOW_UNASSIGNED).split('.').map { it.toByteArray(Charsets.US_ASCII) }
    } catch (error: IllegalArgumentException) {
        throw DnsException("$name is no server's name", error)
    }
    if (labels.any { it.size !in 1..63 }) throw DnsException("$name is no server's name")
    val question = ByteBuffer.allocate(12 + labels.sumOf { it.size + 1 } + 5)
    question.putShort(0).putShort(0x0100).putShort(1).putShort(0).putShort(0).putShort(0)
    labels.forEach { question.put(it.size.toByte()).put(it) }
    return question.put(0).putShort(kind.toShort()).putShort(1).array()
}

/** The addresses in a server's answer, and for how many seconds they hold. */
fun dnsAnswers(message: ByteArray, kind: Int): Pair<List<InetAddress>, Int> {
    val answer = ByteBuffer.wrap(message)
    fun number(): Int = answer.short.toInt() and 0xFFFF
    fun skipName() {
        while (true) {
            val size = answer.get().toInt() and 0xFF
            if (size == 0) return
            if (size >= 0xC0) { // the rest is elsewhere in the message
                answer.get()
                return
            }
            answer.position(answer.position() + size)
        }
    }
    try {
        number()
        val flags = number()
        val code = flags and 0xF
        if (flags and 0x8000 == 0 || code != 0 && code != 3) throw DnsException("it couldn't look the name up (code $code)") // 3: there is no such name
        val questions = number()
        val count = number()
        answer.position(12)
        repeat(questions) {
            skipName()
            answer.position(answer.position() + 4)
        }
        val found = mutableListOf<InetAddress>()
        var keep = DNS_KEEP_S
        repeat(count) {
            skipName()
            val what = number()
            number()
            keep = minOf(keep.toLong(), answer.int.toLong() and 0xFFFFFFFFL).toInt()
            val data = ByteArray(number())
            answer.get(data)
            if (what == kind) found += InetAddress.getByAddress(data)
        }
        return found to keep
    } catch (error: BufferUnderflowException) {
        throw DnsException("it didn't answer as a DNS server does", error)
    } catch (error: IllegalArgumentException) {
        throw DnsException("it didn't answer as a DNS server does", error)
    } catch (error: java.net.UnknownHostException) {
        throw DnsException("it didn't answer as a DNS server does", error)
    }
}
