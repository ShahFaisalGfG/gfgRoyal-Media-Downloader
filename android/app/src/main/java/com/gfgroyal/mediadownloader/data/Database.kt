package com.gfgroyal.mediadownloader.data

import android.content.Context
import androidx.room.AutoMigration
import androidx.room.ColumnInfo
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Index
import androidx.room.Insert
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.Transaction
import androidx.room.Update
import com.gfgroyal.mediadownloader.core.DownloadOptions
import kotlinx.coroutines.flow.Flow

/** The states a download moves through. */
object JobState {
    const val QUEUED = "queued"
    const val RUNNING = "running"
    const val PAUSED = "paused"
    const val DONE = "done"
    const val FAILED = "failed"
    const val CANCELLED = "cancelled"
    val ACTIVE = listOf(QUEUED, RUNNING)
}

/** Where a download came from, when it isn't a link. */
object JobOrigin {
    /** A video found in the Browser: its url is the page's. */
    const val PAGE = "page"
    /** One found there in Incognito, whose row names neither the video nor the page. */
    const val PRIVATE = "private"
}

/**
 * One download in the queue. Its options are stored as the desktop's JSON, so a pause, a restart of the
 * app, or a phone restart resumes it with the same settings; [skipIds] lists the videos of a list that
 * failed for good, which later attempts leave out.
 */
@Entity(tableName = "jobs")
data class Job(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val url: String,
    val title: String = "",
    val thumbnail: String = "",
    val kind: String,
    @ColumnInfo(name = "options_json") val optionsJson: String,
    @ColumnInfo(name = "source_kind") val sourceKind: String,
    val state: String = JobState.QUEUED,
    val stage: String = "Waiting",
    val progress: Double = 0.0,
    @ColumnInfo(name = "item_index") val itemIndex: Int = 0,
    @ColumnInfo(name = "item_count") val itemCount: Int = 0,
    val saved: Int = 0,
    val skipped: Int = 0,
    /** Videos the archive left out because they were downloaded before. */
    val archived: Int = 0,
    /** What went wrong, or what happened ("Already downloaded"), in the user's words. */
    val message: String = "",
    /** The button the message offers: signin, update_tools, again, open_browser. */
    val action: String = "",
    @ColumnInfo(name = "skip_ids") val skipIds: String = "",
    val attempts: Int = 0,
    @ColumnInfo(name = "created_at") val createdAt: Long = System.currentTimeMillis(),
    @ColumnInfo(name = "finished_at") val finishedAt: Long = 0,
    /** Empty for a link, else one of [JobOrigin]. */
    @ColumnInfo(defaultValue = "") val origin: String = "",
    /** Which video of its page this is, for one found in the Browser. */
    @ColumnInfo(name = "source_id", defaultValue = "") val sourceId: String = "",
) {
    /** Found in the Browser: it downloads from what the page's player used, and nothing else. */
    val fromPage: Boolean get() = origin.isNotEmpty()
    val isPrivate: Boolean get() = origin == JobOrigin.PRIVATE

    /** Its files go into a gfgLock vault. */
    val intoVault: Boolean get() = vault.isNotEmpty()

    /** The id of the gfgLock vault its files go into, "" for none. */
    val vault: String get() = DownloadOptions.fromJson(optionsJson).vault

    /**
     * Something of it is kept encrypted beside the database: a page video's details until it is done, and the name of
     * a download for a vault as long as it is listed.
     */
    val keepsDetails: Boolean get() = if (fromPage) state != JobState.DONE && state != JobState.CANCELLED else intoVault

    /** Everything it had is in the vault, so there is nothing left to say about it here. */
    val sealed: Boolean get() = state == JobState.DONE && saved > 0 && message.isEmpty() && intoVault
}

@Dao
interface JobDao {
    @Query("SELECT * FROM jobs ORDER BY id DESC")
    fun all(): Flow<List<Job>>

    @Query("SELECT * FROM jobs")
    suspend fun everything(): List<Job>

    @Query("SELECT * FROM jobs WHERE id = :id")
    suspend fun get(id: Long): Job?

    /** The oldest queued download, which runs next. */
    @Query("SELECT * FROM jobs WHERE state = 'queued' ORDER BY id LIMIT 1")
    suspend fun next(): Job?

    @Query("SELECT COUNT(*) FROM jobs WHERE state IN ('queued', 'running')")
    suspend fun activeCount(): Int

    @Insert
    suspend fun insert(job: Job): Long

    @Update
    suspend fun update(job: Job)

    @Query("UPDATE jobs SET state = :state, stage = :stage WHERE id = :id")
    suspend fun setState(id: Long, state: String, stage: String)

    /** Downloads that were running when the app stopped go back to the queue, to resume. */
    @Query("UPDATE jobs SET state = 'queued', stage = 'Waiting' WHERE state = 'running'")
    suspend fun requeueInterrupted(): Int

    @Query("UPDATE jobs SET state = 'paused', stage = 'Paused' WHERE state = 'queued'")
    suspend fun pauseQueued()

