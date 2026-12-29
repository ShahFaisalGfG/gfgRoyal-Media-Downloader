package com.gfgroyal.mediadownloader.ui

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import com.gfgroyal.kit.DOT
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.ThumbnailShape
import com.gfgroyal.kit.VinylCover
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.FormatDefaults
import com.gfgroyal.mediadownloader.core.qualityIn
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.sidecarFiles
import com.gfgroyal.mediadownloader.player.PhotoViewerActivity
import com.gfgroyal.mediadownloader.player.VideoPlayerActivity
import kotlinx.coroutines.launch

/*
 * What Downloads and the Library share about a saved file: its picture, its line of facts, its Details,
 * the Delete question, its menu, and how it opens. Both screens act the same.
 */

/** A small icon in a card's line, as [label] to a screen reader. */
@Composable
private fun Mark(icon: ImageVector, label: String) =
    Icon(icon, contentDescription = label, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(16.dp))

/** The icon of a file's type. */
@Composable
fun KindMark(kind: String) = when (kind) {
    "audio" -> Mark(GfgIcons.Music, "Song")
    "image" -> Mark(GfgIcons.Image, "Picture")
    else -> Mark(GfgIcons.Video, "Video")
}

/** A finished file's line: its type's icon, length, and size, then icons for saved subtitles and lyrics. */
@Composable
fun MetaLine(kind: String, files: List<LibraryItem>) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        KindMark(kind)
        val single = files.singleOrNull()
        val facts = if (single != null) {
            listOfNotNull(single.durationMs.takeIf { it > 0 }?.let { formatDuration(it / 1000.0) }, formatBytes(single.size))
        } else {
            listOf("${files.size} files", formatBytes(files.sumOf { it.size }))
        }
        Text(facts.joinToString(DOT), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
        val extras = files.flatMap { it.sidecarFiles }
        if (extras.any { it.isSubtitles }) Mark(CaptionsIcon, "Subtitles")
        if (extras.any { it.isLyrics }) Mark(LyricsIcon, "Lyrics")
    }
}

/** A card's picture: a song's cover on a record, a picture as a square photo ([squarePhoto]; a grid keeps 16:9), a video's thumbnail. */
@Composable
fun CardThumbnail(kind: String, thumbnail: Any?, artwork: ImageBitmap?, file: LibraryItem?, spinning: Boolean = false, squarePhoto: Boolean = true) {
    when (kind) {
        "audio" -> VinylCover(artwork, Modifier.fillMaxWidth(), spinning = spinning) { inner ->
            if (thumbnail != null && thumbnail != "") AsyncImage(model = thumbnail, contentDescription = null, contentScale = ContentScale.Crop, modifier = inner)
        }
        "image" -> Thumbnail(file?.uri?.ifEmpty { null } ?: thumbnail, "", Modifier.fillMaxWidth(), square = squarePhoto)
        else -> Thumbnail(thumbnail, "", Modifier.fillMaxWidth())
    }
}

/** A button on a card's picture, over a light shade; white on black whatever the theme. */
@Composable
fun PictureAction(icon: ImageVector, label: String, modifier: Modifier, onClick: () -> Unit) {
    Box(modifier.clip(ThumbnailShape).background(Color.Black.copy(alpha = 0.3f)), contentAlignment = Alignment.Center) {
        IconButton(onClick, Modifier.size(48.dp).background(Color.Black.copy(alpha = 0.55f), CircleShape)) {
            Icon(icon, contentDescription = label, tint = Color.White)
        }
    }
}

/** A saved file's particulars: what the card no longer prints. */
@Composable
fun DetailsDialog(item: LibraryItem, options: DownloadOptions?, onClose: () -> Unit) {
    val extension = item.displayName.substringAfterLast('.', "").uppercase()
    val quality = when (item.kind) {
        "video" -> qualityIn(item.displayName).takeIf { it > 0 }?.let { "${it}p" }
            ?: options?.maxHeight?.let { if (it == 0) "Best available" else "Up to ${it}p" }
        "audio" -> options?.let { if (it.audioFormat in FormatDefaults.LOSSLESS_AUDIO) "Full quality" else "${it.audioQuality} kbps" }
        else -> null
    }
    val rows = listOfNotNull(
        "File name" to item.displayName,
        "Folder" to item.folder.trimEnd('/'),
        "Format" to "$extension (${item.mime})",
        quality?.let { "Quality" to it },
        "Size" to formatBytes(item.size),
        item.durationMs.takeIf { it > 0 }?.let { "Length" to formatDuration(it / 1000.0) },
    )
    GlassDialog(onDismiss = onClose, title = "Details", text = {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            rows.forEach { (label, value) ->
                Column {
                    Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(value, style = MaterialTheme.typography.bodyMedium)
                }
            }
        }
    }) {
        PillButton("Close", onClose, kind = PillKind.Tonal)
    }
}

