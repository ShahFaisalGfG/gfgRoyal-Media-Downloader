package com.gfgroyal.mediadownloader.browser

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.webkit.WebView
import androidx.core.net.toUri

/** Google's WebView, which stores list. A phone can take another app's for its own, such as Chrome's. */
private const val GOOGLE_WEBVIEW = "com.google.android.webview"
/** The WebView built from Android's own source: no store has it. */
private const val PLAIN_WEBVIEW = "com.android.webview"

/** The app to update for a newer WebView: the one the phone uses, or Google's where stores don't have that. */
fun webViewToUpdate(used: String?): String = used?.takeIf { it != PLAIN_WEBVIEW } ?: GOOGLE_WEBVIEW

/** Open WebView's page in the phone's app store, or on the web without one; false when neither can open. */
fun Context.openWebViewUpdate(): Boolean {
    val used = try {
        WebView.getCurrentWebViewPackage()?.packageName
    } catch (_: RuntimeException) {
        null // it is missing or being updated
    }
    val app = webViewToUpdate(used)
    return listOf("market://details?id=$app", "https://play.google.com/store/apps/details?id=$app").any { address ->
        try {
            startActivity(Intent(Intent.ACTION_VIEW, address.toUri()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        } catch (_: ActivityNotFoundException) {
            false
        }
    }
}