    @Query("UPDATE jobs SET state = 'queued', stage = 'Waiting' WHERE state = 'paused'")
    suspend fun resumePaused()

    /** The unfinished downloads of one video of a page, newest first. */
    @Query("SELECT * FROM jobs WHERE origin = 'page' AND source_id = :sourceId AND state NOT IN ('done', 'cancelled') ORDER BY id DESC")
    suspend fun ofPageVideo(sourceId: String): List<Job>

    /** The private downloads that didn't finish. */
    @Query("SELECT id FROM jobs WHERE origin = 'private' AND state != 'done'")
    suspend fun privateLeft(): List<Long>

    @Query("DELETE FROM jobs WHERE id = :id")
    suspend fun delete(id: Long)

    @Query("DELETE FROM jobs WHERE state IN ('done', 'cancelled')")
    suspend fun clearFinished()
}

/** One saved file: where it is (a MediaStore content:// address) and what it came from. */
@Entity(tableName = "library", indices = [Index("job_id"), Index("media_id")])
data class LibraryItem(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    @ColumnInfo(name = "job_id") val jobId: Long,
    val title: String,
    val uri: String,
    @ColumnInfo(name = "display_name") val displayName: String,
    /** The folder it is in: "gfgRoyal/Video/Road Trip" (older files: "Movies/gfgRoyal/Road Trip/"). */
    val folder: String,
    val mime: String,
    val size: Long,
    @ColumnInfo(name = "duration_ms") val durationMs: Long = 0,
    /** "video", "audio", or "image". */
    val kind: String,
    @ColumnInfo(name = "source_url") val sourceUrl: String = "",
    /** The site's ID for the video, and its extractor, as yt-dlp's archive records them. */
    @ColumnInfo(name = "media_id") val mediaId: String = "",
    val extractor: String = "",
    @ColumnInfo(name = "archive_path") val archivePath: String = "",
    val thumbnail: String = "",
    /** Subtitles, lyrics, or a cover saved beside the file: one per line, its address, a tab, and its name (older entries have no name). */
    val sidecars: String = "",
    @ColumnInfo(name = "created_at") val createdAt: Long = System.currentTimeMillis(),
    /** Where the file was saved, as a path; empty until it is worked out. */
    @ColumnInfo(defaultValue = "") val path: String = "",
    /** The file isn't there any more, so it is in the Library's Trash until it is back. */
    @ColumnInfo(defaultValue = "0") val missing: Boolean = false,
)

/** One file saved beside a library item: its address and its name ("" in entries saved before names were kept). */
data class Sidecar(val uri: String, val name: String) {
    /** The name, or the address's end, lower-cased, for telling subtitles from lyrics. */
    private val look: String get() = name.ifEmpty { android.net.Uri.decode(uri) }.lowercase()
    val isSubtitles: Boolean get() = SUBTITLE_SUFFIXES.any { look.endsWith(it) }
    val isLyrics: Boolean get() = look.endsWith(".lrc")

    companion object {
        private val SUBTITLE_SUFFIXES = listOf(".srt", ".vtt", ".ass", ".ttml")

        /** The [Sidecar.uri]-tab-name line [LibraryItem.sidecars] keeps for each. */
        fun line(uri: String, name: String): String = "$uri\t$name"
    }
}

/** The files saved beside this one, read from [LibraryItem.sidecars]. */
val LibraryItem.sidecarFiles: List<Sidecar>
    get() = sidecars.lines().filter { it.isNotBlank() }.map { Sidecar(it.substringBefore('\t'), it.substringAfter('\t', "")) }

@Dao
interface LibraryDao {
    /** Every file the app saved, those that are missing too. */
    @Query("SELECT * FROM library ORDER BY id DESC")
    fun all(): Flow<List<LibraryItem>>

    @Query("SELECT * FROM library")
    suspend fun known(): List<LibraryItem>

    @Query("UPDATE library SET path = :path, missing = :missing WHERE id = :id")
    suspend fun place(id: Long, path: String, missing: Boolean)

    @Query("UPDATE library SET uri = :uri WHERE id = :id")
    suspend fun readdress(id: Long, uri: String)

    @Insert
    suspend fun insert(item: LibraryItem): Long

    @Query("SELECT * FROM library WHERE uri = :uri LIMIT 1")
    suspend fun byUri(uri: String): LibraryItem?

    @Query("SELECT * FROM library WHERE id = :id")
    suspend fun get(id: Long): LibraryItem?

    /** Every saved file that is there, newest first, for the players' next and previous. */
    @Query("SELECT * FROM library WHERE missing = 0 ORDER BY id DESC")
    suspend fun everything(): List<LibraryItem>

    @Query("DELETE FROM library WHERE id = :id")
    suspend fun delete(id: Long)

    /** The files in a gfgLock vault, which versions up to 1.0.0 listed: they have no address here. */
    @Query("DELETE FROM library WHERE uri = ''")
    suspend fun forgetSealed()
}

