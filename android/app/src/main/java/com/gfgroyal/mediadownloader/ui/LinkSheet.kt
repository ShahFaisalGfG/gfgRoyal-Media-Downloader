package com.gfgroyal.mediadownloader.ui

import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Download
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.ChipRow
import com.gfgroyal.kit.GfgSwitch
import com.gfgroyal.kit.GlassSheet
import com.gfgroyal.kit.MorphLoader
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.SegmentedPill
import com.gfgroyal.kit.ShapeTile
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.kit.tileSecondary
import com.gfgroyal.mediadownloader.core.Analysis
import com.gfgroyal.mediadownloader.core.Entry
import com.gfgroyal.mediadownloader.core.FormatDefaults
import com.gfgroyal.mediadownloader.core.audioSize
import com.gfgroyal.mediadownloader.core.MIX_LIMIT
import com.gfgroyal.mediadownloader.core.isMix
import com.gfgroyal.mediadownloader.core.itemsSpec
import com.gfgroyal.mediadownloader.core.urlSplit

// The audio formats the sheet offers; Settings has every one.
private val SHEET_AUDIO = listOf("mp3" to "MP3", "m4a" to "M4A", "opus" to "Opus", "flac" to "FLAC")

/**
 * What a pasted link holds, and how to save it: video or audio, the quality, and a list's videos. The
 * sheet is glass over the link's own cover art (blurred, or its colour where blur is off). Opened over
 * another app ([overApp]), it leaves that app in view.
 */
@Composable
fun LinkSheet(model: MainViewModel, state: LinkState, overApp: Boolean = false) {
    val thumbnail = (state as? LinkState.Open)?.let { it.analysis?.thumbnail?.ifEmpty { null } ?: it.quick?.thumbnail }.orEmpty()
    GlassSheet(onDismiss = model::closeLink, artwork = rememberArtwork(thumbnail), overApp = overApp) {
        Column(Modifier.fillMaxWidth().padding(horizontal = SCREEN_EDGE).padding(bottom = 12.dp)) {
            when (state) {
                is LinkState.Open -> OpenContent(model, state)
                is LinkState.Failed -> Column(verticalArrangement = Arrangement.spacedBy(12.dp), modifier = Modifier.padding(vertical = 8.dp)) {
                    Text("Couldn't read this link", style = MaterialTheme.typography.titleLarge)
                    Text(state.message, style = MaterialTheme.typography.bodyMedium)
                    val signIn = state.signIn
                    if (signIn != null) {
                        val context = LocalContext.current
                        Buttons(onCancel = { model.readLink(state.url) }, cancel = "Try again", action = "Sign in") {
                            context.startActivity(SignInActivity.intent(context, signIn))
                        }
                    } else {
                        Buttons(onCancel = model::closeLink, cancel = "Close", action = "Try again") { model.readLink(state.url) }
                    }
                }
                LinkState.Idle -> Unit
            }
        }
    }
}

