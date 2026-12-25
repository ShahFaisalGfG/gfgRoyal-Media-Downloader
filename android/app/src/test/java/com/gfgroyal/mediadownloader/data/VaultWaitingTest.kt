package com.gfgroyal.mediadownloader.data

import com.gfgroyal.mediadownloader.download.VaultFile
import com.gfgroyal.mediadownloader.download.VaultWaiting
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.io.IOException

class VaultWaitingTest {
    @get:Rule val folder = TemporaryFolder()

    private fun file(name: String) = File(folder.root, name).apply { writeText(name) }
    private fun listed(file: File, counts: Boolean = true) = VaultFile(file.path, file.name, "Video", counts)

    @Test
    fun aRefusedFileStaysForTheNextTry() = runBlocking {
        val work = File(folder.root, "work")
        val (video, captions) = file("clip.mp4") to file("clip.en.srt")
        VaultWaiting(work).add(listOf(listed(video), listed(captions, counts = false)), more = false)
        val taken = mutableListOf<String>()
        val refused = runCatching {
            VaultWaiting(work).handOver { if (it.name.endsWith(".srt")) throw IOException("asleep") else taken += it.name }
        }
        assertTrue(refused.exceptionOrNull() is IOException)
        assertFalse("the vault has it", video.exists())
        assertTrue(captions.exists())

        val again = VaultWaiting(work)
        assertFalse(again.isEmpty)
        assertFalse(again.more)
        again.handOver { taken += it.name }
        assertEquals(listOf("clip.mp4", "clip.en.srt"), taken)
        assertTrue(VaultWaiting(work).isEmpty)
        assertTrue(VaultWaiting(work).handed(video.path))
        assertFalse(captions.exists())
    }

    @Test
    fun aFileThatIsGoneIsPassedOver() = runBlocking {
        val waiting = VaultWaiting(folder.root)
        waiting.add(listOf(VaultFile(File(folder.root, "gone.mp4").path, "gone.mp4", "")), more = true)
        waiting.handOver { throw AssertionError("nothing to hand over") }
        assertTrue(waiting.isEmpty)
        assertTrue(waiting.more)
    }

    @Test
    fun aDamagedListIsAnEmptyOne() {
        File(folder.root, "vault-waiting.json").writeText("{\"files\":")
        assertTrue(VaultWaiting(folder.root).isEmpty)
    }
}
