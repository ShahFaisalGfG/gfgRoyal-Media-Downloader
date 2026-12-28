package com.gfgroyal.mediadownloader.download

import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.Snapshot
import com.gfgroyal.mediadownloader.data.Job
import com.gfgroyal.mediadownloader.data.JobOrigin
import com.gfgroyal.mediadownloader.data.JobState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class JobNameTest {
    @Test
    fun theSiteNamesADownloadAndAListKeepsItsOwnName() {
        val asked = JobName("Asked", "asked.jpg")
        assertEquals(JobName("Site", "site.jpg"), asked.with(Snapshot(title = "Site", thumbnail = "site.jpg")))
        assertEquals(asked, asked.with(Snapshot()))
        assertEquals(JobName("List", "asked.jpg"), asked.with(Snapshot(title = "Third", thumbnail = "third.jpg", playlistTitle = "List", itemCount = 4)))
        assertEquals(asked, JobName.of(asked.toDetails()))
    }

    @Test
    fun aVaultDownloadsNameIsKeptAsLongAsItIsListedAndAPageVideosDetailsUntilItIsDone() {
        fun job(state: String, vault: String = "", origin: String = "") = Job(url = "https://fake.test/v", kind = "video",
            optionsJson = DownloadOptions(vault = vault, vaultPin = vault).toJson(), sourceKind = "video", state = state, origin = origin)
        assertTrue(job(JobState.CANCELLED, "a1").keepsDetails && job(JobState.DONE, "a1").keepsDetails && job(JobState.FAILED, "", JobOrigin.PAGE).keepsDetails)
        assertFalse(job(JobState.QUEUED).keepsDetails)
        assertFalse("nothing of Incognito stays", job(JobState.CANCELLED, "a1", JobOrigin.PRIVATE).keepsDetails || job(JobState.DONE, "a1", JobOrigin.PRIVATE).keepsDetails)
    }
}
