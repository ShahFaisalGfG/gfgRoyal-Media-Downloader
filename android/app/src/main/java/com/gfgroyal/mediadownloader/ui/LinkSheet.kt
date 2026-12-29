package com.gfgroyal.mediadownloader.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedIconToggleButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.ChipRow
import com.gfgroyal.kit.DOT
import com.gfgroyal.kit.GfgIcons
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
import com.gfgroyal.mediadownloader.core.MIX_LIMIT
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.core.audioSize
import com.gfgroyal.mediadownloader.core.browserMayHaveBetter
import com.gfgroyal.mediadownloader.core.isMix
import com.gfgroyal.mediadownloader.core.itemsSpec
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.download.DownloadQueue

// The audio formats the sheet offers; Settings has every one.
private val SHEET_AUDIO = listOf("mp3" to "MP3", "m4a" to "M4A", "opus" to "Opus", "flac" to "FLAC")

/**
 * What a pasted link holds, and how to save it: video or audio, the quality, and a list's videos. The
 * sheet is glass over the link's own cover art (blurred, or its colour where blur is off). Opened over
 * another app ([overApp]), it leaves that app in view. [onBrowse] opens the link's page in the Browser, offered
 * when the page may hold what the link doesn't (null where that page is open already); [onOthers] lists the other videos of the Browser's page.
 */
@Composable
fun LinkSheet(model: MainViewModel, state: LinkState, onBrowse: ((String) -> Unit)?, onSignIn: (Site) -> Unit,
              onOthers: () -> Unit = {}, overApp: Boolean = false) {
    val browse = onBrowse?.let { open -> { url: String -> model.closeLink(); open(url) } }
    val others = { model.closeLink(); onOthers() }
    val thumbnail = (state as? LinkState.Open)?.let { it.analysis?.thumbnail?.ifEmpty { null } ?: it.quick?.thumbnail }.orEmpty()
    GlassSheet(onDismiss = model::closeLink, artwork = rememberArtwork(thumbnail), overApp = overApp) {
        Column(Modifier.fillMaxWidth().padding(horizontal = SCREEN_EDGE).padding(bottom = 12.dp)) {
            when (state) {
                is LinkState.Open -> OpenContent(model, state, browse, others)
                is LinkState.Failed -> Column(verticalArrangement = Arrangement.spacedBy(12.dp), modifier = Modifier.padding(vertical = 8.dp)) {
                    Text("Couldn't read this link", style = MaterialTheme.typography.titleLarge)
                    Text(state.message, style = MaterialTheme.typography.bodyMedium)
                    val signIn = state.signIn
                    if (signIn != null) {
                        Buttons(onCancel = { model.readLink(state.url) }, cancel = "Try again", action = "Sign in") { onSignIn(signIn) }
                    } else if (state.browse && browse != null) {
                        Buttons(onCancel = { model.readLink(state.url) }, cancel = "Try again", action = BROWSE) { browse(state.url) }
                    } else if (state.url.isEmpty()) { // an Incognito page's, which it can be tried from again
                        PillButton("Close", model::closeLink, Modifier.fillMaxWidth(), kind = PillKind.Ghost)
                    } else {
                        Buttons(onCancel = model::closeLink, cancel = "Close", action = "Try again") { model.readLink(state.url) }
                    }
                }
                LinkState.Idle -> Unit
            }
        }
    }
}

