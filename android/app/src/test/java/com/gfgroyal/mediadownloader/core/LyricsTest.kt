package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.IOException

/** Captions and lyrics (test_captions.py, test_lyrics.py); LRCLIB is a stand-in, no site is contacted. */
class LyricsTest {
    @get:Rule
    val temp = TemporaryFolder()

    private val synced = "[00:01.00]First line\n[00:04.50]Second line\n"
    private val songs = STRICT_JSON.parseToJsonElement("""[
        {"id":1,"trackName":"Song","artistName":"Band","albumName":"Album","duration":200.0,"instrumental":false,
         "plainLyrics":"First line\nSecond line","syncedLyrics":"[00:01.00]First line\n[00:04.50]Second line\n"},
        {"id":2,"trackName":"Song","artistName":"Band","albumName":"Live","duration":260.0,"instrumental":false,
         "plainLyrics":"Live version","syncedLyrics":"[00:02.00]Live version\n"}]""").let { it as kotlinx.serialization.json.JsonArray }
    private val asked = mutableListOf<String>()

    /** LRCLIB as test_lyrics.py's local server answers. */
    private val lrclib: LyricsFetch = { url ->
        asked.add(url)
        val query = parseQs(urlSplit(url).query).mapValues { it.value.first() }
        if (url.contains("/api/get")) {
            songs.map { it as JsonObject }.firstOrNull {
                it["albumName"].text() == query["album_name"] && kotlin.math.abs(it["duration"].number()!! - query.getValue("duration").toDouble()) <= 2
            }
        } else {
            kotlinx.serialization.json.JsonArray(songs.filter {
                (it as JsonObject)["trackName"].text() == query["track_name"] && it["artistName"].text() == query["artist_name"]
            })
        }
    }

    private fun json(text: String) = STRICT_JSON.parseToJsonElement(text) as JsonObject

    @Test
    fun clockReadsEveryForm() {
        assertEquals(3723.5, clock("1:02:03.5"), 1e-9)
        assertEquals(123.25, clock("02:03,250"), 1e-9)
        assertEquals(123.4, clock("2:03.4"), 1e-9)
    }

    @Test
    fun srtAndRollingVttCues() {
        val srt = "1\n00:00:01,000 --> 00:00:03,500\n<i>Hello</i> there\n\n2\n00:00:04,000 --> 00:00:06,000\n{\\an8}Second &amp; last\n"
        assertEquals(listOf(Cue(1.0, 3.5, "Hello there"), Cue(4.0, 6.0, "Second & last")), parseTimedBlocks(srt))
        val vtt = "WEBVTT\nKind: captions\nLanguage: en\n\nNOTE a comment\n\n00:00:01.000 --> 00:00:02.000 align:start position:0%\n" +
            "first<00:00:01.500><c> line</c>\n\n00:00:02.000 --> 00:00:03.000 align:start position:0%\nfirst line\nsecond line\n"
        assertEquals(listOf(Cue(1.0, 2.0, "first line"), Cue(2.0, 3.0, "second line")), parseTimedBlocks(vtt))
    }

    @Test
    fun lrcOffsetsRepeatsAndWordTimings() {
        val text = "[ti:Song]\n[offset:+500]\n[00:01.00][00:09.00]Chorus <00:01.50>words\n[00:05.00]Verse\n\n"
        val cues = parseLrc(text)
        assertEquals(listOf(0.5 to "Chorus words", 4.5 to "Verse", 8.5 to "Chorus words"), cues.map { Math.round(it.start * 100) / 100.0 to it.text })
        assertEquals(cues[1].start, cues[0].end, 1e-9)
        assertEquals(cues.last().start + 6.0, cues.last().end, 1e-9)
        assertTrue(isSyncedLrc(text))
        assertFalse(isSyncedLrc("Just words\nno times"))
    }

    @Test
    fun lrcRoundTripWithTags() {
        val cues = listOf(Cue(0.0, 2.0, "One"), Cue(65.25, 70.0, "Two\nlines"))
        val text = toLrc(cues, title = "Song [live]", artist = "Band", length = 200.0)
        assertEquals(listOf("[ti:Song (live)]", "[ar:Band]", "[length:03:20]"), text.lines().take(3))
        assertTrue("[01:05.25]Two / lines" in text)
        assertEquals(listOf("One", "Two / lines"), parseLrc(text).map { it.text })
        assertEquals("One\nTwo\nlines", plainText(cues))
    }

    @Test
    fun songDetailsAreCleaned() {
        val cases = mapOf(
            """{"title":"Song (Official Music Video)","uploader":"Band - Topic","duration":200}""" to Song("Song", "Band", "", 200.0),
            """{"title":"Band - Song [Lyrics]","uploader":"Some Channel","duration":200}""" to Song("Song", "Band", "", 200.0),
            """{"title":"Song (Remastered 2011) (4K)","artist":"Band","album":"Album","track":"Song"}""" to Song("Song", "Band", "Album", 0.0),
            """{"title":"Song","uploader":"BandVEVO"}""" to Song("Song", "Band", "", 0.0),
            """{"title":"Janji - Heroes Tonight (feat. Johnning) | Progressive House | NCS - Copyright Free Music","uploader":"NoCopyrightSounds","duration":208}"""
                to Song("Heroes Tonight (feat. Johnning)", "Janji", "", 208.0),
            """{"title":"Song [NCS Release]","artist":"Band"}""" to Song("Song", "Band", "", 0.0),
        )
        for ((info, song) in cases) assertEquals(info, song, songFromInfo(json(info)))
    }

