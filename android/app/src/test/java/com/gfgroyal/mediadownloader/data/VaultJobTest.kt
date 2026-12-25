package com.gfgroyal.mediadownloader.data

import com.gfgroyal.mediadownloader.core.DownloadOptions
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class VaultJobTest {
    private fun job(vault: String, state: String = JobState.DONE, saved: Int = 1, message: String = "") = Job(
        url = "https://fake.test/v", kind = "video", optionsJson = DownloadOptions(vault = vault, vaultPin = vault).toJson(),
        sourceKind = "video", state = state, saved = saved, message = message,
    )

    @Test
    fun onlyADownloadForAVaultGoesIntoOne() {
        assertTrue(job("a1").intoVault)
        assertFalse(job("").intoVault)
    }

    @Test
    fun aDownloadLeavesTheListOnceAllOfItIsInTheVault() {
        assertTrue(job("a1").sealed)
        assertFalse("kept in the phone's folders", job("").sealed)
        assertFalse("still going", job("a1", JobState.RUNNING).sealed)
        assertFalse("nothing went in", job("a1", saved = 0).sealed)
        assertFalse("something is left to say", job("a1", message = "2 couldn't be downloaded").sealed)
    }
}
