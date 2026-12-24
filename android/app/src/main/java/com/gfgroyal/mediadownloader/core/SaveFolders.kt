package com.gfgroyal.mediadownloader.core

/**
 * Where saved files go: Download/gfgRoyal with Audio, Video, and Image inside, or the folder picked in
 * Settings, and a list's files in a folder named after it. How a file gets there depends on the Android
 * version, so the choice is kept here, free of Android code, where tests cover every case.
 */
const val APP_FOLDER = "gfgRoyal"

/** The phone's own folder for downloads, as its path and every file manager name it. */
const val DOWNLOAD_FOLDER = "Download"

/** The three folders inside gfgRoyal. */
enum class MediaKind(val folder: String) { Audio("Audio"), Video("Video"), Image("Image") }

/** The folder a file of [extension] belongs in: songs in Audio, pictures in Image, everything else in Video. */
fun mediaKindOf(extension: String): MediaKind = when (extension.lowercase()) {
    in AUDIO_EXTENSIONS -> MediaKind.Audio
    in IMAGE_EXTENSIONS -> MediaKind.Image
    else -> MediaKind.Video
}

/** How files reach their folder. */
enum class SaveRoute {
    /** Android 8 and 9: written straight to Download/gfgRoyal with the storage permission. */
    Direct,

    /** Through the folder picked in Settings (a persisted document-tree grant). */
    Tree,

    /** Android 10 and later: Download/gfgRoyal, which needs no permission. */
    Downloads,
}

/** Android 9's API level, the last one where Download needs the storage permission. */
const val LEGACY_STORAGE_MAX_SDK = 28

/** The route for a phone at API level [sdk]: the folder picked in Settings while it is granted, else Download. */
fun chooseSaveRoute(sdk: Int, treeGranted: Boolean): SaveRoute = when {
    treeGranted -> SaveRoute.Tree
    sdk <= LEGACY_STORAGE_MAX_SDK -> SaveRoute.Direct
    else -> SaveRoute.Downloads
}

/**
 * Where one file goes: its [route], its [kind], and the folders below the kind's ([list], from a playlist
 * or channel). [label] is the folder as people read it, "gfgRoyal/Audio/Road Trip".
 */
data class SavePlace(val route: SaveRoute, val kind: MediaKind, val list: List<String>, val root: String) {
    /** The folders below the route's starting point: ["Audio", "Road Trip"]. */
    val segments: List<String> get() = listOf(kind.folder) + list

    val label: String get() = (listOf(root) + segments).joinToString("/")

    /** MediaStore's RELATIVE_PATH for the Downloads route: "Download/gfgRoyal/Audio/Road Trip/". */
    val relativePath: String get() = label + "/"
}

/** The folder a route starts from, as people read it: the picked folder's name for [SaveRoute.Tree]. */
fun saveRoot(route: SaveRoute, treeName: String): String =
    if (route == SaveRoute.Tree) treeName.ifEmpty { APP_FOLDER } else "$DOWNLOAD_FOLDER/$APP_FOLDER"

/** The place for a file of [extension] from a download whose own folder is [subfolder] ("" or "Road Trip"). */
fun savePlace(route: SaveRoute, extension: String, subfolder: String, treeName: String = ""): SavePlace {
    val list = subfolder.split('/').filter { it.isNotBlank() && it != "." }.map(::folderName)
    return SavePlace(route, mediaKindOf(extension), list, saveRoot(route, treeName))
}

/**
 * The list folder inside a saved file's folder label, so a file made from it (a video's audio) lands in
 * the same list: "Road Trip" from "gfgRoyal/Video/Road Trip" and from the older "Movies/gfgRoyal/Road Trip/".
 */
fun listFolderOf(label: String): String {
    val parts = label.trim('/').split('/').filter { it.isNotEmpty() }
    val kind = parts.indexOfFirst { part -> MediaKind.entries.any { it.folder == part } }
    if (kind >= 0) return parts.drop(kind + 1).joinToString("/")
    val app = parts.indexOf(APP_FOLDER)
    return if (app >= 0) parts.drop(app + 1).joinToString("/") else ""
}
