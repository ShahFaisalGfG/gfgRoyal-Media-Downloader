package com.gfgroyal.mediadownloader.ui

import com.gfgroyal.mediadownloader.core.PHASE_DOWNLOAD
import com.gfgroyal.mediadownloader.data.JobState

/** What the Downloads tab lists: a download ([JobRow]), or a vault's downloads together ([VaultRow]). */
sealed interface DownloadItem

/**
 * The downloads on their way into a gfgLock vault, as one card: how far they are together, and what they are only
 * once it is [open]; until then [rows] is empty. [troubled] of them need the user.
 */
data class VaultRow(
    val id: String,
    val name: String,
    val open: Boolean,
    val status: String,
    val saved: Int,
    val total: Int,
    val fraction: Double,
    val speed: Double,
    val troubled: Int,
    val canPause: Boolean,
    val canResume: Boolean,
    /** Some of them are over, for Clear finished. */
    val clearable: Boolean,
    val rows: List<JobRow>,
) : DownloadItem {
    /** "Downloading \u00b7 1 of 4 saved". */
    val headline: String get() = listOfNotNull(status, if (total > 1) "$saved of $total saved" else null).joinToString(DOT)

    /** "42% \u00b7 5.1 MB/s \u00b7 1 needs attention". */
    val figures: String get() = listOfNotNull(
        if (total > saved) "${(fraction * 100).toInt()}%" else null,
        if (speed > 0) "${formatBytes(speed.toLong())}/s" else null,
        if (troubled > 0) "$troubled ${if (troubled == 1) "needs" else "need"} attention" else null,
    ).joinToString(DOT)
}

private const val DOT = " \u00b7 "

/** Puts the downloads for a vault together, in the place of the newest of them. The total never goes back. */
class VaultTotals {
    private val furthest = mutableMapOf<Long, Double>()

    /** [names] of the vaults by id, the downloads they have taken already ([saved]), and those that are [open]. */
    @Synchronized
    fun group(rows: List<JobRow>, names: Map<String, String>, saved: Map<String, Set<Long>>, open: Set<String>): List<DownloadItem> {
        furthest.keys.retainAll(rows.map { it.job.id }.toSet())
        val byVault = rows.filter { it.vault.isNotEmpty() }.groupBy { it.vault }
        val shown = mutableSetOf<String>()
        return rows.mapNotNull { row ->
            when {
                row.vault.isEmpty() -> row
                !shown.add(row.vault) -> null
                else -> vaultRow(row.vault, names[row.vault].orEmpty().ifEmpty { "Vault" }, byVault.getValue(row.vault), saved[row.vault].orEmpty(), row.vault in open)
            }
        }
    }

    private fun vaultRow(id: String, name: String, all: List<JobRow>, taken: Set<Long>, open: Boolean): VaultRow? {
        // One the vault just took is still listed for a moment.
        val (there, rows) = all.partition { it.job.sealed || it.job.id in taken }
        if (rows.isEmpty()) return null
        val saved = (taken + there.map { it.job.id }).size
        val counted = rows.filter { it.job.state != JobState.CANCELLED }
        val total = saved + counted.size
        fun any(vararg states: String) = rows.any { it.job.state in states }
        val troubled = rows.count { it.job.state == JobState.FAILED || it.job.state == JobState.DONE }
        return VaultRow(
            id = id, name = name, open = open, saved = saved, total = total, troubled = troubled,
            status = when {
                any(JobState.RUNNING) -> "Downloading"
                any(JobState.QUEUED) -> "Waiting"
                any(JobState.PAUSED) -> "Paused"
                troubled > 0 -> "Not finished"
                else -> "Cancelled"
            },
            fraction = if (total == 0) 0.0 else (saved + counted.sumOf(::fractionOf)) / total,
            speed = rows.sumOf { row -> row.live?.takeIf { row.job.state == JobState.RUNNING && it.phase == PHASE_DOWNLOAD }?.speed ?: 0.0 },
            canPause = any(JobState.RUNNING, JobState.QUEUED),
            canResume = any(JobState.PAUSED, JobState.FAILED),
            clearable = any(JobState.DONE, JobState.CANCELLED),
            rows = if (open) rows else emptyList(),
        )
    }

    /** How far a download got: a new try starts over, and the total waits for it. */
    private fun fractionOf(row: JobRow): Double {
        val now = if (row.job.state == JobState.DONE) 1.0 else (row.live?.overall ?: row.job.progress).coerceIn(0.0, 1.0)
        return maxOf(now, furthest[row.job.id] ?: 0.0).also { furthest[row.job.id] = it }
    }
}
