package com.gfgroyal.mediadownloader.ui

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.webkit.CookieManager
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material3.Icon
import androidx.compose.ui.text.style.TextOverflow
import com.gfgroyal.kit.AuroraBackground
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GlassSurface
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.core.cookiesFromHeader
import com.gfgroyal.mediadownloader.core.siteByKey
import com.gfgroyal.mediadownloader.core.signedIn
import com.gfgroyal.mediadownloader.ui.theme.MediaDownloaderTheme

/**
 * Sign in to a site in a browser page inside the app. Done keeps the site's cookies (only when they
 * show a signed-in session) in the app's encrypted sign-ins, then clears them from the browser page.
 * Some sites, Google among them, may refuse a sign-in here; Settings also takes a cookies file.
 */
class SignInActivity : ComponentActivity() {
    private lateinit var site: Site

    @SuppressLint("SetJavaScriptEnabled") // the site's own sign-in page needs JavaScript
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        site = siteByKey(intent.getStringExtra(EXTRA_SITE).orEmpty())?.takeIf { it.signsIn } ?: return finish()
        val cookies = CookieManager.getInstance().apply { setAcceptCookie(true) }
        setContent {
            MediaDownloaderTheme {
                // The site's page under a glass bar on the aurora; the page is a WebView, which glass can't blur,
                // so the bar sits above it rather than over it.
                AuroraBackground(Modifier.fillMaxSize()) {
                    Column(Modifier.safeDrawingPadding()) {
                        GlassSurface(Modifier.fillMaxWidth().padding(12.dp), shape = GfgShapes.hero, shadow = 8.dp, blurBehind = false) {
                            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 8.dp, bottom = 8.dp),
                                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Icon(Icons.Outlined.Lock, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
                                Text("Sign in to ${site.label}", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f),
                                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                                PillButton("Cancel", ::finish, kind = PillKind.Ghost)
                                PillButton("Done", ::keep)
                            }
                        }
                        AndroidView(
                            modifier = Modifier.weight(1f).fillMaxWidth(),
                            factory = { context ->
                                WebView(context).apply {
                                    cookies.setAcceptThirdPartyCookies(this, true)
                                    settings.javaScriptEnabled = true
                                    settings.domStorageEnabled = true
                                    // Sites turn away pages that call themselves an app's browser view ("; wv").
                                    settings.userAgentString = settings.userAgentString.replace("; wv", "")
                                    webViewClient = WebViewClient()
                                    loadUrl(site.loginUrl)
                                }
                            },
                        )
                    }
                }
            }
        }
    }

    /** Keep the site's cookies when they show a sign-in; say what's wrong otherwise. */
    private fun keep() {
        val manager = CookieManager.getInstance()
        val expires = System.currentTimeMillis() / 1000 + KEEP_SECONDS
        val found = site.cookieDomains.flatMap { domain ->
            val host = domain.trimStart('.')
            val address = if (domain.startsWith(".")) "https://www.$host" else "https://$host"
            cookiesFromHeader(manager.getCookie(address).orEmpty(), if (domain.startsWith(".")) domain else host, expires)
        }.distinctBy { it.key }
        if (!signedIn(found, site)) {
            app.say("Not signed in to ${site.label} yet")
            return
        }
        app.signIns.save(site, found)
        // The app keeps its own encrypted copy; the browser page's cookies go.
        manager.removeAllCookies(null)
        manager.flush()
        app.say("Signed in to ${site.label}")
        finish()
    }

    companion object {
        private const val EXTRA_SITE = "site"
        // WebView reports no expiry; a sign-in is kept this long, or until the site ends it.
        private const val KEEP_SECONDS = 180L * 24 * 60 * 60

        fun intent(context: Context, site: Site): Intent =
            Intent(context, SignInActivity::class.java).putExtra(EXTRA_SITE, site.key)
    }
}
