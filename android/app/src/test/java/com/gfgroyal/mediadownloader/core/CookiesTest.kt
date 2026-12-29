package com.gfgroyal.mediadownloader.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Sign-in jars (test_auth.py): Netscape round trip, domain filtering, sign-in checks, and merging. */
class CookiesTest {
    private val youtube = siteByKey("youtube")!!
    private val future = System.currentTimeMillis() / 1000 + 86400 * 30

    private fun jar() = listOf(
        Cookie(".youtube.com", "/", "SAPISID", "s1", expires = future),
        Cookie(".youtube.com", "/", "PREF", "f6=1", secure = false, expires = future),
        Cookie("accounts.google.com", "/", "LSID", "l1", httpOnly = true),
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
    fun aRunGetsOnlyTheSitesUnexpiredCookies() {
        val expired = Cookie(".youtube.com", "/", "OLD", "x", expires = System.currentTimeMillis() / 1000 - 10)
        val cookies = dropExpired(forSite(jar() + expired, youtube))
        assertEquals(setOf("SAPISID", "PREF", "LSID"), cookies.map { it.name }.toSet())
        assertEquals(future, sessionExpiry(cookies, youtube))
        assertTrue(signedIn(cookies, youtube))
        assertFalse(signedIn(listOf(jar()[1]), youtube))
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
    fun theBrowsersSessionIsComparedByItsAccountAlone() {
        val web = cookiesFromHeader("SAPISID=s1; PREF=other", ".youtube.com", 0)
        assertEquals(WebSession.NEW, compareSession(web, null, youtube))
        assertEquals("only the page's settings differ", WebSession.SAME, compareSession(web, jar(), youtube))
        assertEquals(WebSession.CHANGED, compareSession(cookiesFromHeader("SAPISID=s2", ".youtube.com", 0), jar(), youtube))
        assertEquals("a sign-in that can't be read is replaced", WebSession.CHANGED, compareSession(web, emptyList(), youtube))
        assertEquals(WebSession.NONE, compareSession(cookiesFromHeader("PREF=1", ".youtube.com", 0), jar(), youtube))
    }

    @Test
    fun aGuestsCookiesAreNoAccount() {
        val reddit = siteByKey("reddit")!!
        assertEquals(WebSession.NONE, compareSession(cookiesFromHeader("token_v2=guest", ".reddit.com", 0), null, reddit))
        assertEquals(WebSession.NEW, compareSession(cookiesFromHeader("token_v2=t; reddit_session=me", ".reddit.com", 0), null, reddit))
        assertTrue(reddit.showsAccount && !siteByKey("soundcloud")!!.showsAccount && !siteByKey("pixiv")!!.showsAccount)
    }

    @Test
    fun webViewCookiesGetTheirSitesDomain() {
        val cookies = cookiesFromHeader("SAPISID=abc; PREF=f6=1&tz=x;  ; bad", ".youtube.com", future)
        assertEquals(listOf("SAPISID" to "abc", "PREF" to "f6=1&tz=x"), cookies.map { it.name to it.value })
        assertTrue(cookies.all { it.domain == ".youtube.com" && it.includeSubdomains && it.expires == future })
        assertTrue(signedIn(cookies, youtube))
    }

    @Test
    fun theSubdomainMarkFollowsTheDomain() {
        // yt-dlp refuses the whole file when the mark and the domain's leading dot disagree.
        val oneHost = cookiesFromHeader("OTZ=1", "accounts.google.com", future)
        assertTrue("accounts.google.com\tFALSE\t/\tTRUE\t$future\tOTZ\t1" in formatNetscape(oneHost))
        val mismarked = parseNetscape("accounts.google.com\tTRUE\t/\tTRUE\t5\tOTZ\t1\n.x.com\tFALSE\t/\tTRUE\t5\tn\tv\n")
        assertEquals(listOf("FALSE", "TRUE"), formatNetscape(mismarked).lines().filter { "\t" in it }.map { it.split("\t")[1] })
    }
}