/** A 16:9 picture (square for a photo) with an optional mark on its corner ("LIVE"). */
@Composable
fun Thumbnail(picture: Any?, label: String, modifier: Modifier = Modifier, square: Boolean = false) {
    Box(modifier.aspectRatio(if (square) 1f else 16f / 9f).clip(ThumbnailShape).background(MaterialTheme.colorScheme.surfaceVariant)) {
        if (picture != null && picture != "") {
            AsyncImage(model = picture, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
        }
        if (label.isNotEmpty()) {
            Text(
                label,
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onPrimary,
                modifier = Modifier.align(Alignment.BottomEnd).padding(6.dp)
                    .background(MaterialTheme.colorScheme.primary, GfgShapes.chip)
                    .padding(horizontal = 6.dp, vertical = 2.dp),
            )
        }
    }
}

/** Open a saved file in the app's own player or viewer (songs play in the background). */
fun openSaved(context: Context, item: LibraryItem) {
    when (item.kind) {
        "audio" -> context.app.audioPlayer.playFromLibrary(item)
        "video" -> context.startActivity(VideoPlayerActivity.intent(context, item.id))
        "image" -> context.startActivity(PhotoViewerActivity.intent(context, item.id))
        else -> viewWith(context, Uri.parse(item.uri), item.mime)
    }
}

private fun viewWith(context: Context, uri: Uri, mime: String?, choose: Boolean = false) {
    val view = Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    try {
        context.startActivity(if (choose) Intent.createChooser(view, null) else view)
    } catch (error: ActivityNotFoundException) {
        context.app.say("No app can open this file")
    }
}

/** Open a saved file in another app the owner picks. */
fun openWith(context: Context, item: LibraryItem) = viewWith(context, Uri.parse(item.uri), item.mime, choose = true)

/** Share saved files with another app. */
fun shareSaved(context: Context, items: List<LibraryItem>) {
    val single = items.singleOrNull()
    val send = if (single != null) {
        Intent(Intent.ACTION_SEND).setType(single.mime).putExtra(Intent.EXTRA_STREAM, Uri.parse(single.uri))
    } else {
        // Files of one kind are offered to the apps for that kind; mixed ones to those that take anything.
        val kind = items.map { it.mime.substringBefore('/') }.distinct().singleOrNull() ?: "*"
        Intent(Intent.ACTION_SEND_MULTIPLE).setType("$kind/*").putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(items.map { Uri.parse(it.uri) }))
    }
    try {
        context.startActivity(Intent.createChooser(send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), single?.title))
    } catch (error: SecurityException) { // another app put one of them back since it was looked at
        context.app.say("Android didn't allow sharing ${if (single != null) "this file" else "these files"}")
    }
}

/** Hands saved files over once they can be read, and to the vault once there is one. */
class Reach(private val read: (List<LibraryItem>, (List<LibraryItem>) -> Unit) -> Unit, val toVault: (List<LibraryItem>) -> Unit) {
    operator fun invoke(files: List<LibraryItem>, open: (List<LibraryItem>) -> Unit) = read(files, open)
    operator fun invoke(item: LibraryItem, open: (LibraryItem) -> Unit) = read(listOf(item)) { open(it.single()) }
}

/**
 * A [Reach] that asks for Android's permission when a file needs it (one that another app put back is that app's to
 * Android), and for a vault, in gfgLock's pairing screen, when none is paired yet.
 */
@Composable
fun rememberReach(model: MainViewModel): Reach {
    val scope = rememberCoroutineScope()
    var waiting by remember { mutableStateOf<Pair<List<LibraryItem>, (List<LibraryItem>) -> Unit>?>(null) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        val (files, open) = waiting ?: return@rememberLauncherForActivityResult
        waiting = null
        scope.launch {
            val readable = model.reach(files)
            if (readable.isNotEmpty()) open(readable)
            val left = files.size - readable.size
            if (left > 0) model.say("Android didn't allow opening ${if (files.size == 1) "this file" else "$left of ${files.size} files"}")
        }
    }
    val read = { files: List<LibraryItem>, open: (List<LibraryItem>) -> Unit ->
        scope.launch {
            val readable = model.reach(files)
            if (readable.size == files.size) return@launch open(readable)
            val within = readable.map { it.id }.toSet()
            waiting = files to open
            permission.launch(files.filter { it.id !in within }.map { permissionFor(it.kind) }.distinct().toTypedArray())
        }
        Unit
    }
    // The move tells of each file that stayed, so it gets them all.
    val move = { files: List<LibraryItem> -> read(files) { model.moveToVault(files) } }
    // By number, so that a move goes on when Android ended the app behind gfgLock's screen.
    var moving by rememberSaveable { mutableStateOf(longArrayOf()) }
    val pair = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val ids = moving
        moving = longArrayOf()
        if (result.resultCode == Activity.RESULT_OK) {
            model.paired(result.data, save = false)
            scope.launch { move(model.files(ids)) }
        }
    }
    return remember(model) {
        Reach(read, toVault = { files ->
            when {
                model.prefs.value.vaultId.isNotEmpty() -> move(files)
                model.gfgLockInstalled -> {
                    moving = files.map { it.id }.toLongArray()
                    pair.launch(model.pairIntent())
                }
                else -> model.say("Requires gfgLock")
            }
        })
    }
}

