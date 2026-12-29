package com.gfgroyal.mediadownloader.download

import org.junit.Assert.assertEquals
import org.junit.Test

class VaultFolderTest {
    @Test
    fun `a moved file keeps its folders below the save folder`() {
        assertEquals("Video", vaultFolder("Download/gfgRoyal/Video", "Clip.mp4"))
        assertEquals("Audio/Road Trip", vaultFolder("Download/gfgRoyal/Audio/Road Trip/", "Song.m4a"))
        assertEquals("Video/Talks", vaultFolder("My folder/Video/Talks", "Talk.mp4"))
    }

    @Test
    fun `a file saved elsewhere goes into its type's folder`() {
        assertEquals("Image", vaultFolder("Movies", "Photo.jpg"))
        assertEquals("Video", vaultFolder("", "Clip.mkv"))
    }
}
