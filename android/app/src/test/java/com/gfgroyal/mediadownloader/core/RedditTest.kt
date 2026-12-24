package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Public Reddit posts read from the page Reddit makes for showing them on other sites. */
class RedditTest {
    private fun page(url: String, type: String, extra: String = "") = """<title>Reddit</title>
        <a href="https://www.reddit.com/r/aww/comments/90bu6w/a_cool_dog/?ref=share">post</a> $extra
        <shreddit-screenview-data data="{&quot;post&quot;:{&quot;id&quot;:&quot;t3_90bu6w&quot;,&quot;url&quot;:&quot;$url&quot;,&quot;nsfw&quot;:false,&quot;type&quot;:&quot;$type&quot;},&quot;subreddit&quot;:{&quot;name&quot;:&quot;aww&quot;}}">"""

    private val streams = """<MPD mediaPresentationDuration="PT11.796S"><Period><AdaptationSet>
        <Representation bandwidth="2416183" codecs="avc1.4d401f" frameRate="30" height="480" id="VIDEO-1" mimeType="video/mp4" width="264"><BaseURL>DASH_2_4_M</BaseURL></Representation>
        <Representation bandwidth="609915" codecs="avc1.4d401e" frameRate="30" height="240" id="VIDEO-3" mimeType="video/mp4" width="132"><BaseURL>DASH_600_K?a=1&amp;b=2</BaseURL></Representation></AdaptationSet>
        <AdaptationSet><Representation bandwidth="131111" codecs="mp4a.40.2" id="AUDIO-1" mimeType="audio/mp4"><BaseURL>audio</BaseURL></Representation></AdaptationSet></Period></MPD>"""

    @Test
    fun everyKindOfLinkNamesItsPost() {
        assertEquals(RedditLink("6rrwyj", "videos"), redditLink("https://www.reddit.com/r/videos/comments/6rrwyj/that_small_heart_attack/?utm_source=share"))
        assertEquals(RedditLink("6rrwyj"), redditLink("https://www.reddit.com/comments/6rrwyj"))
        assertEquals(RedditLink("nip71r", "creepyt0es"), redditLink("https://old.reddit.com/user/creepyt0es/comments/nip71r/stickers/"))
        assertEquals(RedditLink("hrrh23"), redditLink("https://www.reddit.com/gallery/hrrh23"))
        assertEquals(RedditLink("6rrwyj"), redditLink("https://redd.it/6rrwyj"))
        assertEquals(RedditLink(video = "zv89llsvexdz"), redditLink("https://v.redd.it/zv89llsvexdz"))
        assertNull("only Reddit knows which post a share link is", redditLink("https://www.reddit.com/r/analog/s/hKrTTvFVwZ"))
        assertNull(redditLink("https://www.reddit.com/r/aww/"))
    }

    @Test
    fun aVideoPostDownloadsWithItsSound() {
        for (type in listOf("video", "gif", "crosspost")) {
            val post = redditPost(page("https://v.redd.it/gyh95hiqc0b11", type))!!
            assertEquals(type, "gyh95hiqc0b11", post.video)
            assertEquals("https://www.reddit.com/r/aww/comments/90bu6w/a_cool_dog/", post.page)
        }
        val post = redditPost(page("https://v.redd.it/gyh95hiqc0b11", "video"))!!
        val formats = mpdFormats(streams, redditStreams(post.video))
        assertEquals(listOf("https://v.redd.it/gyh95hiqc0b11/DASH_2_4_M", "https://v.redd.it/gyh95hiqc0b11/DASH_600_K?a=1&b=2", "https://v.redd.it/gyh95hiqc0b11/audio"),
            formats.map { it["url"].text() })
        val info = infoFromReddit(RedditLink("90bu6w", "aww"), post, QuickInfo("A cool dog", "FootLoose", ""), formats, mpdSeconds(streams), "")
        assertTrue("a download can start from it", hasAddresses(info))
        val read = parseInfo(info)
        assertEquals("A cool dog", read.title)
        assertEquals("FootLoose", read.uploader)
        assertEquals(11.796, read.duration, 0.0)
        assertEquals("a portrait video's quality is its width", listOf(264, 132), read.heights)
        assertEquals(0, read.pictures)
    }

    @Test
    fun picturesAndGalleriesListTheirFullSizeFiles() {
        assertEquals(listOf("https://i.redd.it/4jculi5ocmub1.jpg"), redditPost(page("https://i.redd.it/4jculi5ocmub1.jpg", "image"))!!.pictures)
        val small = "https://preview.redd.it/now-you-can-make-posts-with-multiple-images-v0"
        val gallery = redditPost(page("https://www.reddit.com/gallery/hrrh23", "gallery", """<img src="$small-fs12v3j0z1b51.png?width=640&amp;s=1"> <img src="$small-mbr8q5j0z1b51.png?width=640"> <img src="$small-fs12v3j0z1b51.png?width=1080">"""))!!
        assertEquals(listOf("https://i.redd.it/fs12v3j0z1b51.png", "https://i.redd.it/mbr8q5j0z1b51.png"), gallery.pictures)
        val read = parseInfo(infoFromReddit(RedditLink("hrrh23"), gallery, null, emptyList(), 0.0, ""))
        assertEquals(2, read.pictures)
        assertEquals("without oEmbed the title comes from the link", "A cool dog", read.title)
        assertEquals(gallery.pictures.first(), read.thumbnail)
        // Asked for by another community's name, the page leaves the pictures out: it is asked again.
        val bare = redditPost(page("https://www.reddit.com/gallery/hrrh23", "gallery"))!!
        assertTrue(bare.gallery && bare.pictures.isEmpty())
        assertEquals("aww", redditLink(bare.page)!!.community)
    }

    @Test
    fun otherPostsSayWhatTheyHold() {
        assertEquals("https://streamable.com/abc12", redditPost(page("https://streamable.com/abc12", "link"))!!.link)
        val words = redditPost(page("https://www.reddit.com/r/aww/comments/90bu6w/a_cool_dog/", "text"))!!
        assertTrue(words.link.isEmpty() && words.video.isEmpty() && words.pictures.isEmpty())
        assertNull("a removed post", redditPost("<title>Reddit</title>"))
    }
}
