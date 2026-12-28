package com.gfgroyal.mediadownloader.core

import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The video a page plays, found as the desktop finds it in the pages of its own tests (pages.json). */
class PageMediaTest {
    private val vectors = Vectors.load("pages.json").jsonObject

    /** Answers from memory: the texts of lists by address, and files by address. */
    private class Answers(val texts: Map<String, String> = emptyMap(), val files: Map<String, PageFile> = emptyMap()) : PageFetcher {
        override suspend fun text(address: String, request: PageRequest) = texts[address]?.let { address to it }
        override suspend fun file(request: PageRequest) = files[request.address] ?: PageFile()
    }

    private fun page(data: JsonObject): Page {
        val cookies = data.getValue("cookies").jsonArray.map { it.jsonObject }.map { cookie ->
            Cookie(cookie.getValue("domain").string, cookie.getValue("path").string, cookie.getValue("name").string, cookie.getValue("value").string,
                cookie.getValue("secure").jsonPrimitive.boolean, maxOf(0, cookie.getValue("expires").jsonPrimitive.double.toLong()))
        }
        val players = data.getValue("players").jsonArray.map { it.jsonObject }.map { player ->
            PagePlayer(player.getValue("source").string, player.getValue("duration").jsonPrimitive.double, player.getValue("width").jsonPrimitive.int,
                player.getValue("height").jsonPrimitive.int, player.getValue("playing").jsonPrimitive.boolean)
        }
        return Page(data.getValue("address").string, data.getValue("title").string, data.getValue("user_agent").string,
            data.getValue("private").jsonPrimitive.boolean, data.getValue("image").string, players) { address ->
            val host = urlSplit(address).hostname
            cookies.filter { host == it.domain.trimStart('.') || (it.domain.startsWith(".") && host.endsWith(it.domain)) }
        }
    }

    private fun PageVideo.asMap(private: Boolean): Map<String, Any?> = mapOf(
        "info" to withoutNulls(if (private) JsonObject(info - "id") else info), "kind" to kind.name.lowercase(), "duration" to duration,
        "height" to height.toDouble(), "size" to size.toDouble(), "playing" to playing, "address" to address, "parts" to parts.sorted())

    @Test
    fun pagesAreReadAsOnTheDesktop() = runTest {
        for (case in vectors.getValue("pages").jsonArray.map { it.jsonObject }) {
            val page = page(case.getValue("page").jsonObject)
            val requests = case.getValue("requests").jsonArray.map { it.jsonObject }.map { request ->
                PageRequest(request.getValue("address").string, StreamKind.valueOf(request.getValue("kind").string.uppercase()),
                    request.getValue("extension").string, request.getValue("referer").string, request.getValue("origin").string)
            }
            val answers = Answers(case.getValue("texts").jsonObject.mapValues { it.value.string },
                case.getValue("sizes").jsonObject.mapValues { PageFile(size = it.value.jsonPrimitive.long) })
            val media = readPage(page, requests, answers)
            val expected = case.getValue("videos").jsonArray.map { video ->
                val map = withoutNulls(video) as Map<*, *>
                val info = map["info"] as Map<*, *>
                map + mapOf("info" to if (page.private) info - "id" else info, "parts" to (map["parts"] as List<*>).map { "$it" }.sorted())
            }
            assertEquals("$requests", expected, media.videos.map { it.asMap(page.private) })
            assertEquals(case.getValue("clear").jsonPrimitive.int, media.videos.indexOfFirst { it === media.clear })
            assertEquals(case.getValue("protected").jsonPrimitive.boolean, media.protected)
        }
    }

    @Test
    fun addressesAreToldApartAsOnTheDesktop() {
        for (case in vectors.getValue("kinds").jsonArray.map { it.jsonObject }) {
            val found = streamKind(case.getValue("address").string, case.getValue("type").string)
            assertEquals("$case", case.getValue("kind").string, found?.first?.name.orEmpty().lowercase())
            assertEquals("$case", case.getValue("extension").string, found?.second.orEmpty())
        }
    }

