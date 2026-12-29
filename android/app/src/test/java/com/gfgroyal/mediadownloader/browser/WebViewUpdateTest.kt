package com.gfgroyal.mediadownloader.browser

import org.junit.Assert.assertEquals
import org.junit.Test

class WebViewUpdateTest {
    @Test
    fun theStoreOpensTheWebViewThePhoneUses() {
        assertEquals("com.android.chrome", webViewToUpdate("com.android.chrome"))
        assertEquals("com.google.android.webview", webViewToUpdate("com.google.android.webview"))
        // Stores don't have the plain one, and a phone whose WebView is off names none.
        assertEquals("com.google.android.webview", webViewToUpdate("com.android.webview"))
        assertEquals("com.google.android.webview", webViewToUpdate(null))
    }
}
