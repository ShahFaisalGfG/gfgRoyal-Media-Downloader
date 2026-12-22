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