/** A page opened in the Browser's Normal mode, for the address bar's suggestions. */
@Entity(tableName = "web_visits")
data class WebVisit(
    @PrimaryKey val address: String,
    val title: String,
    val visits: Int = 1,
    val updated: Long = System.currentTimeMillis(),
)

/** The first [limit] pages whose address or title holds every one of these [words]. */
fun List<WebVisit>.matching(words: String, limit: Int): List<WebVisit> {
    val parts = words.split(Regex("\\s+")).filter { it.isNotEmpty() }
    return filter { page -> parts.all { page.address.contains(it, ignoreCase = true) || page.title.contains(it, ignoreCase = true) } }.take(limit)
}

@Dao
abstract class VisitDao {
    /** Every page remembered, the most visited first. */
    @Query("SELECT * FROM web_visits ORDER BY visits DESC, updated DESC, rowid DESC")
    abstract suspend fun all(): List<WebVisit>

    /** Every page remembered, the last opened first. */
    @Query("SELECT * FROM web_visits ORDER BY updated DESC, rowid DESC")
    abstract fun latest(): Flow<List<WebVisit>>

    @Query("DELETE FROM web_visits WHERE address IN (:addresses)")
    abstract suspend fun forget(addresses: List<String>)

    /** Give a remembered page the title it has now; one that was cleared stays cleared. */
    @Query("UPDATE web_visits SET title = :title WHERE address = :address")
    abstract suspend fun name(address: String, title: String)

    @Query("DELETE FROM web_visits")
    abstract suspend fun clear()

    /** Remember a page, or count another visit to it; only the newest [MAX_VISITS] are kept. */
    @Transaction
    open suspend fun note(address: String, title: String) {
        if (countAgain(address, title, System.currentTimeMillis()) == 0) insert(WebVisit(address, title))
        prune(MAX_VISITS)
    }

    @Query("UPDATE web_visits SET title = :title, visits = visits + 1, updated = :now WHERE address = :address")
    protected abstract suspend fun countAgain(address: String, title: String, now: Long): Int

    @Insert
    protected abstract suspend fun insert(visit: WebVisit)

    @Query("DELETE FROM web_visits WHERE address NOT IN (SELECT address FROM web_visits ORDER BY updated DESC, rowid DESC LIMIT :kept)")
    protected abstract suspend fun prune(kept: Int)

    private companion object {
        const val MAX_VISITS = 2000
    }
}

/** One of Normal's tabs, to open again after a restart. */
@Entity(tableName = "web_tabs")
data class OpenTab(
    @PrimaryKey val position: Int, val address: String, val title: String, val front: Boolean = false,
    /** The group the tab is in (0 for none), with the group's name and color. */
    @ColumnInfo(name = "set_id", defaultValue = "0") val setId: Int = 0,
    @ColumnInfo(name = "set_name", defaultValue = "") val setName: String = "",
    @ColumnInfo(name = "set_color", defaultValue = "0") val setColor: Int = 0,
    /** The tab's group was closed, and is kept to be opened again. */
    @ColumnInfo(defaultValue = "0") val shelved: Boolean = false,
)

@Dao
abstract class TabDao {
    @Query("SELECT * FROM web_tabs ORDER BY position")
    abstract suspend fun all(): List<OpenTab>

    @Transaction
    open suspend fun replace(tabs: List<OpenTab>) {
        clear()
        insert(tabs)
    }

    @Query("DELETE FROM web_tabs")
    protected abstract suspend fun clear()

    @Insert
    protected abstract suspend fun insert(tabs: List<OpenTab>)
}

/** A tile of the speed dial. */
@Entity(tableName = "speed_dial")
data class SpeedDial(@PrimaryKey(autoGenerate = true) val id: Long = 0, val address: String, val title: String, val position: Int)

@Dao
interface DialDao {
    @Query("SELECT * FROM speed_dial ORDER BY position, id")
    fun all(): Flow<List<SpeedDial>>

    @Query("SELECT * FROM speed_dial ORDER BY position, id")
    suspend fun everything(): List<SpeedDial>

    @Insert
    suspend fun insert(dials: List<SpeedDial>)

    @Update
    suspend fun update(dials: List<SpeedDial>)

    @Query("DELETE FROM speed_dial WHERE id = :id")
    suspend fun delete(id: Long)
}

@Database(entities = [Job::class, LibraryItem::class, WebVisit::class, OpenTab::class, SpeedDial::class], version = 5,
    autoMigrations = [AutoMigration(from = 1, to = 2), AutoMigration(from = 2, to = 3), AutoMigration(from = 3, to = 4),
        AutoMigration(from = 4, to = 5)])
abstract class AppDatabase : RoomDatabase() {
    abstract fun jobs(): JobDao
    abstract fun library(): LibraryDao
    abstract fun visits(): VisitDao
    abstract fun openTabs(): TabDao
    abstract fun dials(): DialDao

    companion object {
        fun open(context: Context): AppDatabase =
            Room.databaseBuilder(context, AppDatabase::class.java, "gfgmd.db").build()
    }
}
