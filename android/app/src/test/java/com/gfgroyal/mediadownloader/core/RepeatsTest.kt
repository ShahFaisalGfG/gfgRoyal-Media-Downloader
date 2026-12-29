package com.gfgroyal.mediadownloader.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Whether a file downloaded before is the one asked for now (the desktop's tests/core/test_repeats.py). */
class RepeatsTest {
    private val video = DownloadOptions(maxHeight = 1080)
    private fun same(options: DownloadOptions, madeWith: DownloadOptions? = null, offered: List<Int> = emptyList()) =
        sameFile("video", "Clip (1080p).mp4", options, madeWith, offered)

    @Test
    fun aVideoIsTheSameFile() {
        assertTrue(same(video))
        assertFalse(same(video.copy(maxHeight = 720)))
        assertFalse("the best the link has isn't known", same(video.copy(maxHeight = 0)))
        assertTrue(same(video.copy(maxHeight = 0), offered = listOf(1080, 720)))
        assertFalse(same(video.copy(maxHeight = 0), offered = listOf(2160, 1080)))
        assertTrue(same(video.copy(maxHeight = 1440), offered = listOf(2160, 1080)))
        assertTrue(same(video.copy(maxHeight = 0), madeWith = video.copy(maxHeight = 0)))
        assertFalse(same(video.copy(container = "mkv")))
        assertFalse(same(video.copy(sectionStart = "0:10")))
        assertFalse(same(video, madeWith = video.copy(sectionStart = "0:10")))
        assertFalse(same(video.copy(vault = "a".repeat(32))))
        assertFalse(same(DownloadOptions(kind = "audio")))
    }

    @Test
    fun aSongIsTheSameFile() {
        val mp3 = DownloadOptions(kind = "audio", audioFormat = "mp3", audioQuality = 320)
        assertTrue(sameFile("audio", "Song.mp3", mp3, null))
        assertFalse(sameFile("audio", "Song.mp3", mp3, mp3.copy(audioQuality = 128)))
        assertFalse(sameFile("audio", "Song.mp3", mp3.copy(audioFormat = "flac"), null))
    }

    @Test
    fun whatTheFileIsSaidToBe() {
        assertEquals("in 1080p MP4", savedAs("video", "Clip (1080p).mp4"))
        assertEquals("as MP3", savedAs("audio", "Song.mp3"))
        assertEquals("as MKV", savedAs("video", "Clip.mkv"))
    }
}
