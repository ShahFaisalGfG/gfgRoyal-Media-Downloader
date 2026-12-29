package com.gfgroyal.mediadownloader.core

import org.junit.Assert.assertEquals
import org.junit.Test

class BrowserAgentTest {
    private fun version(webView: String?) = Regex("Chrome/(\\d+)\\.0\\.0\\.0 Mobile Safari").find(browserAgent(webView))!!.groupValues[1].toInt()

    @Test
    fun requestsNameANewChromium() {
        val least = version(null)
        assertEquals("an old phone's is refused by some sites", least, version("110.0.5481.154"))
        assertEquals(least + 5, version("${least + 5}.0.1.2"))
        assertEquals(least, version("unknown"))
    }
}
