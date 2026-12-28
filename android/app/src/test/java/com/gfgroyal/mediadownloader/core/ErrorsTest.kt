package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Test

/** Error categories, checked against the desktop's classification of its own test messages (errors.json). */
class ErrorsTest {
    @Test
    fun everyMessageIsClassifiedAsOnTheDesktop() {
        for (case in (Vectors.load("errors.json") as JsonArray).map { it.jsonObject }) {
            val text = case.getValue("text").string
            val failure = classify(text, "id1", case.getValue("signed_in").jsonPrimitive.boolean, case.getValue("single").jsonPrimitive.boolean)
            assertEquals(text, case.getValue("key").string, failure.category.key)
            assertEquals(text, case.getValue("policy").string, failure.category.policy.name)
            assertEquals(text, case.getValue("action").string, failure.category.action)
        }
    }

    /** What sites say today, as yt-dlp passed it on (2026-12-24). */
    @Test
    fun aSignInIsAskedForOnlyWhenItHelps() {
        fun key(text: String) = classify(text, signedIn = false).category.key
        assertEquals("bot_check", key("[youtube] Mqb-isSWdMg: Sign in to confirm you\u2019re not a bot. Use --cookies-from-browser or --cookies for the authentication"))
        assertEquals("auth_required", key("[youtube] x: Sign in to confirm your age. This video may be inappropriate for some users."))
        assertEquals("limited_or_private", key("[Instagram] x: Requested content is not available, rate-limit reached or login required. Use --cookies"))
        for (text in listOf("[generic] zv89llsvexdz: Unable to download webpage: HTTP Error 403: Blocked", "unable to download video data: HTTP Error 403: Forbidden",
            "[youtube] x: The page needs to be reloaded.", "[Tumblr] x: ('Connection aborted.', ConnectionResetError(10054))", "yt-dlp exited with status 1",
            "[youtube] x: Video unavailable. This content isn\u2019t available, try again later. The current session has been rate-limited by YouTube for up to an hour.")) {
            assertEquals(text, false, classify(text, signedIn = false).needsSignIn)
        }
        assertEquals("refused", key("HTTP Error 403: Forbidden"))
        assertEquals("rate_limited", key("Video unavailable. This content isn\u2019t available, try again later. The current session has been rate-limited by YouTube for up to an hour."))
        assertEquals("reload", key("[youtube] x: The page needs to be reloaded."))
    }

    /** Dailymotion refused one read and answered the next, seconds later. */
    @Test
    fun onlyAnswersThatPassAreWorthAnotherTry() {
        for (text in listOf("[dailymotion] x5kesuj: The extractor is attempting impersonation, but none of these impersonate targets are available", "HTTP Error 403: Forbidden",
            "[youtube] x: The page needs to be reloaded.", "yt-dlp exited with status 1")) assertEquals(text, true, classify(text).passes)
        for (text in listOf("Sign in to confirm you're not a bot", "Private video", "getaddrinfo failed", "HTTP Error 429", "has been removed")) assertEquals(text, false, classify(text).passes)
    }

    /** YouTube's signed-in streams can break off where anyone else's don't; a dropped connection is first tried again. */
    @Test
    fun aVideoIsTriedWithoutTheSignInWhereThatMayBeTheReason() {
        for (text in listOf("Did not get any data blocks", "HTTP Error 403: Forbidden")) {
            assertEquals(text, false, classify(text).signInMayCause(1))
            assertEquals(text, true, classify(text).signInMayCause(2))
        }
        assertEquals(true, classify("Sign in to confirm you're not a bot").signInMayCause(1))
        assertEquals(true, classify("The provided YouTube account cookies are no longer valid").signInMayCause(1))
        for (text in listOf("Private video", "HTTP Error 429", "No space left on device")) assertEquals(text, false, classify(text).signInMayCause(3))
    }

    /** Streams from other servers are tried for a server that refused or never answered, not for the site's own answers. */
    @Test
    fun onlyAFailedServerIsWorthOtherStreams() {
        for (text in listOf("unable to download video data: HTTP Error 403: Forbidden", "Did not get any data blocks", "The read operation timed out")) {
            assertEquals(text, true, classify(text).otherStreamsMayWork)
        }
        assertEquals(true, Failure(CATEGORIES.getValue("stalled"), "No progress for 90 s").otherStreamsMayWork)
        for (text in listOf("Sign in to confirm you're not a bot", "HTTP Error 429", "Private video", "No space left on device")) {
            assertEquals(text, false, classify(text).otherStreamsMayWork)
        }
    }

    @Test
    fun aFailedReadDoesNotSpeakOfADownload() {
        for (text in listOf("something nobody has seen", "getaddrinfo failed", "HTTP Error 429", "HTTP Error 403")) {
            assertEquals(text, false, "download" in classify(text).whileReading)
        }
    }

    @Test
    fun theMostSevereFailureDecides() {
        val failures = listOf(classify("Private video", "a"), classify("getaddrinfo failed"), classify("No space left on device"))
        assertEquals(Policy.PAUSE_QUEUE, judge(failures).policy)
        assertEquals(Policy.RETRY, judge(failures.take(2)).policy)
        val skips = judge(listOf(classify("Private video", "a"), classify("has been removed", "b"), classify("Private video", "a")))
        assertEquals(Policy.SKIP, skips.policy)
        assertEquals(listOf("a", "b"), skips.skippedIds)
        assertEquals("a", skips.headline?.itemId)
        val skipped = givenUp(Failure(CATEGORIES.getValue("network"), "HTTP Error 403", "bbbbbbbbbbb"))
        assertEquals(Policy.SKIP, skipped.category.policy)
        assertEquals(CATEGORIES.getValue("network").final, skipped.category.final)
    }

    @Test
    fun retriesWaitLongerEachTime() {
        assertEquals(listOf(10, 10, 20, 40, 300), listOf(0, 1, 2, 3, 10).map { retryDelay(it, 10) })
        assertEquals(120, retryDelay(1, 10, "rate_limited"))
    }
}
