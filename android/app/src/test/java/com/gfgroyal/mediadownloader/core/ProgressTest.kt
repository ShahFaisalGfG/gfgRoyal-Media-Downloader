package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Output parsing and the progress snapshot, replaying the lines the desktop tests feed (progress.json). */
class ProgressTest {
    @get:Rule
    val temp = TemporaryFolder()

    private fun Snapshot.asMap(): Map<String, Any?> = mapOf(
        "stage" to stage, "title" to title, "playlist_title" to playlistTitle, "thumbnail" to thumbnail,
        "item_id" to itemId, "item_index" to itemIndex.toDouble(), "item_count" to itemCount.toDouble(),
        "items_done" to itemsDone.toDouble(), "archived" to archived.toDouble(), "downloaded" to downloaded.toDouble(),
        "total" to total.toDouble(), "speed" to speed, "eta" to eta.toDouble(), "fragment" to fragment,
        "item_fraction" to itemFraction, "overall" to overall, "is_live" to isLive, "page" to page.toDouble(),
        "wait_seconds" to waitSeconds.toDouble(), "duration" to duration, "convert_fraction" to convertFraction,
        "phase" to phase, "reason" to reason, "size_approx" to sizeApprox,
    )

    @Test
    fun everyLineMovesTheSnapshotAsOnTheDesktop() {
        for (scenario in (Vectors.load("progress.json") as JsonArray).map { it.jsonObject }) {
            val name = scenario.getValue("name").string
            val tracker = ProgressTracker(convertLabel = if (name == "audio") "MP3" else "")
            for ((step, data) in scenario.getValue("steps").jsonArray.map { it.jsonObject }.withIndex()) {
                val event = tracker.feed(data.getValue("stream").string, data.getValue("line").string)
                val where = "$name, line ${step + 1}"
                assertEquals(where, data.getValue("kind").string, event.kind)
                val expected = plain(data.getValue("snapshot")) as Map<*, *>
                val actual = tracker.snapshot().asMap()
                for ((key, value) in expected) {
                    val got = actual[key]
                    if (value is Double && got is Double) assertEquals("$where: $key", value, got, 1e-9)
                    else assertEquals("$where: $key", value, got)
                }
                assertEquals(where, data.getValue("list_file").string, tracker.popListFile())
            }
            assertEquals(name, plain(scenario["files"]), tracker.files.map { plain(it) })
            assertEquals(name, plain(scenario["errors"]), tracker.errors.map { mapOf("text" to it.text, "id" to it.itemId) })
            assertEquals(name, scenario.getValue("warnings").strings, tracker.warnings.map { it.text })
            assertEquals(name, scenario.getValue("archived_ids").strings, tracker.archivedIds)
            assertEquals(name, scenario.getValue("partials").strings, tracker.partials.sorted())
            assertEquals(name, scenario.getValue("received").jsonPrimitive.boolean, tracker.received)
            assertEquals(name, plain(scenario["updates"]), tracker.takeUpdates().map { listOf(it.first, it.second) })
        }
    }

    @Test
    fun onlyTheRunsOwnMarkerCounts() {
        val line = "@@gfgr:file {\"filepath\":\"//host/share/a.mp3\"}"
        assertEquals("log", parseLine("out", line, "@@gfgr-0123456789abcdef:").kind)
        assertEquals("file", parseLine("out", line.replace("@@gfgr:", "@@gfgr-0123456789abcdef:"), "@@gfgr-0123456789abcdef:").kind)
    }

