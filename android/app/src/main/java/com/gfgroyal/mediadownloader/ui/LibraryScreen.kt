package com.gfgroyal.mediadownloader.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Sort
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.Search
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.EmptyState
import com.gfgroyal.kit.Illustration
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.SearchPill
import com.gfgroyal.kit.SegmentedPill
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.mediadownloader.data.KIND_ALL
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.LibrarySort
import com.gfgroyal.mediadownloader.data.libraryView

private val KINDS = listOf(KIND_ALL to "All", "video" to "Video", "audio" to "Music", "image" to "Pictures")

/**
 * Everything the app saved, as a grid of cover cards: songs on a record, videos and pictures as they
 * are. Search, sort, and a kind pill narrow it; a tap opens a file in the app's own player or viewer, and
 * the three-dot menu (or a long press) is the same as on Downloads.
 */
@Composable
fun LibraryScreen(model: MainViewModel, gridState: LazyGridState, contentPadding: PaddingValues) {
    val items by model.library.collectAsStateWithLifecycle()
    val audio by model.audioState.collectAsStateWithLifecycle()
    var kind by rememberSaveable { mutableStateOf(KIND_ALL) }
    var sort by rememberSaveable { mutableStateOf(LibrarySort.Newest) }
    var query by rememberSaveable { mutableStateOf("") }
    val focus = LocalFocusManager.current
    var sorting by remember { mutableStateOf(false) }
    val shown = remember(items, kind, sort, query) { libraryView(items, kind, sort, query) }
    val full = GridItemSpan(2)
    LazyVerticalGrid(
        columns = GridCells.Fixed(2),
        state = gridState,
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = SCREEN_EDGE, end = SCREEN_EDGE, top = contentPadding.calculateTopPadding() + 8.dp,
            bottom = contentPadding.calculateBottomPadding()),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item(key = "search", span = { full }) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                SearchPill(query, { query = it }, "Search", Icons.Outlined.Search, Icons.Outlined.Close, "Clear",
                    onSubmit = { query = "" }, modifier = Modifier.weight(1f), whenEmpty = {}, onEnter = { focus.clearFocus() })
                Box {
                    IconButton(onClick = { sorting = true }) { Icon(Icons.AutoMirrored.Outlined.Sort, contentDescription = "Sort: ${sort.label}") }
                    DropdownMenu(expanded = sorting, onDismissRequest = { sorting = false }) {
                        LibrarySort.entries.forEach { option ->
                            MenuItem(if (option == sort) "✓  ${option.label}" else option.label, { sorting = false }) { sort = option }
                        }
                    }
                }
            }
        }
        item(key = "kinds", span = { full }) { SegmentedPill(KINDS, kind, { kind = it }, Modifier.fillMaxWidth()) }
        if (kind == "audio" && shown.isNotEmpty()) {
            item(key = "play-all", span = { full }) {
                PillButton("Play all", { model.playSongs(shown, shown.first()) }, kind = PillKind.Tonal, icon = Icons.Outlined.PlayArrow)
            }
        }
        if (shown.isEmpty()) {
            item(key = "empty", span = { full }) {
                if (items.isEmpty()) {
                    EmptyState(Illustration.Library, "Nothing saved yet", "Downloads appear here")
                } else {
                    EmptyState(Illustration.Search, "No results", "Try another search or filter")
                }
            }
        }
        items(shown, key = { it.id }) { item ->
            LibraryCard(item, model, playing = audio.itemId == item.id, spinning = audio.itemId == item.id && audio.playing,
                songs = shown.filter { it.kind == "audio" }, modifier = Modifier.animateItem())
        }
    }
}

/** One saved file as a cover card; the song that plays has its title in the accent and its record turning. */
@Composable
private fun LibraryCard(item: LibraryItem, model: MainViewModel, playing: Boolean, spinning: Boolean, songs: List<LibraryItem>, modifier: Modifier) {
    val context = LocalContext.current
    var menu by remember { mutableStateOf(false) }
    var details by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    val open = { if (item.kind == "audio" && item.uri.isNotEmpty()) model.playSongs(songs, item) else openSaved(context, item) }
    TintedCard(modifier.fillMaxWidth(), onClick = open, onClickLabel = "Open ${item.title}", onLongClick = { menu = true }) {
        Box {
            // Every card's picture is 16:9 here, so the grid's rows line up.
            CardThumbnail(item.kind, item.thumbnail, rememberArtwork(item.thumbnail), item, spinning = spinning, squarePhoto = false)
            Box(Modifier.align(Alignment.TopEnd)) {
                IconButton(onClick = { menu = true }) {
                    Box(Modifier.size(32.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.45f)), contentAlignment = Alignment.Center) {
                        Icon(Icons.Outlined.MoreVert, contentDescription = "More options for ${item.title}", tint = Color.White)
                    }
                }
                FileMenu(menu, { menu = false }, item, "Remove from library", onRemove = { model.forget(item) },
                    onExtract = { model.extractAudio(item) }, onDetails = { details = true }, onDelete = { deleting = true })
            }
        }
        Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp)) {
            Text(item.title, style = MaterialTheme.typography.titleSmall, minLines = 2, maxLines = 2, overflow = TextOverflow.Ellipsis,
                color = if (playing) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface)
            Spacer(Modifier.height(4.dp))
            MetaLine(item.kind, listOf(item))
        }
    }
    if (details) DetailsDialog(item, null) { details = false }
    if (deleting) DeleteFilesDialog(listOf(item), onDismiss = { deleting = false }) { model.deleteFile(item) }
}
