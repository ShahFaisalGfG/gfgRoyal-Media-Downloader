package com.gfgroyal.mediadownloader.ui

import com.gfgroyal.mediadownloader.core.PHASE_DOWNLOAD
import com.gfgroyal.mediadownloader.core.PHASE_POST
import com.gfgroyal.mediadownloader.core.PHASE_WAIT
import com.gfgroyal.mediadownloader.core.Snapshot
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class DescribeTest {
    private val mb = 1024L * 1024

    @Test
    fun theCardLineIsShortAndNumbersFirst() {
        val running = Snapshot(phase = PHASE_DOWNLOAD, stage = "Downloading", downloaded = 205 * mb, total = 606 * mb,
            itemFraction = 205.0 / 606, speed = 12.9 * mb, eta = 30)
        assertEquals("34% \u00b7 205 of 606 MB \u00b7 12.9 MB/s \u00b7 30 s left", running.cardLine())
        assertEquals(0.338, running.shownFraction()!!, 0.001)
        val list = running.copy(itemIndex = 2, itemCount = 4)
        assertEquals("2 of 4 \u00b7 34% \u00b7 205 of 606 MB \u00b7 12.9 MB/s \u00b7 30 s left", list.cardLine())
    }

    @Test
    fun conversionsAndWaitsReadPlainly() {
        // Until the first bytes arrive a download is starting, whatever yt-dlp calls it.
        val early = Snapshot(stage = "Downloading", phase = PHASE_DOWNLOAD, total = 26_455_880)
        assertEquals(listOf("Starting", "Starting", null), listOf(early.cardLine(), early.describe(), early.shownFraction()))
        // A site that doesn't say how large a file is gets no total: a guess would wander.
        val unlisted = Snapshot(stage = "Downloading", phase = PHASE_DOWNLOAD, downloaded = 33 * 1024 * 1024, total = 154 * 1024 * 1024, sizeApprox = true, piecesFraction = 0.21)
        assertEquals("21% \u00b7 33.0 MB", unlisted.cardLine())
        assertEquals("Downloading 21% \u00b7 33.0 MB", unlisted.describe())
        assertEquals("40% \u00b7 Converting to MP3", Snapshot(phase = PHASE_POST, stage = "Converting to MP3", convertFraction = 0.4).cardLine())
        val wait = Snapshot(phase = PHASE_WAIT, stage = "Waiting", reason = "the site asked to slow down", convertFraction = 0.4)
        assertEquals("Waiting \u00b7 the site asked to slow down", wait.cardLine())
        assertNull(wait.shownFraction())
        assertEquals("Starting", Snapshot(stage = "Starting").cardLine())
    }

    @Test
    fun sizesShareTheirUnitWhenTheyCan() {
        assertEquals("205 of 606 MB", bytesOf(205 * mb, 606 * mb))
        assertEquals("820 KB of 1.2 GB", bytesOf(820 * 1024L, (1.2 * 1024 * mb).toLong()))
        assertEquals("205 of ~606 MB", bytesOf(205 * mb, 606 * mb, approx = true))
    }
}
