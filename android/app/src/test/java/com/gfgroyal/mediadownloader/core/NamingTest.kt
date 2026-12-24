package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Clean file names, times, and titles, checked against the desktop (naming.json) and its naming tests. */
class NamingTest {
    @get:Rule
    val temp = TemporaryFolder()

    private val vectors = Vectors.load("naming.json").jsonObject

    @Test
    fun stemsLabelsTitlesAndTimesMatchTheDesktop() {
        for ((stem, clean) in vectors.getValue("clean_stem").jsonObject) assertEquals(clean.string, cleanStem(stem))
        for (case in vectors.getValue("format_label").jsonArray.map { it.jsonObject }) {
            val options = case["options"]?.takeIf { it !is JsonNull }?.let { DownloadOptions.fromJson(it.toString()) }
            assertEquals(case.toString(), case.getValue("label").string, formatLabel(case.getValue("path").string, options))
        }
        for ((url, title) in vectors.getValue("titles").jsonObject) assertEquals(url, title.string, titleFromUrl(url))
        for ((text, expected) in vectors.getValue("times").jsonObject) {
            val result = runCatching { parseTime(text) }
            val value = expected as JsonPrimitive
            if (value.isString) assertEquals(text, value.content, result.exceptionOrNull()?.message)
            else assertEquals(text, value.content.toDouble(), result.getOrThrow(), 1e-9)
        }
        for ((seconds, label) in vectors.getValue("clock").jsonObject) assertEquals(label.string, clockLabel(seconds.toDouble()))
    }

    @Test
    fun aNamesakeIsNeverOverwritten() {
        // test_finalize_renames_video_and_subtitles: "Talk (720p).mkv" already there.
        assertEquals("Talk (2) (720p).mkv", finalName("Talk [aaaaaaaaaaa] (requested-1080p).mkv", 720, true, setOf("talk (720p).mkv")))
        // test_finalize_audio_has_no_quality_label: audio keeps a date prefix and gets no label.
        assertEquals("2024-01-02 - Song.mp3", finalName("2024-01-02 - Song [x_y-z] (requested-audio-mp3).mp3", 0, true, emptySet()))
        assertEquals("Clip.mp4", finalName("Clip [abc] (requested-720p).mp4", 720, false, emptySet()))
        assertEquals("Episode [Urdu Dubbed] (1080p).mp4", finalName("Episode [Urdu Dubbed] [bbbbbbbbbbb] (requested-1080p).mp4", 1080, true, emptySet()))
    }

    @Test
    fun pathsStayInsideTheFolder() {
        val root = temp.newFolder("root")
        assertTrue(insideRoot(root.resolve("a/b.mp4"), root))
        assertFalse(insideRoot(root.resolve("../b.mp4"), root))
        assertFalse(insideRoot(temp.root.resolve("rootx/b.mp4"), root))
    }

    @Test
    fun aCancelledDownloadsPartsGoAndOthersStay() {
        val incomplete = temp.newFolder(".incomplete")
        val mine = incomplete.resolve("Song [aaaaaaaaaaa] (requested-audio-mp3).webm.part").apply { writeText("p") }
        val fragment = incomplete.resolve("Song [aaaaaaaaaaa] (requested-audio-mp3).webm.part-Frag3").apply { writeText("f") }
        val other = incomplete.resolve("Other [bbbbbbbbbbb] (requested-audio-mp3).webm.part").apply { writeText("o") }
        assertEquals(2, removePartials(setOf(mine.path), incomplete))
        assertFalse(mine.exists() || fragment.exists())
        assertTrue(other.exists())
    }

    @Test
    fun emptiedListFoldersGoAndTheRootStays() {
        val root = temp.newFolder("Videos")
        val playlist = root.resolve("Road Trip").apply { mkdirs() }
        val shorts = root.resolve("Channel/Shorts").apply { mkdirs() }
        shorts.resolve("Clip (720p).mp4").writeText("v")
        assertEquals(1, removeEmptyFolders(listOf(playlist, shorts, root), root))
        assertTrue(shorts.isDirectory && root.isDirectory)
        shorts.resolve("Clip (720p).mp4").delete()
        assertEquals(2, removeEmptyFolders(listOf(shorts), root))
        assertFalse(root.resolve("Channel").exists())
    }

    @Test
    fun sidecarsShareTheStagedStem() {
        val video = temp.newFile("Talk [a] (requested-1080p).mp4")
        temp.newFile("Talk [a] (requested-1080p).en.srt")
        temp.newFile("Talk [b] (requested-1080p).en.srt")
        assertEquals(listOf("Talk [a] (requested-1080p).en.srt"), sidecarsOf(video).map { it.name })
    }
}
