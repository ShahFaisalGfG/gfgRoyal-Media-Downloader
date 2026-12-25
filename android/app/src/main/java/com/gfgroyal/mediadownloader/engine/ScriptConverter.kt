package com.gfgroyal.mediadownloader.engine

import android.annotation.SuppressLint
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.webkit.ConsoleMessage
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException

/**
 * Turns uBlock Origin's page scripts, which are modules of functions, into the list the blocking engine reads.
 * Only a JavaScript engine can load them, so `assets/scripts.html` does it in a WebView that is never shown and
 * reaches nothing but the unpacked files.
 */
class ScriptConverter(private val context: Context) {
    @SuppressLint("SetJavaScriptEnabled")
    suspend fun convert(unpacked: File): String = withContext(Dispatchers.Main) {
        val done = CompletableDeferred<String>()
        val view = try {
            WebView(context)
        } catch (error: RuntimeException) {
            throw IOException("WebView can't start", error)
        }
        try {
            view.settings.javaScriptEnabled = true
            view.settings.allowFileAccess = false
            view.settings.allowContentAccess = false
            view.addJavascriptInterface(Answer(done), "answer")
            view.webChromeClient = object : WebChromeClient() {
                override fun onConsoleMessage(message: ConsoleMessage): Boolean = true
            }
            view.webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse = serve(unpacked, request.url.toString())
            }
            view.loadUrl("$HOME/scripts.html")
            val scripts = withTimeoutOrNull(LIMIT_MS) { done.await() } ?: throw IOException("uBlock Origin's scripts took too long to read")
            // It has well over a hundred: far fewer means that its format has changed.
            if (scripts.length < MIN_LENGTH) throw IOException("uBlock Origin's scripts couldn't be read")
            scripts
        } finally {
            view.destroy()
        }
    }

    private fun serve(unpacked: File, address: String): WebResourceResponse {
        val path = address.substringBefore('?').removePrefix("$HOME/")
        val file = File(unpacked, path)
        val content = when {
            !address.startsWith("$HOME/") || ".." in path -> null
            path == "scripts.html" -> context.assets.open(path)
            file.isFile -> file.inputStream()
            else -> null
        } ?: return WebResourceResponse("text/plain", "utf-8", 404, "Not found", emptyMap(), ByteArrayInputStream(ByteArray(0)))
        val type = when (path.substringAfterLast('.')) {
            "html" -> "text/html"
            "js" -> "text/javascript"
            else -> "application/octet-stream"
        }
        return WebResourceResponse(type, "utf-8", content)
    }

    private class Answer(private val done: CompletableDeferred<String>) {
        @JavascriptInterface
        fun give(scripts: String) {
            Handler(Looper.getMainLooper()).post { done.complete(scripts) }
        }
    }

    private companion object {
        const val HOME = "https://scripts.invalid"
        const val LIMIT_MS = 60_000L
        const val MIN_LENGTH = 100_000
    }
}
