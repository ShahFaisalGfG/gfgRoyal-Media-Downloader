package com.gfgroyal.mediadownloader.core

/** The Chromium the app's own requests name at least: raise it with a release, as sites refuse old ones. */
private const val CHROMIUM = 159

/** The User-Agent of the app's own requests: Chromium on a phone, as new as the phone's [webView] when that is newer. */
fun browserAgent(webView: String? = null): String {
    val version = maxOf(CHROMIUM, webView?.substringBefore('.')?.toIntOrNull() ?: 0)
    return "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/$version.0.0.0 Mobile Safari/537.36"
}
