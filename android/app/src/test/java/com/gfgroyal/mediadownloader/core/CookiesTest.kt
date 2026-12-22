package com.gfgroyal.mediadownloader.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Sign-in jars (test_auth.py): Netscape round trip, domain filtering, sign-in checks, and merging. */
class CookiesTest {
    private val youtube = siteByKey("youtube")!!
    private val future = System.currentTimeMillis() / 1000 + 86400 * 30

    private fun jar() = listOf(
        Cookie(".youtube.com", "/", "SAPISID", "s1", expires = future),
        Cookie(".youtube.com", "/", "PREF", "f6=1", secure = false, expires = future),
        Cookie("accounts.google.com", "/", "LSID", "l1", httpOnly = true, includeSubdomains = false),
        Cookie(".facebook.com", "/", "c_user", "123", expires = future),
    )

    @Test
    fun netscapeRoundTrip() {
        val text = formatNetscape(jar())
        assertTrue(text.startsWith("# Netscape HTTP Cookie File\n"))
        assertTrue("#HttpOnly_accounts.google.com\tFALSE\t/\tTRUE\t0\tLSID\tl1" in text)
        assertEquals(jar(), parseNetscape(text))
    }

    @Test
    fun malformedLinesAreSkipped() {
        val text = "# comment\n\nbad line\n.x.com\tTRUE\t/\tTRUE\tnot-a-number\tn\tv\n.x.com\tTRUE\t/\tTRUE\t1e400\tinf\tv\n" +
            ".x.com\tTRUE\t/\tFALSE\t5\tok\t1\n"
        assertEquals(listOf("ok"), parseNetscape(text).map { it.name })
    }

    @Test
    fun importKeepsOnlyTheSiteAndRequiresASession() {
        val expired = Cookie(".youtube.com", "/", "OLD", "x", expires = System.currentTimeMillis() / 1000 - 10)
        val cookies = importCookies(formatNetscape(jar() + expired), youtube)
        assertEquals(setOf("SAPISID", "PREF", "LSID"), cookies.map { it.name }.toSet())
        assertTrue("saved while signed out of YouTube" in runCatching { importCookies(formatNetscape(listOf(jar()[1])), youtube) }
            .exceptionOrNull()!!.message!!)
        assertTrue("no YouTube sign-in" in runCatching { importCookies(formatNetscape(listOf(jar()[3])), youtube) }
            .exceptionOrNull()!!.message!!)
        assertEquals(future, sessionExpiry(cookies, youtube))
    }

    @Test
    fun mergeKeepsBothSidesChanges() {
        val base = jar().take(3)
        val theirs = listOf(Cookie(".youtube.com", "/", "SAPISID", "rotated", expires = future), jar()[1],
            Cookie(".youtube.com", "/", "NEW", "n"))
        val ours = base + Cookie(".youtube.com", "/", "MEANWHILE", "m")
        val merged = mergeCookies(base, theirs, ours).associate { it.name to it.value }
        assertEquals(mapOf("SAPISID" to "rotated", "PREF" to "f6=1", "MEANWHILE" to "m", "NEW" to "n"), merged)
    }

    @Test
    fun webViewCookiesGetTheirSitesDomain() {
        val cookies = cookiesFromHeader("SAPISID=abc; PREF=f6=1&tz=x;  ; bad", ".youtube.com", future)
        assertEquals(listOf("SAPISID" to "abc", "PREF" to "f6=1&tz=x"), cookies.map { it.name to it.value })
        assertTrue(cookies.all { it.domain == ".youtube.com" && it.includeSubdomains && it.expires == future })
        assertTrue(signedIn(cookies, youtube))
    }
}
