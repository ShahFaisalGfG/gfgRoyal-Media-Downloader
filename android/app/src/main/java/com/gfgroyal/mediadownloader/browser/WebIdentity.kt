package com.gfgroyal.mediadownloader.browser

import android.annotation.SuppressLint
import android.webkit.WebSettings
import androidx.webkit.UserAgentMetadata
import androidx.webkit.WebSettingsCompat
import androidx.webkit.WebViewFeature

private val WEBVIEW_ONLY = Regex("; wv(?=\\))| Build/[^;)]*|Version/\\d+\\.\\d+ ")

/** WebView's User-Agent as Chromium's own: without the parts that call it an app's browser view, which sites turn away. */
fun chromiumAgent(webViewAgent: String): String = webViewAgent.replace(WEBVIEW_ONLY, "")

/**
 * Send requests as Chromium everywhere a site can look: the User-Agent, the browser names sent beside it,
 * and the header in which WebView would name this app.
 */
// The library keeps that header's switch to itself, as the newest WebViews no longer send it; the older ones still need telling.
@SuppressLint("RequiresFeature", "RestrictedApi") // supports asks for each feature
@Suppress("DEPRECATION")
fun identifyAsChromium(settings: WebSettings) {
    val names = if (!BrowserProfiles.supports(WebViewFeature.USER_AGENT_METADATA)) null else WebSettingsCompat.getUserAgentMetadata(settings)
    settings.userAgentString = chromiumAgent(settings.userAgentString)
    if (names != null) {
        WebSettingsCompat.setUserAgentMetadata(settings, UserAgentMetadata.Builder(names)
            .setBrandVersionList(names.brandVersionList.filter { "WebView" !in it.brand }).build())
    }
    if (BrowserProfiles.supports(WebViewFeature.REQUESTED_WITH_HEADER_ALLOW_LIST)) {
        WebSettingsCompat.setRequestedWithHeaderOriginAllowList(settings, emptySet())
    }
}