    /**
     * The total is the size shown beside the quality that was picked, from start to end: a listed size,
     * exact or worked out, isn't moved by yt-dlp's running estimate, which changes with every piece.
     */
    @Test
    fun aListedSizeHoldsStillWhileAStreamComesInPieces() {
        val tracker = ProgressTracker()
        tracker.feed("out", "@@gfgr:item {\"id\":\"aaaaaaaaaaa\",\"title\":\"Film\"}")
        tracker.feed("out", "@@gfgr:parts [{\"format_id\":\"401\",\"filesize_approx\":1000000},{\"format_id\":\"251\",\"filesize\":200000}]")
        fun piece(format: String, done: Int, estimate: Int) = tracker.feed("out",
            "@@gfgr:dl {\"p\":{\"status\":\"downloading\",\"downloaded_bytes\":$done,\"total_bytes_estimate\":$estimate," +
                "\"fragment_index\":3,\"fragment_count\":40},\"i\":{\"format_id\":\"$format\"}}")
        // yt-dlp's first guesses for a 26 MB file went 1 KB, 38 KB, 155 KB, 77 KB, 272 KB...
        val totals = listOf(1024, 38912, 155648, 77824, 272384, 2_400_000, 900_000).mapIndexed { index, estimate ->
            piece("401", 1000 * (index + 1), estimate)
            tracker.snapshot().total
        }
        assertEquals(setOf(1200000L), totals.toSet())
        assertEquals(true, tracker.snapshot().sizeApprox)
        assertEquals("how far it is goes with the sizes shown", 7000 / 1_200_000.0, tracker.snapshot().itemFraction, 1e-6)
        // The exact listed audio size isn't moved by an estimate.
        piece("251", 10000, 260000)
        assertEquals(1200000L, tracker.snapshot().total)
        // An exact live size replaces the guess, and the total is no longer an estimate.
        tracker.feed("out", "@@gfgr:dl {\"p\":{\"status\":\"downloading\",\"downloaded_bytes\":500000,\"total_bytes\":480000},\"i\":{\"format_id\":\"401\"}}")
        assertEquals(680000L, tracker.snapshot().total)
        assertEquals(false, tracker.snapshot().sizeApprox)
    }

    /** Dailymotion lists no sizes, and yt-dlp's estimates of them went 145 MB, 282 MB, 146 MB: none is shown. */
    @Test
    fun anUnlistedStreamIsMeasuredByItsPieces() {
        val tracker = ProgressTracker()
        tracker.feed("out", "@@gfgr:item {\"id\":\"aaaaaaaaaaa\",\"title\":\"Film\"}")
        tracker.feed("out", "@@gfgr:parts [{\"format_id\":\"video\"},{\"format_id\":\"sound\"}]")
        fun piece(format: String, index: Int, estimate: Int, status: String = "downloading"): Pair<Long, Double> {
            tracker.feed("out", "@@gfgr:dl {\"p\":{\"status\":\"$status\",\"downloaded_bytes\":1000,\"total_bytes_estimate\":$estimate," +
                "\"fragment_index\":$index,\"fragment_count\":100},\"i\":{\"format_id\":\"$format\"}}")
            return tracker.snapshot().let { it.total to it.itemFraction }
        }
        assertEquals(listOf(0L to 0.005, 0L to 0.02, 0L to 0.25), listOf(piece("video", 1, 145_000), piece("video", 4, 282_000), piece("video", 50, 146_000)))
        piece("video", 100, 146_000, status = "finished")
        assertEquals("the video is one of two streams", 0L to 0.75, piece("sound", 50, 9_000))
    }

    /** A YouTube song the app's own step splits: yt-dlp lists no size for a single file, so the step says it. */
    @Test
    fun aSplitSongKeepsItsSize() {
        val tracker = ProgressTracker()
        tracker.feed("out", "@@gfgr:item {\"id\":\"aaaaaaaaaaa\",\"title\":\"Song\"}")
        tracker.feed("out", "@@gfgr:parts NA")
        // The lyrics come first, and are no part of the song.
        for (status in listOf("downloading", "finished")) {
            tracker.feed("out", "@@gfgr:dl {\"p\":{\"status\":\"$status\",\"downloaded_bytes\":6000,\"total_bytes\":6000},\"i\":{}}")
        }
        tracker.feed("out", "[GfgmdStreams] second server answered in 1.1 s")
        tracker.feed("out", "[GfgmdStreams] 251: 6000000 bytes, in pieces")
        val shown = listOf(0 to 0, 1_494_000 to 0, 4_194_304 to 1).map { (done, index) ->
            tracker.feed("out", "@@gfgr:dl {\"p\":{\"status\":\"downloading\",\"downloaded_bytes\":$done,\"total_bytes_estimate\":8388608," +
                "\"fragment_index\":$index,\"fragment_count\":2},\"i\":{\"format_id\":\"251\"}}")
            tracker.snapshot().let { it.total to it.itemFraction }
        }
        assertEquals(listOf(6_000_000L to 0.001, 6_000_000L to 0.25, 6_000_000L to 4_200_304 / 6_000_000.0), shown)
        assertEquals(false, tracker.snapshot().sizeApprox)
    }