    @Test
    fun whatIsTypedInTheAddressBarOpensAsOnTheDesktop() {
        for (case in vectors.getValue("typed").jsonArray.map { it.jsonObject }) {
            val (typed, address) = case.getValue("typed").string to case.getValue("address").string
            assertEquals("$case", address, browseAddress(typed))
            assertEquals("a tile takes no search: $case", if (address.startsWith(SEARCH_PAGE.removeSuffix("%s"))) "" else address, webAddress(typed))
        }
    }

    @Test
    fun theSpeedDialIsTheDesktops() {
        assertEquals(vectors.getValue("startPages").jsonArray.map { it.strings }, START_PAGES.map { it.toList() })
        for (case in vectors.getValue("icons").jsonArray.map { it.jsonObject }) {
            assertEquals("$case", case.getValue("links").strings, iconLinks(case.getValue("html").string, case.getValue("page").string))
        }
    }

    @Test
    fun onlyWhatMayBeMediaIsRemembered() {
        val requests = PageRequests()
        assertTrue(requests.add("https://a.test/master.m3u8"))
        assertFalse("seen before", requests.add("https://a.test/master.m3u8"))
        assertTrue("a list by its name", requests.add("https://a.test/api/manifest?id=7"))
        assertTrue("part of a file", requests.add("https://a.test/get?id=7", ranged = true))
        for (other in listOf("https://a.test/app.js", "https://a.test/get?id=8", "https://a.test/hls/seg-1.ts", "https://a.test/chunk-2.m4s",
            "https://a.test/playlist.css", "blob:https://a.test/1", "data:video/mp4;base64,AA")) assertFalse(other, requests.add(other, ranged = other.endsWith("m4s")))
        assertEquals(listOf(StreamKind.HLS, StreamKind.HLS, StreamKind.FILE), requests.all().sortedBy { it.kind }.map { it.kind })
    }

    /** Android tells no content types, so an address that says nothing is asked for what it is. */
    @Test
    fun guessesAreCheckedWithTheirServer() = runTest {
        val list = "#EXTM3U\n#EXTINF:9,\na.ts\n#EXT-X-ENDLIST"
        val requests = PageRequests().apply {
            add("https://a.test/get?id=1", ranged = true)
            add("https://a.test/get?id=2", ranged = true)
            add("https://a.test/get?id=3", ranged = true)
            add("https://a.test/dashboard")
        }.all()
        val media = readPage(Page("https://a.test/", "A", "UA"), requests, Answers(
            texts = mapOf("https://a.test/get?id=2" to list, "https://a.test/dashboard" to "<html></html>"),
            files = mapOf("https://a.test/get?id=1" to PageFile("video/webm", 7), "https://a.test/get?id=2" to PageFile("application/x-mpegURL"),
                "https://a.test/get?id=3" to PageFile("application/json", 9))))
        assertEquals(listOf("https://a.test/get?id=2" to StreamKind.HLS, "https://a.test/get?id=1" to StreamKind.FILE), media.videos.map { it.address to it.kind })
        assertEquals("webm", media.videos[1].info["formats"].array!![0].obj!!["ext"].text())
    }

    @Test
    fun aPlayersOwnFileCountsAsAsked() {
        val page = Page("https://a.test/watch", "A", "UA", players = listOf(
            PagePlayer("https://a.test/film.mp4", 9.0, 1920, 1080, true), PagePlayer("https://a.test/stream/9", 9.0, 0, 0, false),
            PagePlayer("blob:https://a.test/2", 9.0, 0, 0, false), PagePlayer("https://a.test/known.m3u8", 9.0, 0, 0, false)))
        val all = withPlayers(listOf(PageRequest("https://a.test/known.m3u8", StreamKind.HLS)), page)
        assertEquals(listOf("https://a.test/known.m3u8", "https://a.test/film.mp4", "https://a.test/stream/9"), all.map { it.address })
        assertEquals("https://a.test/watch", all[1].referer)
    }

