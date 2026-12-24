package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Public Vimeo videos read from the player Vimeo makes for other sites. */
class VimeoTest {
    private val config = STRICT_JSON.parseToJsonElement("""{"video":{"id":76979871,"title":"The New Vimeo Player","duration":60,
        "share_url":"https://vimeo.com/76979871","thumbnail_url":"https://i.vimeocdn.com/1.jpg","owner":{"name":"Vimeo"}},
        "request":{"files":{"hls":{"default_cdn":"b","cdns":{"a":{"url":"https://a.example/m.m3u8"},"b":{"avc_url":"https://b.example/x/y/m.m3u8","url":"https://b.example/other.m3u8"}}}},
          "text_tracks":[{"lang":"en","url":"https://captions.vimeo.com/1.vtt"}]}}""") as JsonObject
    private val master = """#EXTM3U
        #EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="subs",NAME="English",LANGUAGE="en",URI="../sub.m3u8"
        #EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio-high",NAME="English",LANGUAGE="en",CHANNELS="2",URI="../a.m3u8?st=audio"

        #EXT-X-STREAM-INF:SUBTITLES="subs",BANDWIDTH=3063040,AVERAGE-BANDWIDTH=2400000,RESOLUTION=1280x720,FRAME-RATE=23.976,CODECS="avc1.64001F,mp4a.40.2",AUDIO="audio-high"
        ../v720.m3u8
        #EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,CODECS="avc1.64001F,mp4a.40.2",AUDIO="audio-high"
        ../v360.m3u8"""

    @Test
    fun aVideosPlayerIsAskedForByItsNumberAndKey() {
        assertEquals("https://player.vimeo.com/video/76979871", vimeoPlayer("https://vimeo.com/76979871"))
        assertEquals("https://player.vimeo.com/video/75629013", vimeoPlayer("http://vimeo.com/channels/keypeele/75629013"))
        assertEquals("https://player.vimeo.com/video/393756517?h=0a1b2c", vimeoPlayer("https://vimeo.com/393756517/0a1b2c"))
        assertEquals("https://player.vimeo.com/video/393756517?h=0a1b2c", vimeoPlayer("https://player.vimeo.com/video/393756517?h=0a1b2c"))
        assertEquals("", vimeoPlayer("https://vimeo.com/staff"))
    }

    @Test
    fun plainFilesComeFirstAndProtectionIsSaid() {
        val page = """<script>window.playerConfig = {"video":{"id":1,"title":"A } \" { b"},"request":{"files":{"progressive":[
            {"url":"https://p.example/1080.mp4","width":1920,"height":1080,"fps":24,"quality":"1080p"}]}}}; var after = {};</script>"""
        val found = vimeoConfig(page)!!
        assertEquals("A } \" { b", found["video"].obj!!["title"].text())
        assertEquals(false, vimeoProtected(found))
        val file = JsonObject(vimeoFiles(found).single() + ("filesize" to kotlinx.serialization.json.JsonPrimitive(5000)))
        assertEquals("a plain file holds the sound too", 5000L, parseInfo(infoFromVimeo(found, vimeoFormats(listOf(file), emptyList()))!!).heightSizes[1080])
        val pieces = hlsFormats(master, "https://b.example/x/y/m.m3u8", 60.0)
        assertEquals("the files miss a quality, so the pieces are offered", pieces, vimeoFormats(listOf(file), pieces))
        val files = listOf(720, 360).map { JsonObject(file + ("height" to kotlinx.serialization.json.JsonPrimitive(it))) }
        assertEquals(files, vimeoFormats(files, pieces))
        assertTrue(vimeoProtected(STRICT_JSON.parseToJsonElement("""{"request":{"drm":{"cdms":{"widevine":{}}}}}""") as JsonObject))
        assertNull(vimeoConfig("<html>Sorry</html>"))
        assertNull("cut short", vimeoConfig(page.take(120)))
    }

    @Test
    fun theVideosQualitiesSoundAndSubtitlesAreRead() {
        val streams = vimeoStreams(config)
        assertEquals("https://b.example/x/y/m.m3u8", streams)
        val info = infoFromVimeo(config, hlsFormats(master, streams, 60.0))!!
        assertTrue(hasAddresses(info))
        val formats = info["formats"].array!!.map { it as JsonObject }
        assertEquals(listOf("https://b.example/x/a.m3u8?st=audio", "https://b.example/x/v720.m3u8", "https://b.example/x/v360.m3u8"), formats.map { it["url"].text() })
        assertEquals("sound is a stream of its own", listOf("mp4a", "none", "none"), formats.map { it["acodec"].text() })
        val read = parseInfo(info)
        assertEquals(listOf(720, 360), read.heights)
        assertEquals(18_000_000L, read.heightSizes[720])
        assertEquals(listOf("en"), read.subtitleLangs)
        assertEquals("Vimeo", read.uploader)
    }

    @Test
    fun aPlayerWithoutStreamsIsNoVideo() {
        assertNull(infoFromVimeo(config, emptyList()))
        assertEquals("", vimeoStreams(JsonObject(emptyMap())))
    }
}
