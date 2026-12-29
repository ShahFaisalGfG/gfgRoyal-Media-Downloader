package com.gfgroyal.mediadownloader.browser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class WebIdentityTest {
    @Test
    fun webViewCallsItselfChromium() {
        assertEquals("Mozilla/5.0 (Linux; Android 12; SM-G9880) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/110.0.5481.154 Mobile Safari/537.36",
            chromiumAgent("Mozilla/5.0 (Linux; Android 12; SM-G9880 Build/V417IR; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 " +
                "Chrome/110.0.5481.154 Mobile Safari/537.36"))
        val chrome = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36"
        assertEquals("already as it should be", chrome, chromiumAgent(chrome))
    }

    @Test
    fun aSitesOwnServersAreOneSite() {
        assertTrue(sameSite("https://www.site.test/a", "https://site.test/b"))
        assertTrue(sameSite("https://player.site.test/", "https://site.test/"))
        assertFalse(sameSite("https://othersite.test/", "https://site.test/"))
        assertFalse(sameSite("https://ads.test/", "https://site.test/"))
    }
}
