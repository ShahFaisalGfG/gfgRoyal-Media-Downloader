package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.double
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Test

/** Lists of streams, read as the desktop reads the ones in its own tests (streams.json). */
class StreamListsTest {
    private val vectors = Vectors.load("streams.json").jsonObject

    private fun cases(name: String) = vectors.getValue(name).jsonArray.map { it.jsonObject }

    @Test
    fun dashListsAreReadAsOnTheDesktop() {
        for (case in cases("dash")) {
            val text = case.getValue("text").string
            assertEquals(text, case.getValue("seconds").jsonPrimitive.double, mpdSeconds(text), 0.001)
            assertEquals(text, withoutNulls(case["formats"]), mpdFormats(text, case.getValue("address").string).map(::withoutNulls))
        }
    }

    @Test
    fun hlsListsAreReadAsOnTheDesktop() {
        for (case in cases("hls")) {
            val text = case.getValue("text").string
            val read = hlsFormats(text, case.getValue("address").string, case.getValue("seconds").jsonPrimitive.double,
                case.getValue("unsized").jsonPrimitive.boolean)
            assertEquals(text, withoutNulls(case["formats"]), read.map(::withoutNulls))
        }
    }

    @Test
    fun copyProtectionIsToldFromAPlainKey() {
        for (case in cases("protected")) {
            assertEquals(case.getValue("key").string, case.getValue("locked").jsonPrimitive.boolean,
                isProtected("#EXTM3U\n#EXT-X-KEY:${case.getValue("key").string}\n#EXTINF:4,\na.ts"))
        }
    }

    @Test
    fun linksAreJoinedAsPythonJoinsThem() {
        for (case in cases("joins")) {
            val address = case.getValue("address").string
            val link = case.getValue("link").string
            assertEquals("$address + $link", case.getValue("url").string, urlJoin(address, link))
        }
    }
}