private fun permissionFor(kind: String): String = when {
    Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU -> Manifest.permission.READ_EXTERNAL_STORAGE
    kind == "audio" -> Manifest.permission.READ_MEDIA_AUDIO
    kind == "image" -> Manifest.permission.READ_MEDIA_IMAGES
    else -> Manifest.permission.READ_MEDIA_VIDEO
}

/**
 * A saved file's menu, the same in Downloads and the Library: Open, Open with, Share, Download again (from [link]),
 * Save the audio (videos), Move to vault, Details, Select, [removeLabel] (the file stays), and Delete file last, in the error colour.
 */
@Composable
fun FileMenu(
    expanded: Boolean,
    onClose: () -> Unit,
    item: LibraryItem,
    link: String,
    model: MainViewModel,
    reach: Reach,
    removeLabel: String,
    onRemove: () -> Unit,
    onDetails: () -> Unit,
    onSelect: () -> Unit,
    onDelete: () -> Unit,
) {
    val context = LocalContext.current
    DropdownMenu(expanded = expanded, onDismissRequest = onClose) {
        MenuItem("Open", onClose) { reach(item) { openSaved(context, it) } }
        MenuItem("Open with\u2026", onClose) { reach(item) { openWith(context, it) } }
        MenuItem("Share", onClose) { reach(item) { shareSaved(context, listOf(it)) } }
        if (link.isNotEmpty()) MenuItem("Download again", onClose) { model.downloadAgain(link, item.kind) }
        if (item.kind == "video") MenuItem("Save the audio", onClose) { reach(listOf(item)) { model.extractAudio(it) } }
        MenuItem("Move to vault", onClose) { reach.toVault(listOf(item)) }
        MenuItem("Details", onClose, onClick = onDetails)
        MenuItem("Select", onClose, onClick = onSelect)
        MenuItem(removeLabel, onClose, onClick = onRemove)
        MenuItem("Delete file", onClose, danger = true, onClick = onDelete)
    }
}

/** What can be done with several saved files at once. */
@Composable
fun FilesMenuItems(files: List<LibraryItem>, model: MainViewModel, reach: Reach, onClose: () -> Unit) {
    val context = LocalContext.current
    val videos = files.filter { it.kind == "video" }
    if (files.isNotEmpty()) MenuItem("Share", onClose) { reach(files) { shareSaved(context, it) } }
    if (videos.isNotEmpty()) MenuItem("Save the audio", onClose) { reach(videos) { model.extractAudio(it) } }
    if (files.isNotEmpty()) MenuItem("Move to vault", onClose) { reach.toVault(files) }
}

/** A row of Downloads or the Library: a picture, the title with its menu or, while rows are picked, its mark, and what is known about it. */
@Composable
fun MediaRow(title: String, titleColor: Color, chosen: Boolean?, onMenu: () -> Unit, menu: @Composable () -> Unit, picture: @Composable BoxScope.() -> Unit,
             modifier: Modifier = Modifier, facts: @Composable ColumnScope.() -> Unit) {
    Row(modifier.padding(start = 10.dp, top = 10.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.width(116.dp), content = picture)
        Column(Modifier.weight(1f)) {
            Row {
                Text(title, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis, color = titleColor,
                    modifier = Modifier.weight(1f).padding(top = 2.dp))
                Box {
                    if (chosen != null) PickMark(chosen) else IconButton(onClick = onMenu, modifier = Modifier.size(40.dp)) {
                        Icon(Icons.Rounded.MoreVert, contentDescription = "More options for $title")
                    }
                    menu()
                }
            }
            facts()
        }
    }
}

/** How a card shows that it is picked: a ring in the accent. */
@Composable
fun Modifier.pickRing(chosen: Boolean?): Modifier =
    if (chosen == true) border(2.dp, MaterialTheme.colorScheme.primary, GfgShapes.card) else this

/** One menu line; [danger] draws it in the error colour. */
@Composable
fun MenuItem(label: String, onClose: () -> Unit, danger: Boolean = false, icon: ImageVector? = null, onClick: () -> Unit) = DropdownMenuItem(
    text = { Text(label, color = if (danger) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface) },
    leadingIcon = icon?.let { { Icon(it, contentDescription = null) } },
    onClick = { onClose(); onClick() },
)

/** Delete always asks first, naming the file (or how many) and its folder, and saying it can't be undone. */
@Composable
fun DeleteFilesDialog(files: List<LibraryItem>, onDismiss: () -> Unit, onDelete: (List<LibraryItem>) -> Unit) {
    val single = files.singleOrNull()
    val what = single?.displayName ?: "${files.size} files"
    GlassDialog(
        onDismiss = onDismiss,
        title = if (single != null) "Delete this file?" else "Delete these files?",
        text = {
            Text("$what will be deleted from ${files.firstOrNull()?.folder.orEmpty().trimEnd('/')}. This can't be undone.",
                style = MaterialTheme.typography.bodyMedium)
        },
    ) {
        PillButton("Keep", onDismiss, kind = PillKind.Ghost)
        PillButton("Delete", { onDismiss(); onDelete(files) }, kind = PillKind.Danger)
    }
}
