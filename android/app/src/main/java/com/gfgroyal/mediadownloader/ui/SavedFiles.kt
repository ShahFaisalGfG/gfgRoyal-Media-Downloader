package com.gfgroyal.mediadownloader.ui

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ClosedCaption
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Lyrics
import androidx.compose.material.icons.outlined.Movie
import androidx.compose.material.icons.outlined.MusicNote
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.ThumbnailShape
import com.gfgroyal.kit.VinylCover
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.FormatDefaults
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.player.PhotoViewerActivity
import com.gfgroyal.mediadownloader.player.VideoPlayerActivity
import com.gfgroyal.mediadownloader.data.sidecarFiles

/*
 * What Downloads and the Library share about a saved file: its picture, its line of facts, its Details,
 * the Delete question, its menu, and how it opens. Both screens act the same.
 */

/** A finished file's line: its type's icon, length, and size, then icons for saved subtitles and lyrics. */
@Composable
fun MetaLine(kind: String, files: List<LibraryItem>) {
    val tint = MaterialTheme.colorScheme.onSurfaceVariant
    @Composable
    fun Mark(icon: ImageVector, label: String) = Icon(icon, contentDescription = label, tint = tint, modifier = Modifier.size(16.dp))
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        when (kind) {
            "audio" -> Mark(Icons.Outlined.MusicNote, "Song")
            "image" -> Mark(Icons.Outlined.Image, "Picture")
            else -> Mark(Icons.Outlined.Movie, "Video")
        }
        val single = files.singleOrNull()
        val facts = if (single != null) {
            listOfNotNull(single.durationMs.takeIf { it > 0 }?.let { formatDuration(it / 1000.0) }, formatBytes(single.size))
        } else {
            listOf("${files.size} files", formatBytes(files.sumOf { it.size }))
        }
        Text(facts.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = tint, maxLines = 1)
        val extras = files.flatMap { it.sidecarFiles }
        if (extras.any { it.isSubtitles }) Mark(Icons.Outlined.ClosedCaption, "Subtitles")
        if (extras.any { it.isLyrics }) Mark(Icons.Outlined.Lyrics, "Lyrics")
    }
}

/** A card's picture: a song's cover on a record, a picture as a square photo ([squarePhoto]; a grid keeps 16:9), a video's thumbnail. */
@Composable
fun CardThumbnail(kind: String, thumbnail: String, artwork: ImageBitmap?, file: LibraryItem?, spinning: Boolean = false, squarePhoto: Boolean = true) {
    when (kind) {
        "audio" -> VinylCover(artwork, Modifier.fillMaxWidth(), spinning = spinning) { inner ->
            if (thumbnail.isNotEmpty()) AsyncImage(model = thumbnail, contentDescription = null, contentScale = ContentScale.Crop, modifier = inner)
        }
        "image" -> Thumbnail(file?.uri?.ifEmpty { null } ?: thumbnail, "", Modifier.fillMaxWidth(), square = squarePhoto)
        else -> Thumbnail(thumbnail, "", Modifier.fillMaxWidth())
    }
}

/** A saved file's particulars: what the card no longer prints. */
@Composable
fun DetailsDialog(item: LibraryItem, options: DownloadOptions?, onClose: () -> Unit) {
    val extension = item.displayName.substringAfterLast('.', "").uppercase()
    val quality = when (item.kind) {
        "video" -> QUALITY_IN_NAME.find(item.displayName)?.groupValues?.get(1)?.let { "${it}p" }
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

private val QUALITY_IN_NAME = Regex("""\((\d{3,4})p\)""")

/** A 16:9 picture (square for a photo) with an optional mark on its corner ("LIVE"). */
@Composable
fun Thumbnail(url: String, label: String, modifier: Modifier = Modifier, square: Boolean = false) {
    Box(modifier.aspectRatio(if (square) 1f else 16f / 9f).clip(ThumbnailShape).background(MaterialTheme.colorScheme.surfaceVariant)) {
        if (url.isNotEmpty()) {
            AsyncImage(model = url, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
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

/**
 * What a download saved and where, in one line: "3:34 · 8.3 MB · gfgRoyal/Audio" for one file,
 * "12 files · 340 MB · gfgRoyal/Video/Road Trip" for a list, "In gfgLock: Photos" for a vault.
 */
fun savedFacts(items: List<LibraryItem>): String {
    val first = items.firstOrNull() ?: return ""
    val place = if (first.uri.isEmpty()) "In ${first.folder.substringBefore('/')}" else first.folder.trimEnd('/')
    val facts = if (items.size == 1) {
        listOfNotNull(first.durationMs.takeIf { it > 0 }?.let { formatDuration(it / 1000.0) }, formatBytes(first.size), place)
    } else {
        listOf("${items.size} files", formatBytes(items.sumOf { it.size }), place)
    }
    return facts.joinToString(" · ")
}

/** Open a saved file in the app's own player or viewer (songs play in the background), or a vault item in gfgLock. */
fun openSaved(context: Context, item: LibraryItem) {
    if (item.uri.isEmpty()) {
        // In a gfgLock vault: gfgLock opens it once the vault is unlocked.
        context.packageManager.getLaunchIntentForPackage("io.github.shahfaisalgfg.gfglock")?.let(context::startActivity)
            ?: context.app.say("Install gfgLock to open it")
        return
    }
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

/** Share a saved file with another app. */
fun shareSaved(context: Context, item: LibraryItem) {
    val send = Intent(Intent.ACTION_SEND).setType(item.mime).putExtra(Intent.EXTRA_STREAM, Uri.parse(item.uri))
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    context.startActivity(Intent.createChooser(send, item.title))
}

/**
 * A saved file's menu, the same in Downloads and the Library: Open, Open with, Share, Save the audio
 * (videos), Details, [removeLabel] (the file stays), and Delete file last, in the error colour.
 */
@Composable
fun FileMenu(
    expanded: Boolean,
    onClose: () -> Unit,
    item: LibraryItem,
    removeLabel: String,
    onRemove: () -> Unit,
    onExtract: () -> Unit,
    onDetails: () -> Unit,
    onDelete: () -> Unit,
) {
    val context = LocalContext.current
    val onPhone = item.uri.isNotEmpty()
    DropdownMenu(expanded = expanded, onDismissRequest = onClose) {
        MenuItem("Open", onClose) { openSaved(context, item) }
        if (onPhone) MenuItem("Open with\u2026", onClose) { openWith(context, item) }
        if (onPhone) MenuItem("Share", onClose) { shareSaved(context, item) }
        if (item.kind == "video" && onPhone) MenuItem("Save the audio", onClose, onClick = onExtract)
        MenuItem("Details", onClose, onClick = onDetails)
        MenuItem(removeLabel, onClose, onClick = onRemove)
        if (onPhone) MenuItem("Delete file", onClose, danger = true, onClick = onDelete)
    }
}

/** One menu line; [danger] draws it in the error colour. */
@Composable
fun MenuItem(label: String, onClose: () -> Unit, danger: Boolean = false, onClick: () -> Unit) = DropdownMenuItem(
    text = { Text(label, color = if (danger) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface) },
    onClick = { onClose(); onClick() },
)

/** Delete always asks first, naming the file (or how many) and its folder, and saying it can't be undone. */
@Composable
fun DeleteFilesDialog(files: List<LibraryItem>, onDismiss: () -> Unit, onDelete: () -> Unit) {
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
        PillButton("Delete", { onDismiss(); onDelete() }, kind = PillKind.Danger)
    }
}