    @Test
    fun aPagesAnswersAreNotTrusted() {
        val (players, image) = readPlayers(listOf("nonsense", "[]", """{"image": 7, "players": [{"source": "https://a.test/1.mp4", "duration": -4, "width": "x", "playing": "yes"}, 3]}""",
            """{"image": "https://a.test/i.jpg", "players": []}"""))
        assertEquals(listOf(PagePlayer("https://a.test/1.mp4", 0.0, 0, 0, false)), players)
        assertEquals("https://a.test/i.jpg", image)
        assertEquals("", readPlayers(listOf("""{"image": "http://a.test/i.jpg", "players": []}""")).second)
    }

    @Test
    fun downloadTakesTheVideoThatPlays() {
        val resting = PagePlayer("https://a.test/1.mp4", shown = 900)
        val stopped = PagePlayer("https://a.test/2.mp4", playing = true, shown = 500)
        val playing = PagePlayer("https://a.test/3.mp4", playing = true, running = true, shown = 100)
        assertEquals(playing, currentPlayer(listOf(resting, stopped, playing)))
        assertEquals("the larger of two", playing.copy(shown = 300), currentPlayer(listOf(playing, playing.copy(shown = 300))))
        assertEquals("stopped part-way", stopped, currentPlayer(listOf(resting, stopped)))
        assertNull(currentPlayer(listOf(resting)))
    }

    @Test
    fun aPressedButtonMeansItsOwnVideo() {
        fun video(address: String, seconds: Double) = PageVideo(JsonObject(emptyMap()), StreamKind.HLS, seconds, address = address)
        val (short, long) = video("https://a.test/short.m3u8", 12.0) to video("https://a.test/long.m3u8", 600.0)
        val media = PageMedia(listOf(long, short))
        assertEquals("by its length", short, media.shownBy(PagePlayer("blob:https://a.test/1", 12.4)))
        assertEquals("by its address", short, media.shownBy(PagePlayer("https://a.test/short.m3u8")))
        assertNull("none of these", media.shownBy(PagePlayer("blob:https://a.test/1", 90.0)))
        assertNull("which isn't told", media.shownBy(PagePlayer("blob:https://a.test/1")))
        assertEquals("the only one", long, PageMedia(listOf(long)).shownBy(PagePlayer("blob:https://a.test/1")))
        assertNull("a preview's file isn't the film", PageMedia(listOf(short)).shownBy(PagePlayer("blob:https://a.test/1", 600.0)))
    }

    @Test
    fun whileAnAdvertPlaysTheVideoAfterItIsMeant() {
        fun video(name: String, seconds: Double) = PageVideo(JsonObject(emptyMap()), StreamKind.HLS, seconds, address = "https://a.test/$name")
        val (advert, film) = video("advert.m3u8", 12.0) to video("film.m3u8", 600.0)
        val media = PageMedia(listOf(advert, film))
        val shown = PagePlayer("blob:https://a.test/1", 12.0, playing = true, running = true)
        val resting = PagePlayer("blob:https://a.test/2", 600.0)
        assertEquals("said by the player", film, media.meantBy(shown.copy(advert = true), listOf(shown, resting), known = true))
        assertEquals("a file of its own", film, media.meantBy(PagePlayer(advert.address, advert = true), emptyList(), known = false))
        assertEquals("a longer video waits", film, media.meantBy(shown, listOf(shown), known = false))
        assertEquals("the film has its own player", advert, media.meantBy(shown, listOf(shown, resting), known = false))
        assertEquals("a feed loads ahead", advert, media.meantBy(shown, listOf(shown), known = true))
        assertEquals("a post's video", advert, media.meantBy(shown.copy(link = "https://a.test/p/1"), listOf(shown), known = false))
        assertNull("the film isn't there yet", PageMedia(listOf(advert)).meantBy(shown.copy(advert = true), listOf(shown), known = false))
        val untold = video("film.mp4", 0.0)
        assertEquals("of unknown length", untold, PageMedia(listOf(advert, untold)).meantBy(shown.copy(advert = true), listOf(shown), known = false))
    }

