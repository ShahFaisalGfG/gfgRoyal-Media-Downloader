package com.gfgroyal.mediadownloader.browser

import android.annotation.SuppressLint
import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import androidx.webkit.ScriptHandler
import androidx.webkit.WebViewCompat
import com.gfgroyal.mediadownloader.core.text
import com.gfgroyal.mediadownloader.engine.Blocker
import com.gfgroyal.mediadownloader.engine.PageRules
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * The ad blocking of one page: what it may ask for, the scripts that run before its own, and what is hidden on
 * it. WebView asks from threads of its own, and takes scripts on the main one. [scripts] tells whether it can
 * run them at all; an old WebView only has its requests checked.
 */
@SuppressLint("RequiresFeature") // the page asks for it, as scripts
class PageBlocker(private val view: WebView, private val blocker: Blocker, private val private: Boolean, private val scripts: Boolean) {
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var page = ""
    private val added = mutableListOf<ScriptHandler>() // for the open page and its frames; for the main thread
    private val rules = ConcurrentHashMap<String, PageRules>() // by origin

    init {
        if (scripts) {
            WebViewCompat.addWebMessageListener(view, PORT, ANY) { _, message, origin, _, reply -> reply.postMessage(hidden(message.data.orEmpty(), origin)) }
            WebViewCompat.addDocumentStartJavaScript(view, generalScript(view.context), ANY)
        }
    }

    /** What to answer a request with instead of letting the page ask for it; null to let it pass. */
    fun answer(request: WebResourceRequest): WebResourceResponse? {
        val address = request.url.toString()
        if (request.isForMainFrame) {
            leadTo(address)
            return null
        }
        if (!blocker.blocks(hostOf(page), private)) return null
        blocker.stop(request, page)?.let { return it }
        val accept = request.requestHeaders.orEmpty().entries.firstOrNull { it.key.equals("accept", ignoreCase = true) }?.value.orEmpty()
        if ("text/html" in accept) prepare(address, isPage = false)
        return null
    }

    /** The page is to be another one, which its address may still redirect from. */
    fun leadTo(address: String) {
        page = address
        onMain {
            added.forEach { it.remove() }
            added.clear()
        }
        rules.clear()
        if (blocker.blocks(hostOf(address), private)) prepare(address, isPage = true)
    }

    /** The page that opened, whose address says which sites are strangers to it. */
    fun opened(address: String) {
        page = address
    }

    /** Have the scripts for [address] run when it opens, as the page or in a frame of it. */
    private fun prepare(address: String, isPage: Boolean) {
        val origin = originOf(address)
        if (!scripts || origin.isEmpty()) return
        val found = blocker.rules(address) ?: return
        if (!isPage && rules.size >= MAX_FRAMES) return
        if (rules.put(origin, found) != null && !isPage) return // a frame of that site is ready already
        if (found.script.isEmpty() && found.hide.isEmpty()) return
        val script = pageScript(view.context).replace("IS_PAGE", "$isPage").replace("STYLE", JsonPrimitive(found.hide.joinToString("\n") { "$it{display:none!important}" }).toString())
            .replace("SCRIPTS", found.script)
        onMain {
            try {
                added += WebViewCompat.addDocumentStartJavaScript(view, script, setOf(origin))
            } catch (error: IllegalArgumentException) {
                Log.w("PageBlocker", "a page's scripts weren't put in: ${error.message}")
            }
        }
    }

    /** Which of the classes and IDs a frame has just told of are hidden there: selectors, or "" for none, or [NOTHING] for none ever. */
    private fun hidden(told: String, origin: Uri): String {
        if (!blocker.blocks(hostOf(page), private)) return NOTHING
        val here = originOf(origin.toString())
        val found = rules[here] ?: blocker.rules("$here/")?.also { rules[here] = it } ?: return NOTHING
        if (!found.general) return NOTHING
        val names = try {
            Json.parseToJsonElement(told) as? JsonObject
        } catch (error: SerializationException) {
            null
        } ?: return ""
        fun list(name: String) = (names[name] as? JsonArray).orEmpty().map { it.text() }
        return blocker.hide(list("classes"), list("ids"), found.except).joinToString("\n")
    }

    /** Run [work] on the main thread, and wait for it on another: the page must not open before its scripts are there. */
    private fun onMain(work: () -> Unit) {
        if (Looper.myLooper() == Looper.getMainLooper()) return work()
        val done = CountDownLatch(1)
        main.post {
            try {
                work()
            } finally {
                done.countDown()
            }
        }
        done.await(WAIT_MS, TimeUnit.MILLISECONDS)
    }

    private companion object {
        const val PORT = "blockPort"
        const val NOTHING = "!"
        const val WAIT_MS = 1000L
        const val MAX_FRAMES = 30
        val ANY = setOf("*")

        @Volatile private var kept: List<String>? = null

        /** The two parts of `assets/block.js`. */
        private fun parts(context: Context): List<String> = kept ?: context.assets.open("block.js").bufferedReader().use { it.readText() }
            .split("// ---- For one page or frame ----").also { kept = it }

        private fun generalScript(context: Context) = parts(context)[0]
        private fun pageScript(context: Context) = parts(context)[1]

        fun originOf(address: String): String = Uri.parse(address).let { uri ->
            val host = uri.host.orEmpty()
            if (host.isEmpty() || uri.scheme !in setOf("https", "http")) "" else "${uri.scheme}://$host" + if (uri.port >= 0) ":${uri.port}" else ""
        }
    }
}