    @Test
    fun lrclibTakesOnlyAMatchingLengthAndTriesWithoutFeat() {
        assertEquals(synced to "First line\nSecond line", lookupLrclib(Song("Song", "Band", "Album", 201.0), lrclib))
        assertEquals("" to "", lookupLrclib(Song("Song", "Band", "", 230.0), lrclib))
        assertEquals("" to "", lookupLrclib(Song("Unknown", "Nobody", "", 100.0), lrclib))
        assertEquals("" to "", lookupLrclib(Song("", "Band", "", 200.0), lrclib))
        asked.clear()
        assertEquals(synced, lookupLrclib(Song("Song (feat. Guest)", "Band", "", 200.0), lrclib).first)
        assertTrue(asked.any { "track_name=Song&" in it })
    }

    @Test
    fun siteCaptionsWinAndBecomeTheLrc() {
        val folder = temp.newFolder()
        val audio = folder.resolve("Song.mp3").apply { writeBytes(byteArrayOf(0x49, 0x44, 0x33, 4, 0, 0, 0, 0, 0, 0) + ByteArray(20) { 0x55 }) }
        folder.resolve("Song.ur.lrc").writeText("[00:02.00]Urdu line\n")
        folder.resolve("Song.en-US.lrc").writeText("[00:01.00]English line\n")
        assertEquals(folder.resolve("Song.en-US.lrc"), pickSiteLyrics(audio, "en.*,ur"))
        val noNetwork: LyricsFetch = { throw AssertionError("looked up $it") }
        val result = addLyrics(audio, json("""{"title":"Song","uploader":"Band"}"""), "en.*,ur", true, 0.0, noNetwork, { _, _ -> false })
        assertEquals(Triple("site", true, true), Triple(result.source, result.synced, result.embedded))
        assertEquals(listOf("Song.lrc", "Song.mp3"), folder.list()!!.sorted())
        assertTrue("[00:01.00]English line" in folder.resolve("Song.lrc").readText())
        assertTrue(audio.readBytes().toString(Charsets.UTF_8).contains("English line"))
    }

    @Test
    fun lrclibFillsInAndOfflineIsHarmless() {
        val folder = temp.newFolder()
        val audio = folder.resolve("Song.m4a").apply { writeText("not really audio") }
        val info = json("""{"title":"Song","artist":"Band","album":"Album"}""")
        var tagged = ""
        val result = addLyrics(audio, info, "en.*", true, 200.5, lrclib, { _, text -> tagged = text; true })
        assertEquals(Triple("lrclib", true, true), Triple(result.source, result.synced, result.embedded))
        assertEquals(synced, folder.resolve("Song.lrc").readText())
        assertEquals("First line\nSecond line", tagged)
        folder.resolve("Song.lrc").delete()
        val offline: LyricsFetch = { throw IOException("no network") }
        assertEquals("", addLyrics(audio, info, "en.*", true, 200.5, offline, { _, _ -> false }).source)
        assertFalse(folder.resolve("Song.lrc").exists())
        asked.clear()
        assertEquals("", addLyrics(audio, info, "en.*", false, 200.5, lrclib, { _, _ -> false }).source)
        assertTrue(asked.isEmpty())
    }

    @Test
    fun usltFrameReplacesTheOldOne() {
        for (major in 3..4) {
            val title = if (major == 4) byteArrayOf(3) + "Title".toByteArray() else byteArrayOf(0) + "Title".toByteArray()
            val size = title.size
            val frameSize = if (major == 3) byteArrayOf(0, 0, 0, size.toByte()) else byteArrayOf(0, 0, 0, size.toByte())
            val tag = "TIT2".toByteArray() + frameSize + byteArrayOf(0, 0) + title + ByteArray(20)
            val audio = ByteArray(200) { if (it % 4 == 0) 0xFF.toByte() else if (it % 4 == 1) 0xFB.toByte() else if (it % 4 == 2) 0x90.toByte() else 0 }
            val path = temp.newFile("a$major.mp3")
            path.writeBytes("ID3".toByteArray() + byteArrayOf(major.toByte(), 0, 0, 0, 0, 0, tag.size.toByte()) + tag + audio)
            assertTrue(addUslt(path, "old words") && addUslt(path, "new wörds"))
            val data = path.readBytes()
            assertTrue(data.copyOfRange(data.size - audio.size, data.size).contentEquals(audio))
            val latin = data.toString(Charsets.ISO_8859_1)
            assertEquals(1, latin.windowed(4).count { it == "TIT2" })
            assertEquals(1, latin.windowed(4).count { it == "USLT" })
            val words = "new wörds".toByteArray(if (major == 4) Charsets.UTF_8 else Charsets.UTF_16LE).toString(Charsets.ISO_8859_1)
            assertTrue(words in latin && "old" !in latin && data[3].toInt() == major)
        }
    }

    @Test
    fun usltSkipsTagsItDoesNotHandle() {
        val path = temp.newFile("a.mp3")
        val original = byteArrayOf(0x49, 0x44, 0x33, 4, 0, 0x80.toByte(), 0, 0, 0, 0, 0xFF.toByte(), 0xFB.toByte())
        path.writeBytes(original)
        assertFalse(addUslt(path, "words"))
        assertTrue(path.readBytes().contentEquals(original))
        val bare = temp.newFile("b.mp3").apply { writeBytes(byteArrayOf(0xFF.toByte(), 0xFB.toByte(), 0xFF.toByte(), 0xFB.toByte())) }
        assertTrue(addUslt(bare, "words"))
        assertTrue(bare.readBytes().toString(Charsets.ISO_8859_1).startsWith("ID3\u0004"))
        assertNull(pickSiteLyrics(bare, "en"))
    }
}