/** Opens a link's page in the Browser. */
const val BROWSE = "Open in Browser"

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
private fun OpenContent(model: MainViewModel, state: LinkState.Open, onBrowse: ((String) -> Unit)?, onOthers: () -> Unit) {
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
    // One video whose qualities the site doesn't tell has only its best to give.
    val limits = if (read != null && !listed) listOf(0) else LIST_HEIGHTS
    val height = (heights.ifEmpty { limits }).let { offered -> picked?.takeIf { it in offered } ?: usualHeight(offered, prefs.maxHeight) }
    val entries = read?.entries?.takeIf { listed && read.selectable }.orEmpty()

    val chosen = entries.map { it.index }.filter { it !in unticked }
    val choice = Choice(kind, height, audioFormat, if (chosen.size == entries.size) "" else itemsSpec(chosen), videoOnly, vault,
        entries.filter { it.index !in unticked }.map { it.url })
    // The file this link was saved as before, for what is picked now.
    val saved by produceState<DownloadQueue.SavedCopy?>(null, state.url, read, listed, choice) {
        value = if (listed) null else model.savedCopy(state, choice)
    }
    val haveIt = saved?.same == true

    // The choices scroll; Download stays in reach under them.
    Column(Modifier.padding(vertical = 8.dp)) {
        Column(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            OpenHeader(state, read, wholeList)
            saved?.let { SavedNote(it, model) }
            if (state.inList) {
                SegmentedPill(listOf(true to "This video", false to "Whole playlist"), videoOnly, { only -> videoOnly = only; if (!only) model.readList() },
                    Modifier.fillMaxWidth(), onGlass = true)
            }
            if (heights.isNotEmpty()) {
                Label("Video")
                // The low qualities wait behind More, unless the chosen one is among them.
                var all by remember(state.url) { mutableStateOf(false) }
                val top = heights.take(SHOWN_QUALITIES - 1)
                val folded = !all && heights.size > SHOWN_QUALITIES && height in top
                TileGrid(if (folded) top + MORE else heights, columns = if (roomForThree()) 3 else 2) { value ->
                    if (value == MORE) {
                        QualityTile(false, "More", "${heights[top.size]}p to ${heights.last()}p", badge = "", fact = "", role = Role.Button) { all = true }
                    } else QualityTile(kind == "video" && height == value, "${value}p", sizeNote(read?.heightSizes?.get(value) ?: 0, ""),
                        badge = qualityName(value), fact = read?.heightRates?.get(value)?.let { "$it fps" }.orEmpty()) {
                        kind = "video"; picked = value
                    }
                }
                Label("Audio")
                TileGrid(SHEET_AUDIO, columns = 2) { (value, label) ->
                    val source = read?.audio?.get(value)
                    val lossless = value in FormatDefaults.LOSSLESS_AUDIO
                    val size = if (lossless) 0 else if (source?.kept == true) source.size else audioSize(read?.duration ?: 0.0, prefs.audioQuality)
                    // The site's own bitrate, or what converting leaves of it: a higher setting adds no quality.
                    val kbps = source?.let { if (it.kept || lossless) it.kbps else minOf(it.kbps, prefs.audioQuality) } ?: 0
                    QualityTile(kind == "audio" && audioFormat == value, label, sizeNote(size, if (lossless) "Lossless" else ""),
                        badge = if (kbps >= HIGH_KBPS) "HQ" else "", fact = if (kbps > 0) "${kbps}k" else "") { kind = "audio"; audioFormat = value }
                }
            } else if ((read != null && read.pictures == 0) || listed) {
                Label("Video")
                ChipRow(limits.map { it to (if (it == 0) "Best" else "${it}p") }, if (kind == "video") height else -1, { kind = "video"; picked = it })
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
            if (onBrowse != null && state.info == null && !state.private && !listed && read != null &&
                browserMayHaveBetter(state.url, state.source.site, read, prefs.maxHeight)) {
                OtherWay(GlobeIcon, BROWSE, "The page may have a higher quality") { onBrowse(state.url) }
            }
            if (state.others > 0) OtherWay(VideosIcon, "Other videos", "${state.others} more on this page", onOthers)
        }
        Spacer(Modifier.height(8.dp))
        // An Incognito page's link downloads from its details, so those come first.
        Buttons(
            onCancel = model::closeLink,
            action = if (haveIt) "Download again" else "Download",
            quiet = haveIt,
            enabled = (entries.isEmpty() || chosen.isNotEmpty()) && (!state.private || state.info != null),
            between = { if (prefs.vaultId.isNotEmpty()) VaultToggle(prefs.vaultName, vault) { vault = it } },
        ) {
            model.download(state, choice.copy(again = haveIt))
        }
    }
}

/** Says that the link's file is here already, with Open for it; as what it was saved, when that isn't what is picked. */
@Composable
private fun SavedNote(copy: DownloadQueue.SavedCopy, model: MainViewModel) {
    val context = LocalContext.current
    val reach = rememberReach(model)
    TintedCard(Modifier.fillMaxWidth()) {
        Row(Modifier.padding(start = 16.dp, end = 8.dp, top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.CheckCircle, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
            Text(copy.text, Modifier.weight(1f).padding(horizontal = 12.dp), style = MaterialTheme.typography.titleSmall)
            PillButton("Open", {
                reach(copy.file) {
                    openSaved(context, it)
                    model.closeLink()
                }
            }, kind = if (copy.same) PillKind.Primary else PillKind.Ghost)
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
        read?.title ?: if (wholeList) "Playlist" else quick?.title ?: urlSplit(state.url).hostname.removePrefix("www.").ifEmpty { "Incognito" },
        facts.filter { it.isNotEmpty() }.joinToString(DOT),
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
    val covers = entries.any { it.thumbnail.isNotEmpty() }
    TintedCard(Modifier.fillMaxWidth()) {
        LazyColumn(Modifier.heightIn(max = if (covers) 340.dp else 280.dp)) {
            items(entries, key = { "${it.index}-${it.id}" }) { entry ->
                val ticked = entry.index !in unticked
                Row(
                    Modifier.fillMaxWidth().toggleable(ticked, role = Role.Checkbox) { onChange(if (ticked) unticked + entry.index else unticked - entry.index) }
                        .padding(end = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Checkbox(checked = ticked, onCheckedChange = null, modifier = Modifier.padding(12.dp))
                    if (covers) Thumbnail(entry.thumbnail, "", Modifier.padding(vertical = 6.dp).padding(end = 12.dp).width(84.dp))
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

/** True where three tiles side by side have room for a size and a frame rate; large text needs more of it. */
@Composable
private fun roomForThree(): Boolean {
    val width = LocalWindowInfo.current.containerSize.width
    return with(LocalDensity.current) { width.toDp() / fontScale } >= 400.dp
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

/** How many quality tiles show at first, and what stands for the More tile among the heights. */
private const val SHOWN_QUALITIES = 6
private const val MORE = -1

/** Sound at this bitrate or above is marked HQ. */
private const val HIGH_KBPS = 256

/** One quality as a tile: its name with a [badge] ("HD"), and under it its size and a [fact] ("60 fps") where they are known. */
@Composable
private fun QualityTile(selected: Boolean, label: String, note: String, badge: String, fact: String,
                        role: Role = Role.RadioButton, onClick: () -> Unit) {
    ShapeTile(selected, onClick, Modifier.fillMaxWidth(), contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp), role = role) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(label, style = MaterialTheme.typography.titleSmall, maxLines = 1)
            if (badge.isNotEmpty()) Badge(badge)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(note.ifEmpty { "\u2013" }, style = MaterialTheme.typography.labelSmall, color = tileSecondary(), maxLines = 1)
            if (fact.isNotEmpty()) {
                Text(fact, Modifier.weight(1f), style = MaterialTheme.typography.labelSmall, color = tileSecondary(), maxLines = 1,
                    overflow = TextOverflow.Ellipsis, textAlign = TextAlign.End)
            }
        }
    }
}

/** A quality's class in a small outlined box. */
@Composable
private fun Badge(text: String) {
    val color = MaterialTheme.colorScheme.primary
    Text(text, Modifier.border(1.dp, color, RoundedCornerShape(4.dp)).padding(horizontal = 4.dp), color = color, maxLines = 1,
        style = MaterialTheme.typography.labelSmall.copy(fontSize = 9.sp, lineHeight = 13.sp, fontWeight = FontWeight.Bold))
}

/** "80.5 MB", or [otherwise] when the size isn't known. */
private fun sizeNote(size: Long, otherwise: String): String = if (size > 0) formatBytes(size) else otherwise

/** Cancel and the main action ([quiet] when something else is likelier), at the sheet's foot, with a small control [between] them when there is one. */
@Composable
private fun Buttons(
    onCancel: () -> Unit,
    cancel: String = "Cancel",
    action: String = "Download",
    enabled: Boolean = true,
    quiet: Boolean = false,
    between: @Composable () -> Unit = {},
    onAction: () -> Unit,
) {
    Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically) {
        PillButton(cancel, onCancel, Modifier.weight(1f), kind = PillKind.Ghost)
        between()
        PillButton(action, onAction, Modifier.weight(1.4f), kind = if (quiet) PillKind.Tonal else PillKind.Primary,
            icon = if (action == "Download") GfgIcons.Download else null, enabled = enabled)
    }
}

/** Leave the sheet for something that may suit better: the link's page, or the page's other videos. */
@Composable
private fun OtherWay(icon: ImageVector, title: String, note: String, onClick: () -> Unit) {
    TintedCard(Modifier.fillMaxWidth(), onClick = onClick) {
        Row(Modifier.padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall)
                Text(note, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

/** Save into the paired gfgLock vault ([name]) instead of the phone's folders: a closed, filled lock when on. */
@Composable
private fun VaultToggle(name: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    val label = if (name.isEmpty()) "Save to gfgLock" else "Save to gfgLock, $name"
    OutlinedIconToggleButton(
        checked = checked,
        onCheckedChange = onChange,
        modifier = Modifier.size(48.dp),
        colors = IconButtonDefaults.outlinedIconToggleButtonColors(
            contentColor = MaterialTheme.colorScheme.primary,
            checkedContainerColor = MaterialTheme.colorScheme.primaryContainer,
            checkedContentColor = MaterialTheme.colorScheme.onPrimaryContainer,
        ),
        border = BorderStroke(1.dp, if (checked) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant),
    ) {
        Icon(if (checked) GfgIcons.Lock else GfgIcons.LockOpen, contentDescription = label)
    }
}

/** What people call a quality: "4K", "FHD"; "" for the rest. */
private fun qualityName(height: Int): String = when {
    height >= 4320 -> "8K"
    height >= 2160 -> "4K"
    height >= 1440 -> "2K"
    height >= 1080 -> "FHD"
    height >= 720 -> "HD"
    else -> ""
}
