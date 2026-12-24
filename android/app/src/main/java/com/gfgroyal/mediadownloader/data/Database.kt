package com.gfgroyal.mediadownloader.data

import android.content.Context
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
import androidx.room.Update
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
    /** The button the message offers: signin, update_tools, again. */
    val action: String = "",
    @ColumnInfo(name = "skip_ids") val skipIds: String = "",
    val attempts: Int = 0,
    @ColumnInfo(name = "created_at") val createdAt: Long = System.currentTimeMillis(),
    @ColumnInfo(name = "finished_at") val finishedAt: Long = 0,
)

@Dao
interface JobDao {
    @Query("SELECT * FROM jobs ORDER BY id DESC")
    fun all(): Flow<List<Job>>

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
    @Query("SELECT * FROM library ORDER BY id DESC")
    fun all(): Flow<List<LibraryItem>>

    @Insert
    suspend fun insert(item: LibraryItem): Long

    @Query("SELECT * FROM library WHERE uri = :uri LIMIT 1")
    suspend fun byUri(uri: String): LibraryItem?

    @Query("SELECT * FROM library WHERE id = :id")
    suspend fun get(id: Long): LibraryItem?

    /** Every saved file, newest first, for the players' next and previous. */
    @Query("SELECT * FROM library ORDER BY id DESC")
    suspend fun everything(): List<LibraryItem>

    @Query("DELETE FROM library WHERE id = :id")
    suspend fun delete(id: Long)
}

@Database(entities = [Job::class, LibraryItem::class], version = 1)
abstract class AppDatabase : RoomDatabase() {
    abstract fun jobs(): JobDao
    abstract fun library(): LibraryDao

    companion object {
        fun open(context: Context): AppDatabase =
            Room.databaseBuilder(context, AppDatabase::class.java, "gfgmd.db").build()
    }
}
