package com.gfgroyal.mediadownloader.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SaveFoldersTest {
    @Test
    fun eachTypeHasItsFolder() {
        for (extension in listOf("mp3", "M4A", "opus", "flac", "wav")) assertEquals(extension, MediaKind.Audio, mediaKindOf(extension))
        for (extension in listOf("mp4", "mkv", "webm", "MOV")) assertEquals(extension, MediaKind.Video, mediaKindOf(extension))
        for (extension in listOf("jpg", "PNG", "webp", "gif")) assertEquals(extension, MediaKind.Image, mediaKindOf(extension))
    }

    @Test
    fun downloadsGoToTheDownloadFolderWithoutAsking() {
        for (sdk in 26..28) assertEquals(SaveRoute.Direct, chooseSaveRoute(sdk, treeGranted = false))
        for (sdk in 29..36) assertEquals(SaveRoute.Downloads, chooseSaveRoute(sdk, treeGranted = false))
        assertEquals("Download/gfgRoyal", saveRoot(SaveRoute.Direct, ""))
        assertEquals("Download/gfgRoyal", saveRoot(SaveRoute.Downloads, "Old folder"))
    }

    @Test
    fun aFolderPickedInSettingsIsUsedWhileItIsGranted() {
        for (sdk in 26..36) assertEquals(SaveRoute.Tree, chooseSaveRoute(sdk, treeGranted = true))
    }

    @Test
    fun placesAreNamedAsPeopleReadThem() {
        assertEquals("Download/gfgRoyal/Audio", savePlace(SaveRoute.Direct, "mp3", "").label)
        assertEquals("gfgRoyal/Video/Road Trip", savePlace(SaveRoute.Tree, "mp4", "Road Trip", treeName = "gfgRoyal").label)
        assertEquals("Media/Image", savePlace(SaveRoute.Tree, "jpg", "", treeName = "Media").label)
        assertEquals("Download/gfgRoyal/Audio/Mix/", savePlace(SaveRoute.Downloads, "opus", "./Mix").relativePath)
        assertEquals(listOf("Video", "A", "B"), savePlace(SaveRoute.Direct, "mkv", "A/B/").segments)
    }

    @Test
    fun aListFolderNameIsMadeSafe() {
        val place = savePlace(SaveRoute.Downloads, "mp4", "Best: of / 2024?")
        assertTrue(place.list.none { ':' in it || '?' in it })
    }

    @Test
    fun aSavedFilesListFolderIsFoundInNewAndOldLabels() {
        assertEquals("Road Trip", listFolderOf("gfgRoyal/Video/Road Trip"))
        assertEquals("", listFolderOf("Download/gfgRoyal/Audio"))
        assertEquals("A/B", listFolderOf("Media/Video/A/B/"))
        assertEquals("Road Trip", listFolderOf("Movies/gfgRoyal/Road Trip/"))
        assertEquals("", listFolderOf("Music/gfgRoyal/"))
    }
}
