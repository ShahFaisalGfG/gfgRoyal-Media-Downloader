package com.gfgroyal.mediadownloader.engine

import android.content.Context
import android.util.Log
import androidx.javascriptengine.IsolateStartupParameters
import androidx.javascriptengine.JavaScriptIsolate
import androidx.javascriptengine.JavaScriptSandbox
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.concurrent.TimeUnit

/**
 * Runs YouTube's challenge solver in Android's V8 for yt-dlp (see assets/ytdlp-plugin/gfgmd_v8.py).
 * V8 runs in the system WebView's isolated sandbox process, with no access to the app or the network.
 * yt-dlp's plugin reaches it on a loopback port with a random token; both reach only the app's own
 * yt-dlp runs, through their environment ([environment]). On a phone whose WebView has no sandbox,
 * [environment] is empty and yt-dlp uses QuickJS.
 */
class JsSolver(private val context: Context) {
    private val token = ByteArray(24).also(SecureRandom()::nextBytes).joinToString("") { "%02x".format(it) }
    @Volatile private var port = 0
    @Volatile private var sandbox: JavaScriptSandbox? = null
    private val lock = Any()

    /** The variables yt-dlp's plugin needs to reach V8, or none when V8 isn't available. */
    fun environment(): Map<String, String> {
        if (!JavaScriptSandbox.isSupported()) return emptyMap()
        val listening = synchronized(lock) { if (port == 0) listen() else port }
        return if (listening > 0) mapOf("GFGMD_JSC_PORT" to listening.toString(), "GFGMD_JSC_TOKEN" to token) else emptyMap()
    }

    private fun listen(): Int = try {
        // IPv4 loopback by name: Android's getLoopbackAddress() is ::1, which the plugin's 127.0.0.1 can't reach.
        val server = ServerSocket(0, 8, InetAddress.getByAddress(byteArrayOf(127, 0, 0, 1)))
        Thread({ serve(server) }, "js-solver").apply { isDaemon = true; start() }
        server.localPort.also { port = it }
    } catch (error: IOException) {
        Log.w(TAG, "the V8 solver couldn't listen", error)
        0
    }

    private fun serve(server: ServerSocket) {
        while (true) {
            val client = try {
                server.accept()
            } catch (error: IOException) {
                Log.w(TAG, "the V8 solver stopped listening", error)
                synchronized(lock) { port = 0 }
                return
            }
            Thread({ answer(client) }, "js-solver-request").apply { isDaemon = true; start() }
        }
    }

    /** One request: "GFGMD1 <token>\n", the program's length and bytes; the answer is a status, a length, and text. */
    private fun answer(client: Socket) = client.use { socket ->
        socket.soTimeout = READ_TIMEOUT_MS
        val input = DataInputStream(socket.getInputStream().buffered())
        val output = DataOutputStream(socket.getOutputStream().buffered())
        val header = readLine(input)
        if (!MessageDigest.isEqual(header.toByteArray(), "GFGMD1 $token".toByteArray())) return@use // not the app's yt-dlp
        val length = input.readLong()
        if (length !in 1..MAX_PROGRAM_BYTES) return@use
        val program = ByteArray(length.toInt()).also(input::readFully).toString(Charsets.UTF_8)
        val (status, text) = try {
            0 to evaluate(program)
        } catch (error: Exception) {
            Log.w(TAG, "V8 couldn't run the challenge solver", error)
            1 to (error.message ?: error.javaClass.simpleName)
        }
        val bytes = text.toByteArray(Charsets.UTF_8)
        output.writeByte(status)
        output.writeLong(bytes.size.toLong())
        output.write(bytes)
        output.flush()
    }

    private fun readLine(input: DataInputStream): String {
        val line = StringBuilder()
        while (line.length < MAX_HEADER) {
            val char = input.readByte().toInt()
            if (char == '\n'.code) break
            line.append(char.toChar())
        }
        return line.toString()
    }

    /**
     * Run [program] in a fresh V8 isolate and return its last expression's value. A sandbox that can't
     * take megabytes in one call gets the program in pieces, as text joined inside V8, which then runs it.
     */
    private fun evaluate(program: String): String {
        val box = connect()
        val parameters = IsolateStartupParameters().apply {
            if (box.isFeatureSupported(JavaScriptSandbox.JS_FEATURE_ISOLATE_MAX_HEAP_SIZE)) maxHeapSizeBytes = MAX_HEAP_BYTES
        }
        val isolate = box.createIsolate(parameters)
        try {
            val started = System.nanoTime()
            val whole = box.isFeatureSupported(JavaScriptSandbox.JS_FEATURE_EVALUATE_WITHOUT_TRANSACTION_LIMIT) ||
                program.length <= CHUNK_CHARS
            val result = if (whole) {
                run(isolate, program)
            } else {
                run(isolate, "var __gfgmdSource = ''; 0")
                var start = 0
                while (start < program.length) {
                    val end = minOf(start + CHUNK_CHARS, program.length)
                    run(isolate, "__gfgmdSource += ${jsString(program, start, end)}; 0") // answer 0, not the text so far
                    start = end
                }
                run(isolate, "(0, eval)(__gfgmdSource)") // global eval: the program runs as a script would
            }
            Log.i(TAG, "solved YouTube's challenge in ${(System.nanoTime() - started) / 1_000_000} ms")
            return result
        } finally {
            isolate.close()
        }
    }

    /**
     * The text from [start] to [end] as a JavaScript string literal in plain ASCII: anything else is a
     * \uXXXX escape, which old sandboxes pass through intact (and which keeps a character's halves whole).
     */
    private fun jsString(text: String, start: Int, end: Int): String = buildString((end - start) * 11 / 10 + 2) {
        append('"')
        for (index in start until end) {
            val char = text[index]
            when {
                char == '"' || char == '\\' -> append('\\').append(char)
                char.code in 0x20..0x7e -> append(char)
                else -> append("\\u").append("%04x".format(char.code))
            }
        }
        append('"')
    }

    private fun run(isolate: JavaScriptIsolate, code: String): String =
        isolate.evaluateJavaScriptAsync(code).get(EVALUATE_TIMEOUT_S, TimeUnit.SECONDS)

    /** The WebView sandbox, connected on first use and kept while the app runs. */
    private fun connect(): JavaScriptSandbox = synchronized(lock) {
        sandbox ?: JavaScriptSandbox.createConnectedInstanceAsync(context.applicationContext)
            .get(CONNECT_TIMEOUT_S, TimeUnit.SECONDS).also { sandbox = it }
    }

    private companion object {
        const val TAG = "JsSolver"
        const val MAX_HEADER = 128
        const val MAX_PROGRAM_BYTES = 32L * 1024 * 1024
        // A call to an older sandbox carries little (its answer too, so each piece answers 0); pieces of
        // this many characters pass it. YouTube's player is megabytes, so it goes in pieces there.
        const val CHUNK_CHARS = 32 * 1024
        const val MAX_HEAP_BYTES = 512L * 1024 * 1024
        const val READ_TIMEOUT_MS = 30_000
        const val CONNECT_TIMEOUT_S = 20L
        const val EVALUATE_TIMEOUT_S = 80L
    }
}
