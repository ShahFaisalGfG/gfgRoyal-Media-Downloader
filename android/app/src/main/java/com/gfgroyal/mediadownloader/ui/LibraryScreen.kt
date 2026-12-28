package com.gfgroyal.mediadownloader.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.rounded.Sort
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.EmptyState
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.Illustration
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.SegmentedPill
import com.gfgroyal.kit.SettingsRow
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.mediadownloader.data.KIND_ALL
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.LibrarySort
import com.gfgroyal.mediadownloader.data.libraryView

private const val KIND_VAULTS = "vaults"

private val KINDS = listOf(KIND_ALL to "All", "video" to "Video", "audio" to "Music", "image" to "Pictures", KIND_VAULTS to "Vaults")

/**
 * Everything the app saved, as a grid of cover cards or as rows: songs on a record, videos and pictures as they
 * are. Search, sort, and a kind pill narrow it; a tap opens a file in the app's own player or viewer, the three-dot
 * menu is the same as on Downloads, and a long press picks files to act on together. The pill's last part is gfgLock's
 * vaults, which gfgLock itself shows. The bin beside the search opens the Trash: the files that are gone, to download
 * again or forget.
 */
@Composable
fun LibraryScreen(model: MainViewModel, gridState: LazyGridState, contentPadding: PaddingValues) {
    val library by model.library.collectAsStateWithLifecycle()
    val trash by model.trash.collectAsStateWithLifecycle()
    var inTrash by rememberSaveable { mutableStateOf(false) }
    val items = if (inTrash) trash else library
    val audio by model.audioState.collectAsStateWithLifecycle()
    val prefs by model.prefs.collectAsStateWithLifecycle()
    var kind by rememberSaveable { mutableStateOf(KIND_ALL) }
    var sort by rememberSaveable { mutableStateOf(LibrarySort.Newest) }
    var query by rememberSaveable { mutableStateOf("") }
    val focus = LocalFocusManager.current
    var sorting by remember { mutableStateOf(false) }
    var emptying by remember { mutableStateOf(false) }
    val shown = remember(items, inTrash, kind, sort, query) { libraryView(items, if (inTrash) KIND_ALL else kind, sort, query) }
    val ids = remember(shown) { shown.map { it.id } }
    fun showTrash(show: Boolean) {
        inTrash = show
        query = ""
    }
    // Under the one of the picked files, which Back lets go of first.
    BackHandler(inTrash) { showTrash(false) }
    val picked = rememberPicked(ids)
    val reach = rememberReach(model)
    var deleting by remember { mutableStateOf(emptyList<LibraryItem>()) }
    val rows = prefs.libraryAsList
    val full = GridItemSpan(if (rows) 1 else 2)
    Box(Modifier.fillMaxSize()) {
        LazyVerticalGrid(
            columns = GridCells.Fixed(if (rows) 1 else 2),
            state = gridState,
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(start = SCREEN_EDGE, end = SCREEN_EDGE, top = contentPadding.calculateTopPadding() + 8.dp,
                bottom = contentPadding.calculateBottomPadding()),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (inTrash) {
                item(key = "trash", span = { full }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        IconButton(onClick = { showTrash(false) }) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = "Back to the Library") }
                        Text("Trash", Modifier.weight(1f).padding(start = 4.dp), style = MaterialTheme.typography.titleLarge)
                        PillButton("Empty trash", { emptying = true }, kind = PillKind.Tonal, enabled = trash.isNotEmpty())
                    }
                }
            } else {
                item(key = "kinds", span = { full }) { SegmentedPill(KINDS, kind, { kind = it }, Modifier.fillMaxWidth()) }
            }
            if (kind == KIND_VAULTS && !inTrash) {
                item(key = "vaults", span = { full }) { VaultsPart(model, prefs.vaultId, prefs.vaultName) }
                return@LazyVerticalGrid
            }
            item(key = "search", span = { full }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    SearchField(query, { query = it }, "Search", Icons.Rounded.Search, Icons.Rounded.Close, "Clear",
                        onSubmit = { query = "" }, modifier = Modifier.weight(1f).padding(end = 4.dp), whenEmpty = {}, onEnter = { focus.clearFocus() })
                    Box {
                        IconButton(onClick = { sorting = true }) { Icon(Icons.AutoMirrored.Rounded.Sort, contentDescription = "Sort: ${sort.label}") }
                        DropdownMenu(expanded = sorting, onDismissRequest = { sorting = false }) {
                            LibrarySort.entries.forEach { option ->
                                MenuItem(if (option == sort) "✓  ${option.label}" else option.label, { sorting = false }) { sort = option }
                            }
                        }
                    }
                    IconButton(onClick = { model.updatePrefs { it.copy(libraryAsList = !rows) } }) {
                        Icon(if (rows) GfgIcons.Grid else GfgIcons.List, contentDescription = if (rows) "Show as grid" else "Show as list")
                    }
                    if (!inTrash) IconButton(onClick = { showTrash(true) }) { Icon(GfgIcons.Delete, contentDescription = "Trash") }
                }
            }
            if (kind == "audio" && !inTrash && shown.isNotEmpty()) {
                item(key = "play-all", span = { full }) {
                    PillButton("Play all", { model.playSongs(shown, shown.first()) }, kind = PillKind.Tonal, icon = Icons.Rounded.PlayArrow)
                }
            }
            if (shown.isEmpty()) {
                item(key = "empty", span = { full }) {
                    if (items.isEmpty() && inTrash) {
                        EmptyState(Illustration.Files, "Trash is empty", "Deleted downloads appear here")
                    } else if (items.isEmpty()) {
                        EmptyState(Illustration.Library, "Nothing saved yet", "Downloads appear here")
                    } else {
                        EmptyState(Illustration.Search, "No results", "Try another search or filter")
                    }
                }
            }
            items(shown, key = { it.id }) { item ->
                LibraryCard(item, rows, model, reach, picked, playing = audio.itemId == item.id, spinning = audio.itemId == item.id && audio.playing,
                    songs = shown.filter { it.kind == "audio" }, modifier = Modifier.animateItem())
            }
        }
        PickedBar(picked, ids) { close ->
            val files = shown.filter { it.id in picked.keys }
            val leave = { close(); picked.clear() }
            if (inTrash) {
                MenuItem("Download again", leave) { model.downloadAgain(files) }
                MenuItem("Remove from trash", leave) { model.removeFromTrash(files) }
                return@PickedBar
            }
            FilesMenuItems(files, model, reach, leave)
            files.singleOrNull()?.takeIf { it.sourceUrl.isNotEmpty() }?.let { file ->
                MenuItem("Download again", leave) { model.downloadAgain(file.sourceUrl, file.kind) }
            }
            MenuItem("Remove from library", leave) { model.forget(files) }
            MenuItem(if (files.size == 1) "Delete file" else "Delete files", leave, danger = true) { deleting = files }
        }
    }
    if (emptying) {
        val close = { emptying = false }
        GlassDialog(onDismiss = close, title = "Empty the trash?", text = {
            Text(if (trash.size == 1) "1 deleted file leaves this list." else "${trash.size} deleted files leave this list.", style = MaterialTheme.typography.bodyMedium)
        }) {
            PillButton("Cancel", close, kind = PillKind.Ghost)
            PillButton("Empty trash", { close(); model.removeFromTrash(trash) }, kind = PillKind.Danger)
        }
    }
    if (deleting.isNotEmpty()) DeleteFilesDialog(deleting, onDismiss = { deleting = emptyList() }) { model.deleteFiles(it) }
}

