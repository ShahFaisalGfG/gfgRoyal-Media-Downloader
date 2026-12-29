package com.gfgroyal.mediadownloader.browser

import android.annotation.SuppressLint
import android.content.Context
import android.content.MutableContextWrapper
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.net.http.SslError
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.Message
import android.security.NetworkSecurityPolicy
import android.util.TypedValue
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputConnection
import android.webkit.ConsoleMessage
import android.webkit.HttpAuthHandler
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.SslErrorHandler
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.core.graphics.createBitmap
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebSettingsCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.gfgroyal.mediadownloader.core.PagePlayer
import com.gfgroyal.mediadownloader.core.PageRequest
import com.gfgroyal.mediadownloader.core.PageRequests
import com.gfgroyal.mediadownloader.core.readWord
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.engine.Blocker
import com.gfgroyal.mediadownloader.engine.DnsRelay
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.withTimeoutOrNull
import java.io.ByteArrayInputStream

/** What the open page does, told on the main thread. */
interface PageEvents {
    /** A page was asked for at [address]; what was wrong with the last one no longer counts. */
    fun asked(address: String)
    /** Another page took the last one's place. */
    fun opened(address: String)
    /** The page's address changed, with or without another page. */
    fun moved(address: String)
    fun titled(title: String)
    fun loaded(percent: Int)
    /** The page has something to show. */
    fun drawn()
    fun failed(reason: String)
    /** A video of the page was started, or none that was is left. */
    fun playing(some: Boolean)
    /** The button on one of the page's videos was pressed. */
    fun pressed(player: PagePlayer)
    /** A link or a script the user touched wants a window of its own. */
    fun windowAsked(address: String)
    /** The user held a link down. */
    fun linkHeld(link: HeldLink)
    /** The page offers a file to save. */
    fun fileOffered(address: String, type: String)
    /** A video fills the screen in [content], or no longer does (null). */
    fun fullScreen(content: View?)
    /** The page's process ended, and the page with it. */
    fun stopped()
}

/**
 * One open page: a WebView with its profile, which notes the lists and media files the page asks for. It
 * reaches no other app, no file of the phone, and none of the phone's sensors, and it outlives the window
 * it is shown in ([showIn]) so that the page stays while the phone is turned.
 */