    /** A resumed stream that never moves received nothing, whatever its partial file holds. */
    @Test
    fun onlyNewBytesCountAsReceived() {
        val tracker = ProgressTracker()
        tracker.feed("out", "@@gfgr:item {\"id\":\"aaaaaaaaaaa\",\"title\":\"Film\"}")
        val received = listOf(5000, 5000, 5001).map { done ->
            tracker.feed("out", "@@gfgr:dl {\"p\":{\"status\":\"downloading\",\"downloaded_bytes\":$done,\"total_bytes\":9000},\"i\":{\"format_id\":\"137\"}}")
            tracker.received
        }
        assertEquals(listOf(false, false, true), received)
    }

    @Test
    fun aDownloadThatStopsMovingIsStalled() {
        var now = 0L
        val tracker = ProgressTracker(clock = { now })
        tracker.feed("out", "@@gfgr:item {\"id\":\"aaaaaaaaaaa\",\"title\":\"Song\"}")
        val line = "@@gfgr:dl {\"p\":{\"status\":\"downloading\",\"downloaded_bytes\":0,\"total_bytes\":1000},\"i\":{\"format_id\":\"137\"}}"
        tracker.feed("out", line)
        now = 300
        tracker.feed("out", line) // the same line again is no progress
        assertEquals("aaaaaaaaaaa", tracker.stalled(200))
        tracker.feed("out", line.replace("\"downloaded_bytes\":0", "\"downloaded_bytes\":500"))
        assertEquals("", tracker.stalled(200))
        tracker.markStage("Trying again in 20 seconds", PHASE_WAIT)
        now = 900
        assertEquals("", tracker.stalled(200))
        assertEquals(0L, tracker.snapshot().total)
    }

    @Test
    fun audioConversionProgressComesFromFfmpegsFile() {
        val progress = temp.newFile("convert.progress")
        val since = System.currentTimeMillis()
        progress.writeText("out_time_us=20000000\nspeed=8.0x\nprogress=continue\nout_time_us=50000000\nspeed=10.0x\n")
        assertEquals(50.0 to 10.0, readConvertProgress(progress, since))
        assertNull(readConvertProgress(progress, since + 60_000)) // an older song's file
        assertNull(readConvertProgress(temp.root.resolve("missing"), 0))
    }

    @Test
    fun playlistFilesListVideosButNotTabs() {
        val info = STRICT_JSON.parseToJsonElement("""{"id":"UCx","entries":[
            {"_type":"url","ie_key":"YoutubeTab","id":"UCx","url":"https://www.youtube.com/@x/videos"},
            {"_type":"url","ie_key":"Youtube","id":"aaaaaaaaaaa","title":"One","duration":61,
             "url":"https://www.youtube.com/watch?v=aaaaaaaaaaa",
             "thumbnails":[{"url":"https://i.ytimg.com/small.jpg","width":120},{"url":"https://i.ytimg.com/medium.jpg","width":336}]},
            {"title":"No ID"}]}""") as JsonObject
        assertEquals(listOf(ListedEntry("aaaaaaaaaaa", "One", 12, 61.0, "https://www.youtube.com/watch?v=aaaaaaaaaaa",
            "https://i.ytimg.com/medium.jpg")), listedEntries(info, offset = 10))
        val chosen = STRICT_JSON.parseToJsonElement("""{"entries":[{"id":"b","title":"B"},{"id":"d","title":"D"}],"requested_entries":[2,4]}""") as JsonObject
        assertEquals(listOf("b" to 2, "d" to 4), listedEntries(chosen).map { it.id to it.index })
        assertTrue(stageOf("FFmpegThumbnailsConvertor") == "Preparing the cover" && stageOf("ExtractAudio", "MP3") == "Converting to MP3")
    }
}
