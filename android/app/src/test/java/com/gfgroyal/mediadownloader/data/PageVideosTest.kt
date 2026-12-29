package com.gfgroyal.mediadownloader.data

import com.gfgroyal.mediadownloader.download.PageVideos
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.security.GeneralSecurityException

class PageVideosTest {
    @get:Rule val folder = TemporaryFolder()

    /** Stands in for the phone's keystore: the label, then every byte turned over. */
    private val seal = object : Seal {
        override fun seal(plain: ByteArray, label: String) = "$label|".toByteArray() + plain.map { (it.toInt() xor 0x5a).toByte() }
        override fun open(sealed: ByteArray, label: String): ByteArray {
            val head = "$label|".toByteArray()
            if (!sealed.take(head.size).toByteArray().contentEquals(head)) throw GeneralSecurityException("not this one's")
            return sealed.drop(head.size).map { (it.toInt() xor 0x5a).toByte() }.toByteArray()
        }
    }
    private val details = buildJsonObject { put("title", JsonPrimitive("Harbour at dawn")) }

    @Test
    fun theDetailsAreThereForTheNextStart() {
        assertTrue(PageVideos(folder.root, seal).keep(7, details))
        val next = PageVideos(folder.root, seal)
        assertEquals(listOf(7L), next.all())
        assertEquals(details, next.read(7))
        assertFalse(File(folder.root, "7.bin").readText().contains("Harbour"))
        next.forget(7)
        assertNull(next.read(7))
        assertEquals(emptyList<Long>(), next.all())
    }

    @Test
    fun damagedOrMisplacedDetailsAreNone() {
        val videos = PageVideos(folder.root, seal)
        videos.keep(7, details)
        File(folder.root, "7.bin").copyTo(File(folder.root, "8.bin"))
        File(folder.root, "9.bin").writeText("9|broken")
        assertNull(videos.read(8))
        assertNull(videos.read(9))
        assertNull(videos.read(10))
    }

    @Test
    fun aKeystoreThatFailsIsNoCrash() {
        val broken = object : Seal {
            override fun seal(plain: ByteArray, label: String): ByteArray = throw java.security.ProviderException("keystore")
            override fun open(sealed: ByteArray, label: String): ByteArray = throw java.security.ProviderException("keystore")
        }
        assertFalse(PageVideos(folder.root, broken).keep(7, details))
    }
}
