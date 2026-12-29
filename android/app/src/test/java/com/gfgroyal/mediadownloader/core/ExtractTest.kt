package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer
import java.util.Base64

/** Extracting a saved video's audio (test_extract.py): reading the video, the FFmpeg command, and tags. */
class ExtractTest {
    private val probe = VideoProbe(duration = 6.0, audioStream = 1, audioCodec = "aac", tags = mapOf("title" to "Clip", "artist" to "Uploader"))

    private fun audio(change: DownloadOptions.() -> DownloadOptions = { this }) =
        DownloadOptions(kind = "audio", embedThumbnail = false, embedMetadata = true, lyrics = false).change()

    @Test
    fun readingTheVideoFindsTheOriginalTrackCoverAndTags() {
        val read = readProbe(STRICT_JSON.parseToJsonElement("""{
            "format":{"duration":"212.5","tags":{"TITLE":"Song","artist":"Band","encoder":"Lavf","date":""}},
            "streams":[
              {"index":0,"codec_type":"video","codec_name":"h264","disposition":{"attached_pic":0}},
              {"index":1,"codec_type":"audio","codec_name":"opus","disposition":{"default":0}},
              {"index":2,"codec_type":"audio","codec_name":"aac","disposition":{"default":1}},
              {"index":3,"codec_type":"video","codec_name":"mjpeg","disposition":{"attached_pic":1}},
              {"index":4,"codec_type":"attachment","tags":{"mimetype":"image/jpeg"}}]}""") as JsonObject)
        assertEquals(Triple(212.5, 2, "aac"), Triple(read.duration, read.audioStream, read.audioCodec))
        assertEquals(3 to 4, read.coverStream to read.attachmentStream)
        assertEquals(mapOf("title" to "Song", "artist" to "Band"), read.tags)
        val silent = readProbe(STRICT_JSON.parseToJsonElement("""{"format":{},"streams":[{"index":0,"codec_type":"video"}]}""") as JsonObject)
        assertEquals(-1, silent.audioStream)
        assertEquals(0.0, silent.duration, 0.0)
    }

    @Test
    fun formatsBitratesAndTheOriginalSound() {
        assertEquals("mp3" to listOf("-c:a", "libmp3lame", "-b:a", "192k"), audioEncoding(audio { copy(audioFormat = "mp3", audioQuality = 192) }, "aac"))
        assertEquals("ogg" to listOf("-c:a", "libvorbis", "-q:a", "9"), audioEncoding(audio { copy(audioFormat = "vorbis") }, "aac"))
        assertEquals("opus" to listOf("-c:a", "libopus", "-b:a", "256k"), audioEncoding(audio { copy(audioFormat = "opus") }, "aac"))
        assertEquals("flac" to listOf("-c:a", "flac"), audioEncoding(audio { copy(audioFormat = "flac") }, "aac"))
        assertEquals("opus" to listOf("-c:a", "copy"), audioEncoding(audio { copy(audioFormat = "best") }, "opus"))
        assertEquals("flac" to listOf("-c:a", "flac"), audioEncoding(audio { copy(audioFormat = "best") }, "eac3"))
    }

    @Test
    fun namesAndTagsFollowAudioDownloads() {
        assertEquals("Song", audioStem("Song (1080p).mp4"))
        assertEquals("Song (2)", audioStem("Song (2) (720p).mkv"))
        assertEquals("Song", audioStem("Song.webm"))
        assertEquals("Song", audioStem("Song (Official Video) (1080p).mp4"))
        val tags = songTags(VideoProbe(tags = mapOf("title" to "Band - Song | Official Video", "artist" to "BandVEVO")), "ignored", "BandVEVO",
            "https://youtu.be/x")
        assertEquals("Band" to "Song", tags["artist"] to tags["title"])
        assertEquals("https://youtu.be/x", tags["purl"])
        assertEquals(tags["purl"], tags["comment"])
        val named = songTags(VideoProbe(tags = mapOf("title" to "Live - Encore", "artist" to "Real Artist")), "", "Some Channel", "")
        assertEquals("Real Artist" to "Live - Encore", named["artist"] to named["title"])
        val bare = songTags(VideoProbe(), "Song", "Band - Topic", "")
        assertEquals("Band" to "Song", bare["artist"] to bare["title"])
        assertFalse("purl" in bare)
        val lyricVideo = songTags(VideoProbe(200.0, 1, "aac", tags = mapOf("title" to "Artist - Song (Lyrics) [HD]")), "", "Channel", "")
        assertEquals("Artist" to "Song", lyricVideo["artist"] to lyricVideo["title"])
    }

    @Test
    fun tagFileAndPictureBlock() {
        assertEquals(";FFMETADATA1\ntitle=a\\=b\\;c\\#d\\\\e\\\nf\n", ffmetadata(mapOf("title" to "a=b;c#d\\e\nf")))
        val raw = Base64.getDecoder().decode(pictureBlock("JPEG".toByteArray()))
        val buffer = ByteBuffer.wrap(raw)
        assertEquals(3, buffer.getInt())
        val mimeLength = buffer.getInt()
        assertEquals("image/jpeg", String(raw, 8, mimeLength))
        assertTrue(raw.copyOfRange(raw.size - 8, raw.size).contentEquals(ByteBuffer.allocate(4).putInt(4).array() + "JPEG".toByteArray()))
    }

    @Test
    fun theCommandMapsTheTrackCoverTagsAndChapters() {
        val mp3 = extractCommand("/v.mp4", probe, audio { copy(embedChapters = true) }, "/tags.txt", "/cover.jpg", "/a.mp3", listOf("-c:a", "libmp3lame"))
        val firstMap = mp3.indexOf("-map")
        assertEquals("0:1", mp3[firstMap + 1])
        assertEquals("2:0", mp3[mp3.subList(firstMap + 1, mp3.size).indexOf("-map") + firstMap + 2])
        assertEquals("1", mp3[mp3.indexOf("-map_metadata") + 1])
        assertEquals("0", mp3[mp3.indexOf("-map_chapters") + 1])
        assertTrue("attached_pic" in mp3 && mp3[mp3.indexOf("-id3v2_version") + 1] == "3" && mp3.last() == "/a.mp3")
        val ogg = extractCommand("/v.mp4", probe, audio(), null, "/cover.jpg", "/a.ogg", listOf("-c:a", "libvorbis"))
        assertTrue("attached_pic" !in ogg && ogg.count { it == "-i" } == 1 && ogg[ogg.indexOf("-map_metadata") + 1] == "-1")
        val wav = extractCommand("/v.mp4", probe, audio { copy(embedChapters = true) }, "/tags.txt", "/cover.jpg", "/a.wav", emptyList())
        assertTrue(wav[wav.indexOf("-map_chapters") + 1] == "-1" && "attached_pic" !in wav)
    }
}
