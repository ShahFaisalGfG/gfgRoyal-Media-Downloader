package com.gfgroyal.mediadownloader.ui

import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.PHASE_DOWNLOAD
import com.gfgroyal.mediadownloader.core.Snapshot
import com.gfgroyal.mediadownloader.data.Job
import com.gfgroyal.mediadownloader.data.JobOrigin
import com.gfgroyal.mediadownloader.data.JobState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class VaultDownloadsTest {
    private val names = mapOf("a1" to "Personal")
    private val totals = VaultTotals()

    private fun row(id: Long, vault: String = "a1", state: String = JobState.QUEUED, progress: Double = 0.0, live: Snapshot? = null, saved: Int = 0,
                    message: String = "", origin: String = "") =
        JobRow(Job(id = id, url = "https://fake.test/$id", title = "Title $id", kind = "video", optionsJson = DownloadOptions(vault = vault, vaultPin = vault).toJson(),
            sourceKind = "video", state = state, progress = progress, saved = saved, message = message, origin = origin), live)

    private fun group(vararg rows: JobRow, saved: Map<String, Set<Long>> = emptyMap(), open: Set<String> = emptySet()) =
        totals.group(rows.toList(), names, saved, open)

    private fun vault(vararg rows: JobRow, saved: Set<Long> = emptySet()) = group(*rows, saved = mapOf("a1" to saved)).single() as VaultRow

    @Test
    fun aLockedVaultSaysNothingOfItsDownloads() {
        val items = group(row(5), row(4, vault = ""), row(3, origin = JobOrigin.PRIVATE), row(2, vault = "b2"))
        assertEquals(listOf("Personal", "Title 4", "Vault"), items.map { if (it is VaultRow) it.name else (it as JobRow).job.title })
        val card = items[0] as VaultRow
        assertEquals(emptyList<JobRow>(), card.rows)
        assertEquals("Waiting \u00b7 0 of 2 saved", card.headline)
        assertFalse(items[0].toString().contains("Title") || items[0].toString().contains("fake.test"))
    }

    @Test
    fun anOpenVaultListsThemAndTheOtherStaysShut() {
        val (first, second) = group(row(5), row(4, vault = "b2"), row(3), open = setOf("a1")).map { it as VaultRow }
        assertEquals(listOf(5L, 3L), first.rows.map { it.job.id })
        assertTrue(first.open && !second.open && second.rows.isEmpty())
    }

    @Test
    fun theTotalCountsWhatIsSavedAndNeverGoesBack() {
        val live = Snapshot(phase = PHASE_DOWNLOAD, overall = 0.5, speed = 5.0 * 1024 * 1024)
        val running = vault(row(2, state = JobState.RUNNING, live = live), row(1))
        assertEquals(0.25, running.fraction, 0.001)
        assertEquals("25% \u00b7 5.0 MB/s", running.figures)
        // A new try starts over, and one that the vault took counts whole, also while it is still listed.
        assertEquals(0.25, vault(row(2, state = JobState.RUNNING, live = Snapshot()), row(1)).fraction, 0.001)
        val sealed = row(2, state = JobState.DONE, saved = 1)
        for (card in listOf(vault(sealed, row(1)), vault(sealed, row(1), saved = setOf(2)), vault(row(1), saved = setOf(2)))) {
            assertEquals("Waiting \u00b7 1 of 2 saved", card.headline)
            assertEquals(0.5, card.fraction, 0.001)
        }
        assertEquals("the last one takes the card with it", emptyList<DownloadItem>(), group(sealed))
        assertEquals("after a restart", 0.4, vault(row(9, state = JobState.PAUSED, progress = 0.4)).fraction, 0.001)
    }

    @Test
    fun whatNeedsTheUserIsOnlyCounted() {
        val card = vault(row(3, state = JobState.FAILED, message = "Title 3 is private"), row(2, state = JobState.DONE, saved = 1, message = "2 couldn't be downloaded"),
            row(1, state = JobState.PAUSED))
        assertEquals("Paused \u00b7 0 of 3 saved", card.headline)
        assertTrue(card.figures.endsWith("2 need attention") && !card.toString().contains("private"))
        assertTrue(card.canResume && !card.canPause && card.clearable)
        val alone = vault(row(3, state = JobState.FAILED))
        assertEquals(listOf("Not finished", "0% \u00b7 1 needs attention"), listOf(alone.headline, alone.figures))
        val cancelled = vault(row(3, state = JobState.CANCELLED))
        assertEquals(listOf("Cancelled", ""), listOf(cancelled.headline, cancelled.figures))
    }
}