/** The paired vault, and all of gfgLock's; both open in gfgLock, over this app. */
@Composable
private fun VaultsPart(model: MainViewModel, vaultId: String, vaultName: String) {
    val context = LocalContext.current
    if (!model.gfgLockInstalled) return EmptyState(Illustration.Vault, "Requires gfgLock", "Your vaults appear here")
    TintedCard(Modifier.fillMaxWidth()) {
        val open = @Composable { Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, contentDescription = null) }
        if (vaultId.isNotEmpty()) {
            SettingsRow(vaultName.ifEmpty { "Vault" }, subtitle = "Paired vault", icon = GfgIcons.Lock, onClick = { model.openVault(context, vaultId) }, trailing = open)
        }
        SettingsRow("All vaults", icon = GfgIcons.Shield, divider = vaultId.isNotEmpty(), onClick = { model.openVault(context, null) }, trailing = open)
    }
}

/**
 * One saved file, as a cover card or as a row; the song that plays has its title in the accent and its record turning.
 * One in the Trash has Download again on its picture, which a tap does too.
 */
@Composable
private fun LibraryCard(item: LibraryItem, asRow: Boolean, model: MainViewModel, reach: Reach, picked: Picked<Long>, playing: Boolean, spinning: Boolean,
                        songs: List<LibraryItem>, modifier: Modifier) {
    val context = LocalContext.current
    var menu by remember { mutableStateOf(false) }
    var details by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    val chosen = picked.mark(item.id)
    val titleColor = if (playing) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface
    val again = { model.downloadAgain(item.sourceUrl, item.kind) }
    fun open() = if (item.missing) again() else reach(item) { file ->
        if (file.kind == "audio") model.playSongs(songs.map { if (it.id == file.id) file else it }, file) else openSaved(context, file)
    }
    val menuItems: @Composable () -> Unit = {
        if (item.missing) DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            val close = { menu = false }
            MenuItem("Download again", close, onClick = again)
            MenuItem("Details", close) { details = true }
            MenuItem("Select", close) { picked.toggle(item.id) }
            MenuItem("Remove from trash", close) { model.removeFromTrash(listOf(item)) }
        } else FileMenu(menu, { menu = false }, item, item.sourceUrl, model, reach, "Remove from library", onRemove = { model.forget(listOf(item)) },
            onDetails = { details = true }, onSelect = { picked.toggle(item.id) }, onDelete = { deleting = true })
    }
    val facts: @Composable () -> Unit = { MetaLine(item.kind, listOf(item)) }
    TintedCard(modifier.fillMaxWidth().pickRing(chosen).semantics { if (chosen != null) selected = chosen },
        onClick = { if (chosen != null) picked.toggle(item.id) else open() }, onClickLabel = if (chosen != null) "Select" else if (item.missing) "Download ${item.title} again" else "Open ${item.title}",
        onLongClick = { picked.toggle(item.id) }, onLongClickLabel = "Select") {
        // Every card's picture is 16:9 here, so the rows line up.
        val picture: @Composable () -> Unit = {
            val cover = rememberCover(item.thumbnail, item)
            Box {
                CardThumbnail(item.kind, cover, rememberArtwork(cover), item.takeUnless { it.missing }, spinning = spinning, squarePhoto = false)
                if (item.missing && chosen == null) PictureAction(GfgIcons.Download, "Download again", Modifier.matchParentSize(), again)
            }
        }
        if (asRow) {
            MediaRow(item.title, titleColor, chosen, onMenu = { menu = true }, menu = menuItems, picture = { picture() }, Modifier.padding(bottom = 10.dp)) { facts() }
        } else {
            Box {
                picture()
                Box(Modifier.align(Alignment.TopEnd)) {
                    if (chosen != null) {
                        PickMark(chosen, Modifier.padding(4.dp).background(Color.Black.copy(alpha = 0.45f), CircleShape), tint = Color.White)
                    } else {
                        IconButton(onClick = { menu = true }) {
                            Box(Modifier.size(32.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.45f)), contentAlignment = Alignment.Center) {
                                Icon(Icons.Rounded.MoreVert, contentDescription = "More options for ${item.title}", tint = Color.White)
                            }
                        }
                    }
                    menuItems()
                }
            }
            Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(item.title, style = MaterialTheme.typography.titleSmall, minLines = 2, maxLines = 2, overflow = TextOverflow.Ellipsis, color = titleColor)
                facts()
            }
        }
    }
    if (details) DetailsDialog(item, null) { details = false }
    if (deleting) DeleteFilesDialog(listOf(item), onDismiss = { deleting = false }) { model.deleteFiles(it) }
}
