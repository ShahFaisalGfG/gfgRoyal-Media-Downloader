package com.gfgroyal.mediadownloader.browser

import android.annotation.SuppressLint
import android.os.Handler
import android.os.Looper
import android.webkit.HttpAuthHandler
import androidx.webkit.ProxyConfig
import androidx.webkit.ProxyController
import androidx.webkit.WebViewFeature
import com.gfgroyal.mediadownloader.engine.DnsRelay
import com.gfgroyal.mediadownloader.engine.SecureDns

/**
 * How WebView's pages reach their sites: through the app's relay while a DNS server is chosen in Settings,
 * and by themselves otherwise. For the main thread, like WebView.
 */
class WebRoute(private val dns: SecureDns) {
    private val main = Handler(Looper.getMainLooper())
    private var used = 0 // the relay's port that WebView goes through; 0 for none
    private var changing = false
    private val waiting = mutableListOf<(Boolean) -> Unit>()

    /** Whether WebView goes the way Settings says already. */
    val settled: Boolean get() = !changing && used == port()

    /** Have WebView go the way Settings says, then run [done], at once when it does; with false when it can't. */
    @SuppressLint("RequiresFeature") // it is asked for below
    fun settle(done: (Boolean) -> Unit) {
        if (settled) return done(true)
        waiting += done
        if (changing) return
        if (!BrowserProfiles.supports(WebViewFeature.PROXY_OVERRIDE)) return finish(false)
        changing = true
        val port = port()
        val changed = Runnable {
            used = port
            changing = false
            if (settled) finish(true) else settle {}
        }
        if (port == 0) ProxyController.getInstance().clearProxyOverride(main::post, changed)
        else ProxyController.getInstance().setProxyOverride(ProxyConfig.Builder().addProxyRule("${DnsRelay.HOST}:$port").build(), main::post, changed)
    }

    /** Give the relay its word when that is what asks for one; false when it is a site. */
    fun authorize(handler: HttpAuthHandler, host: String, realm: String): Boolean {
        val relay = dns.relay() ?: return false
        if (host.substringBefore(':') != DnsRelay.HOST || realm != DnsRelay.USER || !handler.useHttpAuthUsernamePassword()) return false
        handler.proceed(DnsRelay.USER, relay.word)
        return true
    }

    /** Whether the chosen DNS server is why [host] didn't open. */
    fun dnsFailed(host: String): Boolean = dns.relay()?.failedFor(host) == true

    private fun port(): Int = dns.relay()?.port ?: 0

    private fun finish(able: Boolean) {
        val done = waiting.toList()
        waiting.clear()
        done.forEach { it(able) }
    }

    companion object {
        const val UNABLE = "Update Android System WebView to use the DNS server chosen in Settings."
    }
}