    @Test
    fun theListsAPageNamesAreReadAsItsPlayerWould() {
        val told = """{"seconds": 54, "named": ["https://site.test/a.m3u8", "https://cdn.test/b.mpd", "https://cdn.test/c.mp4", 5]}"""
        val (lists, seconds) = readNamed(listOf("nonsense", "[]", told), "https://site.test/watch/8")
        assertEquals(54.0, seconds, 0.0)
        assertEquals(listOf(
            PageRequest("https://site.test/a.m3u8", StreamKind.HLS, "", "https://site.test/"),
            PageRequest("https://cdn.test/b.mpd", StreamKind.DASH, "", "https://site.test/", "https://site.test"),
        ), lists)
    }

    @Test
    fun theVideoOfAPageOpenedOnlyToReadIt() {
        fun chosen(lengths: List<Int>, seconds: Int = 0, player: Int = 0, asked: Set<Int> = emptySet()): Double? {
            val videos = lengths.map { PageVideo(JsonObject(emptyMap()), StreamKind.HLS, it.toDouble(), 1080, address = "$it") } +
                PageVideo(JsonObject(emptyMap()), StreamKind.FILE, 600.0, 480, address = "file")
            return linkedVideo(PageMedia(videos), listOf(PagePlayer(duration = player.toDouble())), seconds.toDouble(), asked.map { "$it" }.toSet())?.duration
        }
        assertEquals(600.0, chosen(listOf(30, 600), seconds = 600)) // the page says how long its video is
        assertEquals(600.0, chosen(listOf(30, 600), player = 600)) // or its player does
        assertNull(chosen(listOf(30, 600), seconds = 300))
        assertEquals(600.0, chosen(listOf(30, 600), asked = setOf(30))) // an advert's list is asked for first
        assertEquals(600.0, chosen(listOf(400, 600), asked = setOf(600)))
        assertNull(chosen(listOf(400, 600))) // two could be it
        assertNull(chosen(listOf(30), asked = setOf(30))) // an advert's, or a trailer's
    }

    @Test
    fun whatAPageTellsByItself() {
        assertEquals(true, readWord("""{"playing": true}""").playing)
        val press = readWord("""{"press": {"source": "blob:x", "duration": 9.5, "link": "https://a.test/post/1", "shown": 40}}""")
        assertNull(press.playing)
        assertEquals(PagePlayer("blob:x", 9.5, shown = 40, link = "https://a.test/post/1"), press.pressed)
        assertEquals("only web links", "", readWord("""{"press": {"link": "javascript:1"}}""").pressed?.link)
        for (text in listOf("", "7", "[]", """{"press": 3}""")) assertNull(readWord(text).pressed ?: readWord(text).playing)
    }

    @Test
    fun aPrivateVideoNamesNoPage() {
        val info = STRICT_JSON.parseToJsonElement("""{"id": "7", "title": "Film", "webpage_url": "https://a.test/7", "description": "x", "formats": []}""") as JsonObject
        val told = nameless(info)
        assertEquals(setOf("id", "title", "formats"), told.keys)
        assertFalse(told["id"].text() == "7")
        assertEquals(PRIVATE_SITE, pageSource("7", "https://a.test/7", private = true).site)
    }

    @Test
    fun aRefusedPageVideoAsksForItsPage() {
        val expired = forPageVideo(classify("HTTP Error 403: Forbidden")).category
        assertEquals(listOf("page_expired", "open_browser"), listOf(expired.key, expired.action))
        assertEquals("network", forPageVideo(classify("getaddrinfo failed")).category.key)
        assertNull(PageMedia().clear)
    }
}
