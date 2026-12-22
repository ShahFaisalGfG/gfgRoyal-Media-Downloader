package com.gfgroyal.mediadownloader.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Download options: an unusable choice is refused with advice, never with its internal value (test_options.py). */
class OptionsTest {
    private fun refusal(options: DownloadOptions): String =
        (runCatching { options.validate() }.exceptionOrNull() as IllegalArgumentException).message.orEmpty()

    @Test
    fun unusableChoicesAreExplained() {
        val cases = listOf(
            Triple(DownloadOptions(container = "avi"), "The file type you chose isn't available any more.", "avi"),
            Triple(DownloadOptions(codecProfile = "x265"), "The compatibility setting you chose isn't available any more.", "x265"),
            Triple(DownloadOptions(audioQuality = 999), "The audio quality you chose isn't available any more.", "999"),
            Triple(DownloadOptions(subtitles = "burn"), "The subtitle setting you chose isn't available any more.", "burn"),
            Triple(DownloadOptions(fragments = 40), "Parts at once must be from 1 to 16.", "Fragments"),
            Triple(DownloadOptions(items = "first five"), "such as 1:5,8", "items"),
            Triple(DownloadOptions(subtitles = "sidecar", subtitleLangs = "en, ur"), "without spaces", "en, ur"),
            Triple(DownloadOptions(container = "webm", audioTracks = "all", audioLangs = listOf("es")), "MP4 or MKV", "webm"),
            Triple(DownloadOptions(audioTracks = "languages", audioLangs = listOf("es; rm")), "look like", "x"),
            Triple(DownloadOptions(sectionStart = "2:00", sectionEnd = "1:00"), "end after it starts", "x"),
        )
        for ((options, advice, hidden) in cases) {
            val message = refusal(options)
            assertTrue(message, advice in message)
            assertFalse(message, hidden in message)
        }
        assertTrue("port must be a number" in refusal(DownloadOptions(proxy = "http://proxy:abc")))
        assertTrue("with its port" in refusal(DownloadOptions(proxy = "ftp://proxy:21")))
        assertEquals("socks5://127.0.0.1:9050", checkProxy("socks5://127.0.0.1:9050"))
    }

    @Test
    fun eachFileTypeKeepsItsOwnArchive() {
        assertEquals("best", DownloadOptions(maxHeight = 0).profile)
        assertEquals("1080p", DownloadOptions().profile)
        assertEquals("best-mkv", DownloadOptions(container = "mkv", maxHeight = 0).profile)
        assertEquals("720p-webm", DownloadOptions(container = "webm", maxHeight = 720).profile)
        assertEquals("audio-mp3-320k", DownloadOptions(kind = "audio").profile)
        assertEquals("audio-flac", DownloadOptions(kind = "audio", audioFormat = "flac").profile)
        assertEquals("720p-part", DownloadOptions(maxHeight = 720, sectionStart = "1:00").profile)
        assertEquals("ogg", DownloadOptions(kind = "audio", audioFormat = "vorbis").extension)
        assertEquals("", DownloadOptions(kind = "audio", audioFormat = "best").extension)
        assertEquals("1m23s-end", DownloadOptions(sectionStart = "1:23").sectionLabel)
    }

    @Test
    fun savedOptionsReadLikeTheDesktopsFromDict() {
        assertEquals(DownloadOptions(), DownloadOptions.fromJson("{}"))
        assertEquals(DownloadOptions(), DownloadOptions.fromJson("not json"))
        // Unknown keys and values of the wrong type are dropped; the defaults stay.
        val read = DownloadOptions.fromJson("""{"kind":"audio","max_height":"720","fragments":4.5,"lyrics":1,"later":true,
            "audio_langs":["es",3],"videos_at_once":2,"embed_metadata":true}""")
        assertEquals(DownloadOptions(kind = "audio", videosAtOnce = 2, embedMetadata = true), read)
        val options = DownloadOptions(kind = "audio", audioFormat = "flac", audioLangs = listOf("es"), sectionStart = "1:00")
        assertEquals(options, DownloadOptions.fromJson(options.toJson()))
        assertTrue("\"audio_format\":\"flac\"" in options.toJson())
    }
}