/** The sheet's header: the picture, the title, and a line of facts under it. */
@Composable
private fun Header(thumbnail: String, title: String, facts: String) {
    Row(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
        if (thumbnail.isNotEmpty()) Thumbnail(thumbnail, "", Modifier.width(104.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
            if (facts.isNotEmpty()) {
                Spacer(Modifier.height(2.dp))
                Text(facts, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

// The kinds of link known to hold several videos before they are read.
private val LISTS = setOf("playlist", "channel", "profile")

/** The qualities a list offers, "Best" (0) first: its videos differ, so each takes the nearest it has. */
private val LIST_HEIGHTS = listOf(0) + FormatDefaults.HEIGHT_OPTIONS.map { it.second }.filter { it > 0 }

/**
 * The link and how to save it. Everything that can be chosen before the link is read is there from the
 * start, Download included, and the rest fills in: a video's qualities, or a list's videos.
 */
@Composable
private fun OpenContent(model: MainViewModel, state: LinkState.Open) {
    val prefs by model.prefs.collectAsStateWithLifecycle()
    var videoOnly by remember(state.url) { mutableStateOf(state.inList) }
    var kind by remember(state.url) { mutableStateOf(state.kind) }
    var picked by remember(state.url) { mutableStateOf<Int?>(null) }
    var audioFormat by remember(state.url) { mutableStateOf(prefs.audioFormat.takeIf { format -> SHEET_AUDIO.any { it.first == format } } ?: "mp3") }
    var unticked by remember(state.url) { mutableStateOf(emptySet<Int>()) }
    var vault by remember(state.url) { mutableStateOf(prefs.saveToVault) }

    val wholeList = state.inList && !videoOnly
    val read = if (wholeList) state.list else state.analysis
    val listed = if (read != null) read.kind == "playlist" else wholeList || (!state.inList && state.source.kind in LISTS)
    // A video lists the qualities it has, each with its size (as Snaptube does).
    val heights = if (read != null && !listed) read.heights else emptyList()
    val height = (heights.ifEmpty { LIST_HEIGHTS }).let { offered -> picked?.takeIf { it in offered } ?: usualHeight(offered, prefs.maxHeight) }
    val entries = read?.entries?.takeIf { listed && read.selectable }.orEmpty()

    Column(Modifier.verticalScroll(rememberScrollState()).padding(vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        OpenHeader(state, read, wholeList)
        if (state.inList) {
            SegmentedPill(listOf(true to "This video", false to "Whole playlist"), videoOnly, { only -> videoOnly = only; if (!only) model.readList() },
                Modifier.fillMaxWidth(), onGlass = true)
        }
        if (heights.isNotEmpty()) {
            Label("Video")
            TileGrid(heights, columns = 3) { value ->
                QualityTile(kind == "video" && height == value, "${value}p", sizeNote(read?.heightSizes?.get(value) ?: 0, qualityName(value))) {
                    kind = "video"; picked = value
                }
            }
            Label("Audio")
            TileGrid(SHEET_AUDIO, columns = 4) { (value, label) ->
                val size = if (value in FormatDefaults.LOSSLESS_AUDIO) 0 else audioSize(read?.duration ?: 0.0, prefs.audioQuality)
                QualityTile(kind == "audio" && audioFormat == value, label, sizeNote(size, "Lossless")) { kind = "audio"; audioFormat = value }
            }
        } else if ((read != null && read.pictures == 0) || listed) {
            // A single video's own qualities are on their way; a list's are always these.
            Label("Video")
            ChipRow(LIST_HEIGHTS.map { it to (if (it == 0) "Best" else "${it}p") }, if (kind == "video") height else -1, { kind = "video"; picked = it })
            Label("Audio")
            ChipRow(SHEET_AUDIO, if (kind == "audio") audioFormat else "", { kind = "audio"; audioFormat = it })
        }
        when {
            read != null -> Unit
            wholeList && state.listError.isNotEmpty() -> Row(verticalAlignment = Alignment.CenterVertically) {
                Text(state.listError, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error, modifier = Modifier.weight(1f))
                PillButton("Try again", model::readList, kind = PillKind.Ghost)
            }
            else -> Loading()
        }
        if (entries.isNotEmpty()) {
            EntryList(entries, unticked) { unticked = it }
            // A mix goes on without end, so it comes in batches; a playlist is all here.
            if (isMix(state.source)) {
                PillButton(if (state.loadingMore) "Loading" else "Load $MIX_LIMIT more", model::loadMore, Modifier.fillMaxWidth(),
                    kind = PillKind.Tonal, enabled = !state.loadingMore)
            }
        }
        VaultChoice(prefs.vaultId.isNotEmpty(), prefs.vaultName, vault) { vault = it }
        val chosen = entries.map { it.index }.filter { it !in unticked }
        Buttons(onCancel = model::closeLink, enabled = entries.isEmpty() || chosen.isNotEmpty()) {
            val items = if (chosen.size == entries.size) "" else itemsSpec(chosen)
            val urls = entries.filter { it.index !in unticked }.map { it.url }
            model.download(state, Choice(kind, height, audioFormat, items, videoOnly, vault, urls))
        }
    }
}

/** The quality marked until one is picked: the best within the Settings limit. */
private fun usualHeight(offered: List<Int>, limit: Int): Int =
    if (limit == 0) offered.first() else offered.firstOrNull { it in 1..limit } ?: offered.first()

/** The sheet's header, from whatever is known of the link so far. */
@Composable
private fun OpenHeader(state: LinkState.Open, read: Analysis?, wholeList: Boolean) {
    val quick = state.quick
    val facts = if (read == null) listOfNotNull(quick?.uploader?.takeIf { !wholeList }) else listOfNotNull(
        read.uploader.ifEmpty { null },
        if (read.kind == "playlist") "${read.entries.size} videos" else read.duration.takeIf { it > 0 }?.let(::formatDuration),
        if (read.isLive) "Live" else null,
        when (read.pictures) { 0 -> null; 1 -> "Picture"; else -> "${read.pictures} pictures" },
    )
    Header(
        read?.thumbnail?.ifEmpty { null } ?: quick?.thumbnail.orEmpty(),
        read?.title ?: if (wholeList) "Playlist" else quick?.title ?: urlSplit(state.url).hostname.removePrefix("www."),
        facts.filter { it.isNotEmpty() }.joinToString(" \u00b7 "),
    )
}

@Composable
private fun Loading() {
    Row(verticalAlignment = Alignment.CenterVertically) {
        MorphLoader(size = 28.dp, label = "Loading")
        Spacer(Modifier.width(12.dp))
        Text("Loading", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** A list's videos, all ticked but [unticked]. */
@Composable
private fun EntryList(entries: List<Entry>, unticked: Set<Int>, onChange: (Set<Int>) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text("${entries.count { it.index !in unticked }} of ${entries.size} selected", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
        PillButton("All", { onChange(emptySet()) }, kind = PillKind.Ghost)
        Spacer(Modifier.width(8.dp))
        PillButton("None", { onChange(entries.map { it.index }.toSet()) }, kind = PillKind.Ghost)
    }
    TintedCard(Modifier.fillMaxWidth()) {
        LazyColumn(Modifier.heightIn(max = 280.dp)) {
            items(entries, key = { "${it.index}-${it.id}" }) { entry ->
                val ticked = entry.index !in unticked
                Row(
                    Modifier.fillMaxWidth().toggleable(ticked, role = Role.Checkbox) { onChange(if (ticked) unticked + entry.index else unticked - entry.index) }
                        .padding(end = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Checkbox(checked = ticked, onCheckedChange = null, modifier = Modifier.padding(12.dp))
                    Text("${entry.index}. ${entry.title}", maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
                        style = MaterialTheme.typography.bodyMedium)
                    if (entry.duration > 0) {
                        Text(formatDuration(entry.duration), style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(start = 8.dp))
                    }
                }
            }
        }
    }
}

@Composable
private fun Label(text: String) {
    Text(text, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary)
}

/** [options] as tiles, [columns] to a row. */
@Composable
private fun <T> TileGrid(options: List<T>, columns: Int, tile: @Composable (T) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        options.chunked(columns).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                row.forEach { option -> Column(Modifier.weight(1f)) { tile(option) } }
                repeat(columns - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
}

/** One quality as a tile: its name, and its size or a [note] under it. */
@Composable
private fun QualityTile(selected: Boolean, label: String, note: String, onClick: () -> Unit) {
    ShapeTile(selected, onClick, Modifier.fillMaxWidth(), contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp)) {
        Text(label, style = MaterialTheme.typography.titleSmall, maxLines = 1)
        Text(note.ifEmpty { "\u2013" }, style = MaterialTheme.typography.labelSmall, color = tileSecondary(), maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** "80.5 MB", or [otherwise] when the size isn't known. */
private fun sizeNote(size: Long, otherwise: String): String = if (size > 0) formatBytes(size) else otherwise

/** Cancel and the main action, at the sheet's foot. */
@Composable
private fun Buttons(onCancel: () -> Unit, cancel: String = "Cancel", action: String = "Download", enabled: Boolean = true, onAction: () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        PillButton(cancel, onCancel, Modifier.weight(1f), kind = PillKind.Ghost)
        PillButton(action, onAction, Modifier.weight(1.4f), kind = PillKind.Primary,
            icon = if (action == "Download") Icons.Outlined.Download else null, enabled = enabled)
    }
}

/** Save into the paired gfgLock vault instead of the phone's folders; shown only once a vault is paired. */
@Composable
private fun VaultChoice(paired: Boolean, name: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    if (!paired) return
    TintedCard(Modifier.fillMaxWidth(), onClick = { onChange(!checked) }) {
        Row(Modifier.padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Outlined.Lock, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text("Save to gfgLock", style = MaterialTheme.typography.titleSmall)
                if (name.isNotEmpty()) Text(name, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            GfgSwitch(checked, onCheckedChange = onChange)
        }
    }
}

/** What people call a quality: "4K", "Full HD"; "" for the rest. */
private fun qualityName(height: Int): String = when {
    height >= 4320 -> "8K"
    height >= 2160 -> "4K"
    height >= 1440 -> "2K"
    height >= 1080 -> "Full HD"
    height >= 720 -> "HD"
    else -> ""
}
