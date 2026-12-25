package com.gfgroyal.mediadownloader.core

import com.gfgroyal.mediadownloader.data.KIND_ALL
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.LibrarySort
import com.gfgroyal.mediadownloader.data.libraryView
import com.gfgroyal.mediadownloader.data.playQueue
import com.gfgroyal.mediadownloader.data.videoQueue
import org.junit.Assert.assertEquals
import org.junit.Test

class PlaybackTest {
    private val lrc = """
        [ar:Someone]
        [00:01.00]First
        [00:05.50]Second
        [00:05.50]Second, translated
        [00:09.00]Third
    """.trimIndent()

    @Test
    fun theCurrentLineIsTheLastOneStarted() {
        val cues = parseLrc(lrc)
        assertEquals(-1, currentLine(cues, 0.5))
        assertEquals(0, currentLine(cues, 1.0))
        assertEquals(0, currentLine(cues, 5.49))
        assertEquals(3, currentLine(cues, 9.0))
        assertEquals(3, currentLine(cues, 500.0))
        assertEquals(-1, currentLine(emptyList(), 3.0))
    }

    @Test
    fun linesWithTheSameTimeCountAsOne() {
        val cues = parseLrc(lrc)
        assertEquals("Second", cues[currentLine(cues, 5.5)].text)
        assertEquals("Second", cues[currentLine(cues, 8.9)].text)
    }

    @Test
    fun theOffsetTagMovesEveryLine() {
        // [offset:+500] shows each line half a second sooner.
        val cues = parseLrc("[offset:+500]\n[00:02.00]One\n[00:04.00]Two")
        assertEquals(-1, currentLine(cues, 1.4))
        assertEquals("One", cues[currentLine(cues, 1.5)].text)
        assertEquals("Two", cues[currentLine(cues, 3.5)].text)
        val later = parseLrc("[offset:-1000]\n[00:02.00]One")
        assertEquals(-1, currentLine(later, 2.5))
        assertEquals(0, currentLine(later, 3.0))
    }

    @Test
    fun videosResumeWhereTheyWereLeft() {
        assertEquals(0, resumeFrom(3_000, 600_000))
        assertEquals(42_000, resumeFrom(42_000, 600_000))
        assertEquals(42_000, resumeFrom(42_000, 0))
        assertEquals(0, resumeFrom(595_000, 600_000))
        assertEquals(589_000, resumeFrom(589_000, 600_000))
    }

    @Test
    fun thePictureLeavesRoomForTheQueue() {
        assertEquals(225f, pictureHeight(400f, 800f, 0f), 0.01f)
        assertEquals(225f, pictureHeight(400f, 800f, 16f / 9), 0.01f)
        assertEquals("a wider one keeps its bars", 225f, pictureHeight(400f, 800f, 2.39f), 0.01f)
        assertEquals(300f, pictureHeight(400f, 800f, 4f / 3), 0.01f)
        assertEquals("a tall one stops a little past half way", 440f, pictureHeight(400f, 800f, 9f / 16), 0.01f)
        assertEquals("never past the window", 500f, pictureHeight(920f, 500f, 16f / 9), 0.01f)
    }

    @Test
    fun aPhoneIsUprightOrOnItsSide() {
        listOf(0, 30, 330, 359).forEach { assertEquals(true, heldUpright(it)) }
        listOf(60, 90, 120, 240, 270, 300).forEach { assertEquals(false, heldUpright(it)) }
        listOf(-1, 45, 180, 315).forEach { assertEquals(null, heldUpright(it)) }
    }

    private fun item(id: Long, kind: String, uri: String = "content://x/$id", created: Long = id, title: String = "T$id", size: Long = id) =
        LibraryItem(id = id, jobId = 1, title = title, uri = uri, displayName = "$title.x", folder = "gfgRoyal/Audio", mime = "",
            size = size, kind = kind, createdAt = created)

    @Test
    fun aPlayQueuesTheShownSongsFromTheOneTapped() {
        val shown = listOf(item(5, "audio"), item(4, "video"), item(3, "audio"), item(2, "audio", uri = ""), item(1, "audio"))
        val (queue, start) = playQueue(shown, shown[2])
        assertEquals(listOf(5L, 3L, 1L), queue.map { it.id })
        assertEquals(1, start)
        val (fromVideo, at) = playQueue(shown, shown[1])
        assertEquals(listOf(5L, 3L, 1L), fromVideo.map { it.id })
        assertEquals(0, at)
        val lone = item(9, "audio")
        val (withLone, loneAt) = playQueue(shown, lone)
        assertEquals(listOf(9L, 5L, 3L, 1L), withLone.map { it.id })
        assertEquals(0, loneAt)
    }

    @Test
    fun videosStepNewestFirst() {
        val items = listOf(item(1, "video", created = 10), item(2, "audio"), item(3, "video", created = 30), item(4, "video", uri = ""))
        assertEquals(listOf(3L, 1L), videoQueue(items).map { it.id })
    }

    @Test
    fun theLibraryFiltersSortsAndSearches() {
        val items = listOf(item(1, "audio", title = "beta", size = 5), item(2, "video", title = "Alpha", size = 9), item(3, "audio", title = "gamma", size = 1))
        assertEquals(listOf(3L, 2L, 1L), libraryView(items, KIND_ALL, LibrarySort.Newest, "").map { it.id })
        assertEquals(listOf(1L, 3L), libraryView(items, "audio", LibrarySort.Oldest, "").map { it.id })
        assertEquals(listOf(2L, 1L, 3L), libraryView(items, KIND_ALL, LibrarySort.Name, "").map { it.id })
        assertEquals(listOf(2L, 1L, 3L), libraryView(items, KIND_ALL, LibrarySort.Size, "").map { it.id })
        assertEquals(listOf(2L), libraryView(items, KIND_ALL, LibrarySort.Newest, "ALP").map { it.id })
    }

    @Test
    fun trackPreferencesFollowSettingsAndThePhone() {
        assertEquals(TrackPreference(null, "ur", true), trackPreference("on", LANGUAGE_PHONE, LANGUAGE_ORIGINAL, "UR"))
        assertEquals(TrackPreference("en", "es", true), trackPreference("on", "es", "en", "ur"))
        assertEquals(TrackPreference("ur", null, false), trackPreference("off", LANGUAGE_ORIGINAL, LANGUAGE_PHONE, "ur"))
        assertEquals(TrackPreference(null, null, true), trackPreference("on", LANGUAGE_PHONE, LANGUAGE_PHONE, ""))
    }

    @Test
    fun theShownVolumeIsThePhonesOwn() {
        assertEquals(listOf(0, 1, 15, 0, 15), listOf(0.4f, 0.9f, 14.6f, -1f, 20f).map { volumeStep(it, 15) })
        assertEquals(listOf(0, 7, 53, 100), listOf(0, 1, 8, 15).map { volumePercent(it, 15) })
        assertEquals(0, volumePercent(3, 0))
    }
}