@SuppressLint("SetJavaScriptEnabled", "RequiresFeature") // web pages need scripts; BrowserProfiles.supports asks for the features
class WebPage(window: Context, private val profiles: BrowserProfiles, private val data: BrowserProfiles.Data, private val private: Boolean,
              private val route: WebRoute, private val blocker: Blocker,
              /** Whether pages that forbid zooming are zoomed too. */
              private val zooms: () -> Boolean, private val events: PageEvents) {
    private val main = Handler(Looper.getMainLooper())
    private val window = MutableContextWrapper(window)
    val view: WebView = PageView(this.window, private)

    // What the page asked for, and what the one replacing it does until it is shown: WebView tells of its
    // requests, on threads of its own, before it says that the page has changed.
    @Volatile private var asked = PageRequests()
    @Volatile private var next: PageRequests? = null

    // The page's frames, which each answer for their own players.
    private val frames = mutableListOf<JavaScriptReplyProxy>()
    private val told = Channel<String>(Channel.UNLIMITED)
    private val playing = mutableSetOf<JavaScriptReplyProxy>() // those with a video that was started
    private val script = pageScript(window)

    /** Whether the page can tell of its videos by itself, and carry their buttons; an old WebView has no way to. */
    val speaks = BrowserProfiles.supports(WebViewFeature.WEB_MESSAGE_LISTENER) && BrowserProfiles.supports(WebViewFeature.DOCUMENT_START_SCRIPT)
    private val blocking: PageBlocker
    private var leaveFullScreen: WebChromeClient.CustomViewCallback? = null
    private var closed = false

    val userAgent: String
    val requests: List<PageRequest> get() = asked.all()

    init {
        profiles.use(view, data)
        view.layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        view.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            useWideViewPort = true
            loadWithOverviewMode = true
            builtInZoomControls = true
            displayZoomControls = false
            allowFileAccess = false
            allowContentAccess = false
            setGeolocationEnabled(false)
            setSupportMultipleWindows(true) // so a link that opens a window is told of; scripts can't open one by themselves
            identifyAsChromium(this)
        }
        followTheme()
        userAgent = view.settings.userAgentString
        data.cookies.setAcceptCookie(true)
        data.cookies.setAcceptThirdPartyCookies(view, true) // a player in a frame has its own site's session
        view.webViewClient = Client()
        view.webChromeClient = Chrome()
        view.setDownloadListener { address, _, _, type, _ ->
            blocking.opened(view.url.orEmpty()) // the page is still the one before
            events.fileOffered(address, type.orEmpty())
        }
        if (private) view.importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS
        view.setOnLongClickListener { holdLink() }
        listenToFrames()
        blocking = PageBlocker(view, blocker, private, scripts = speaks)
    }

    // ── Driving the page ─────────────────────────────────────────────────────

    fun open(address: String) = route.settle { able ->
        if (!able && !closed) events.failed(WebRoute.UNABLE)
        if (able) blocker.whenSettled {
            if (closed) return@whenSettled
            blocking.leadTo(secured(address))
            view.loadUrl(secured(address))
        }
    }

    /** Let the page be zoomed, also when it forbids that; it stays so until it is loaded again. */
    fun allowZoom() = view.evaluateJavascript(ZOOM_SCRIPT, null)

    /** Stop loading, or load the page again. */
    fun reload(loading: Boolean) = if (loading) view.stopLoading() else view.reload()

    /** Keep the pages this tab has been on in [into], or go back to where they were left; false when that can't be done. */
    fun save(into: Bundle): Boolean = view.saveState(into) != null

    fun restore(from: Bundle): Boolean = route.settled && blocker.settled && view.restoreState(from) != null

    /** What the page looks like now, small; null before it has a size. */
    fun picture(): Bitmap? {
        if (view.width <= 0 || view.height <= 0) return null
        val scale = PICTURE_WIDTH / view.width.toFloat()
        val height = minOf(view.height * scale, PICTURE_WIDTH * 1.25f).toInt().coerceAtLeast(1)
        return createBitmap(PICTURE_WIDTH, height, Bitmap.Config.RGB_565).also { picture ->
            val canvas = Canvas(picture)
            canvas.drawColor(Color.WHITE)
            canvas.scale(scale, scale)
            canvas.translate(-view.scrollX.toFloat(), -view.scrollY.toFloat())
            view.draw(canvas)
        }
    }

    /** Tell of the link under the finger; false leaves the hold to the page, to select its text. */
    private fun holdLink(): Boolean {
        val type = view.hitTestResult.type
        if (type != WebView.HitTestResult.SRC_ANCHOR_TYPE && type != WebView.HitTestResult.SRC_IMAGE_ANCHOR_TYPE) return false
        view.requestFocusNodeHref(Handler(Looper.getMainLooper()) { message ->
            val address = message.data.getString("url").orEmpty()
            if (address.startsWith("https://") || address.startsWith("http://")) {
                events.linkHeld(HeldLink(address, message.data.getString("title").orEmpty().trim()))
            }
            true
        }.obtainMessage())
        return true
    }

    /** The window the page's own menus and dialogs open in. */
    fun showIn(context: Context) {
        window.baseContext = context
        followTheme()
    }

    /**
     * Sites with a dark look of their own take light or dark from the window's theme, which WebView reads again
     * when a setting changes; WebView darkens the pages of the others.
     */
    private fun followTheme() {
        val light = TypedValue().let { !window.theme.resolveAttribute(android.R.attr.isLightTheme, it, true) || it.data != 0 }
        if (BrowserProfiles.supports(WebViewFeature.ALGORITHMIC_DARKENING)) WebSettingsCompat.setAlgorithmicDarkeningAllowed(view.settings, !light)
    }

    fun leaveFullScreen() {
        leaveFullScreen?.onCustomViewHidden()
    }

    /** The cookies the browser would send to [address], as one header. */
    fun cookies(address: String): String = data.cookies.getCookie(address).orEmpty()

    /** Note a file the page offered to save, as one it asked for. */
    fun addFile(address: String, referer: String) {
        asked.add(address, referer, ranged = true)
    }

    /**
     * What the page and its frames say of their players, for [com.gfgroyal.mediadownloader.core.readPlayers]. For an [unplayed]
     * page, one opened only to read it, the page itself also tells the lists it names, for [com.gfgroyal.mediadownloader.core.readNamed].
     */
    suspend fun players(unplayed: Boolean = false): List<String> {
        val answers = mutableListOf<String>()
        val page = CompletableDeferred<String>()
        view.evaluateJavascript("($script)()($unplayed)") { page.complete(it.orEmpty()) }
        withTimeoutOrNull(ANSWER_MS) { answers += page.await() }
        while (told.tryReceive().isSuccess) Unit // late answers to the last question
        frames.forEach { it.postMessage("") }
        // A frame the page has removed doesn't answer.
        withTimeoutOrNull(FRAMES_ANSWER_MS) { repeat(frames.size) { answers += told.receive() } }
        return answers
    }

    /** Forget the profile's cookies, site data, and cache, then run [done]. */
    fun clearData(done: () -> Unit) {
        view.clearCache(true)
        profiles.clear(data, done)
    }

    /** End the page. */
    fun close() {
        closed = true
        leaveFullScreen()
        (view.parent as? ViewGroup)?.removeView(view)
        view.stopLoading()
        if (private) view.clearCache(true)
        frames.clear()
        view.destroy()
    }

    // ── What the page asks for ───────────────────────────────────────────────

    /** Note what the page, or a worker of its site, asks for. */
    fun note(request: WebResourceRequest) {
        val headers = request.requestHeaders.orEmpty().mapKeys { it.key.lowercase() }
        val address = request.url.toString()
        val coming = next
        fun PageRequests.note() = add(address, headers["referer"].orEmpty(), headers["origin"].orEmpty(), "range" in headers)
        // Until the next page is shown, a request can be either's.
        asked.note()
        coming?.note()
    }

    private fun listenToFrames() {
        if (!speaks) return
        WebViewCompat.addWebMessageListener(view, FRAME_PORT, ANY_ORIGIN) { _, message, _, isPage, reply ->
            // A frame says "" to be known, then answers each question. What starts with "!" it says by itself.
            val said = message.data.orEmpty()
            if (said.startsWith("!")) heard(said.substring(1), reply)
            else if (!isPage) if (said.isEmpty()) frames += reply else told.trySend(said)
        }
        WebViewCompat.addDocumentStartJavaScript(view, FRAME_SCRIPT.replace(SCRIPT_PLACE, script), ANY_ORIGIN)
    }

    private fun heard(text: String, frame: JavaScriptReplyProxy) {
        val word = readWord(text)
        if (word.playing != null) {
            if (word.playing) playing += frame else playing -= frame
            events.playing(playing.isNotEmpty())
        }
        word.pressed?.let(events::pressed)
    }

    /** An address as it is opened: this app's builds refuse plain HTTP, and most sites answer to HTTPS too. */
    private fun secured(address: String): String {
        val parts = urlSplit(address)
        val refused = parts.scheme == "http" && !NetworkSecurityPolicy.getInstance().isCleartextTrafficPermitted(parts.hostname)
        return if (refused) "https" + address.substring(4) else address
    }

    private inner class Client : WebViewClient() {
        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
            if (request.isForMainFrame) {
                next = PageRequests()
                main.post { events.asked(request.url.toString()) }
            }
            blocking.answer(request)?.let { return it }
            note(request)
            return null
        }

        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            val address = request.url.toString()
            val scheme = request.url.scheme.orEmpty().lowercase()
            if (request.isForMainFrame && secured(address) != address) {
                view.loadUrl(secured(address))
                return true
            }
            if (scheme !in WEB_SCHEMES) return true // a link into another app isn't followed
            // A redirect isn't asked for in shouldInterceptRequest.
            if (request.isForMainFrame) blocking.leadTo(address)
            return false
        }

        override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) {
            blocking.opened(url)
            asked = next ?: PageRequests()
            next = null
            frames.clear()
            playing.clear()
            events.opened(url)
        }

        override fun doUpdateVisitedHistory(view: WebView, url: String, isReload: Boolean) = events.moved(url)

        override fun onPageCommitVisible(view: WebView, url: String) {
            if (zooms()) allowZoom()
            events.drawn()
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (request.isForMainFrame) events.failed(if (route.dnsFailed(request.url.host.orEmpty())) DnsRelay.DNS_SILENT else reasonFor(error.errorCode))
        }

        override fun onReceivedHttpAuthRequest(view: WebView, handler: HttpAuthHandler, host: String, realm: String) {
            if (!route.authorize(handler, host, realm)) super.onReceivedHttpAuthRequest(view, handler, host, realm)
        }

        override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) {
            handler.cancel()
            // Told for an open page's pictures and scripts too, which are only left out.
            if (next != null) events.failed(NOT_SECURE)
        }

        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            events.stopped()
            return true // or Android would end the app
        }
    }

    private inner class Chrome : WebChromeClient() {
        // Android's own is a large grey play sign, which would fill a video that is still loading.
        override fun getDefaultVideoPoster(): Bitmap = Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888)

        override fun onProgressChanged(view: WebView, newProgress: Int) = events.loaded(newProgress)

        override fun onReceivedTitle(view: WebView, title: String?) {
            // A page without a title gets its address for one.
            if (title != null && !view.url.orEmpty().endsWith(title)) events.titled(title)
        }

        override fun onShowCustomView(content: View, callback: CustomViewCallback) {
            leaveFullScreen = callback
            events.fullScreen(content)
        }

        override fun onHideCustomView() {
            leaveFullScreen = null
            events.fullScreen(null)
        }

        override fun onCreateWindow(view: WebView, isDialog: Boolean, isUserGesture: Boolean, resultMsg: Message): Boolean {
            if (!isUserGesture) return false
            val transport = resultMsg.obj as? WebView.WebViewTransport ?: return false
            transport.webView = newWindow()
            resultMsg.sendToTarget()
            return true
        }

        override fun onPermissionRequest(request: PermissionRequest) {
            // Copy-protected videos play in Normal, as in Chrome; the camera and the microphone are never given.
            val protected = PermissionRequest.RESOURCE_PROTECTED_MEDIA_ID
            if (!private && protected in request.resources) request.grant(arrayOf(protected)) else request.deny()
        }

        // Android would write the page's messages, with its address, in the phone's log.
        override fun onConsoleMessage(message: ConsoleMessage): Boolean = true
    }

    /** A window a link opens, which only tells where the link leads: nothing is loaded in it. */
    private fun newWindow(): WebView {
        val probe = WebView(window)
        profiles.use(probe, data)
        var over = false
        fun end(address: String = "") {
            if (over) return
            over = true
            main.post { probe.destroy() }
            if (address.isNotEmpty()) events.windowAsked(address)
        }
        fun lead(address: String) {
            if (address.startsWith("https://") || address.startsWith("http://")) main.post { end(address) }
        }
        probe.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
                if (request.isForMainFrame) lead(request.url.toString())
                return WebResourceResponse("text/plain", "utf-8", ByteArrayInputStream(ByteArray(0)))
            }

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean = true.also { lead(request.url.toString()) }

            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean = true.also { end() }
        }
        main.postDelayed(::end, WINDOW_MS)
        return probe
    }

    private companion object {
        // A page that doesn't answer for its players is read without them.
        const val ANSWER_MS = 4000L
        const val FRAMES_ANSWER_MS = 700L
        const val WINDOW_MS = 5000L
        const val PICTURE_WIDTH = 420
        val WEB_SCHEMES = setOf("https", "http", "about", "data", "blob")
        val ANY_ORIGIN = setOf("*")
        const val FRAME_PORT = "framePort"
        const val SCRIPT_PLACE = "PAGE_SCRIPT"
        /** Runs in every frame before its own scripts, which never see the port it answers through. */
        const val FRAME_SCRIPT = """(() => {
          const port = window.$FRAME_PORT;
          if (!port) return;
          delete window.$FRAME_PORT;
          const ask = ($SCRIPT_PLACE)(text => port.postMessage('!' + text), true);
          if (window === window.top) return;
          port.onmessage = () => port.postMessage(JSON.stringify(ask()));
          port.postMessage('');
        })()"""

        /** Takes the limits out of the page's viewport, which the page may set again, and lets fingers pinch it. */
        const val ZOOM_SCRIPT = """(() => {
          if (!document.head || document.documentElement.dataset.zooms) return;
          document.documentElement.dataset.zooms = 'on';
          const free = () => document.head.querySelectorAll('meta[name="viewport" i]').forEach(meta => {
            const open = meta.content.replace(/(?:user-scalable|maximum-scale)\s*=\s*[^\s,;]*[\s,;]*/gi, '');
            if (open !== meta.content) meta.content = open;
          });
          free();
          new MutationObserver(free).observe(document.head, { childList: true, subtree: true, attributes: true, attributeFilter: ['content'] });
          for (const part of [document.documentElement, document.body]) if (part) part.style.setProperty('touch-action', 'auto', 'important');
          // A page that stands still keeps refusing the pinch until its body is drawn again.
          const look = document.body && document.body.style;
          if (!look) return;
          const was = look.isolation;
          look.isolation = 'isolate';
          requestAnimationFrame(() => requestAnimationFrame(() => { look.isolation = was; }));
        })()"""

        @Volatile private var kept: String? = null

        /** The script that finds a page's players and puts a button on its videos. */
        fun pageScript(context: Context): String = kept ?: context.assets.open("page.js").bufferedReader().use { it.readText() }.also { kept = it }

        const val NOT_SECURE = "This site's certificate isn't valid, so the connection isn't private."

        fun reasonFor(code: Int): String = when (code) {
            WebViewClient.ERROR_HOST_LOOKUP -> "The site can't be found. Check the address and your connection."
            WebViewClient.ERROR_CONNECT, WebViewClient.ERROR_IO -> "The site can't be reached. Check your connection."
            WebViewClient.ERROR_TIMEOUT -> "The site took too long to answer."
            WebViewClient.ERROR_FAILED_SSL_HANDSHAKE -> NOT_SECURE
            WebViewClient.ERROR_REDIRECT_LOOP -> "The site sends this page round in circles."
            WebViewClient.ERROR_UNSAFE_RESOURCE -> "Google Safe Browsing lists this page as dangerous."
            else -> "The site didn't send this page."
        }
    }
}

/** A WebView that tells how far its page scrolls, and whose keyboard doesn't learn from what is typed in an Incognito page. */
@SuppressLint("ViewConstructor") // only made in code
internal class PageView(context: Context, private val private: Boolean) : WebView(context) {
    /** How far the page scrolls, in pixels. */
    val scrollRoom: Int get() = computeVerticalScrollRange() - computeVerticalScrollExtent()

    override fun onCreateInputConnection(attributes: EditorInfo): InputConnection? {
        val connection = super.onCreateInputConnection(attributes)
        if (private) attributes.imeOptions = attributes.imeOptions or EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING
        return connection
    }
}
