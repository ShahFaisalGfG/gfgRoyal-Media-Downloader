package com.gfgroyal.mediadownloader.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGesturesAfterLongPress
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.onLongClick
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.toOffset
import androidx.compose.ui.unit.toSize
import androidx.compose.ui.zIndex
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import coil.compose.AsyncImage
import com.gfgroyal.kit.GfgTextField
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.mediadownloader.browser.SpeedDials
import com.gfgroyal.mediadownloader.data.SpeedDial
import java.io.File

private val TILE = 60.dp
private val TILE_SHAPE = RoundedCornerShape(18.dp)
private const val NONE = -1L

/**
 * A new tab: the sites the user keeps at hand, as large tiles. A tile held down can be moved, or let go to
 * open its menu.
 */
@Composable
fun SpeedDialPage(browser: BrowserViewModel) {
    val dials by browser.dials.collectAsStateWithLifecycle()
    val icons by browser.icons.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { browser.readyDials() }
    var editing by remember { mutableStateOf<SpeedDial?>(null) }
    var adding by rememberSaveable { mutableStateOf(false) }

    val grid = rememberLazyGridState()
    val haptics = LocalHapticFeedback.current
    var order by remember(dials) { mutableStateOf(dials) }
    var moving by remember { mutableLongStateOf(NONE) }
    var menu by remember { mutableLongStateOf(NONE) }
    var place by remember { mutableStateOf(Offset.Zero) } // where the finger has taken the tile
    fun itemOf(id: Long) = grid.layoutInfo.visibleItemsInfo.firstOrNull { it.key == id }

    fun carry(by: Offset) {
        val item = itemOf(moving) ?: return
        place += by
        val middle = place + Offset(item.size.width / 2f, item.size.height / 2f)
        val over = grid.layoutInfo.visibleItemsInfo.firstOrNull { other ->
            other.key != moving && other.key is Long && Rect(other.offset.toOffset(), other.size.toSize()).contains(middle)
        } ?: return
        val tile = order.first { it.id == moving }
        val to = order.indexOfFirst { it.id == over.key }
        order = (order - tile).toMutableList().apply { add(to, tile) }
    }

    LazyVerticalGrid(GridCells.Adaptive(80.dp), Modifier.fillMaxSize(), grid, PaddingValues(horizontal = SCREEN_EDGE, vertical = 12.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        items(order, key = { it.id }) { dial ->
            val held = moving == dial.id
            val tile by rememberUpdatedState(dial)
            val moves = Modifier.pointerInput(dial.id) {
                detectDragGesturesAfterLongPress(
                    onDragStart = {
                        haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                        place = itemOf(tile.id)?.offset?.toOffset() ?: Offset.Zero
                        moving = tile.id
                        menu = tile.id
                    },
                    onDragEnd = {
                        if (menu == NONE) browser.arrangeDials(order.map { it.id })
                        moving = NONE
                    },
                    onDragCancel = { moving = NONE },
                    onDrag = { change, by ->
                        change.consume()
                        menu = NONE
                        carry(by)
                    },
                )
            }
            Box(if (held) Modifier.zIndex(1f).graphicsLayer {
                val home = itemOf(dial.id)?.offset?.toOffset() ?: place
                translationX = place.x - home.x
                translationY = place.y - home.y
                scaleX = 1.08f
                scaleY = 1.08f
            } else Modifier.animateItem(), contentAlignment = Alignment.TopCenter) {
                Tile(dial.title, Modifier.semantics { onLongClick("More options") { menu = dial.id; true } }.clickable { browser.openDial(dial) }.then(moves)) {
                    SiteIcon(dial.title, icons[SpeedDials.siteOf(dial.address)])
                }
                val at = order.indexOf(dial)
                fun shift(to: Int) = browser.arrangeDials((order - dial).toMutableList().apply { add(to, dial) }.map { it.id })
                DropdownMenu(expanded = menu == dial.id && !held, onDismissRequest = { menu = NONE }) {
                    val close = { menu = NONE }
                    MenuItem("Edit", close, icon = Icons.Outlined.Edit) { editing = dial }
                    if (at > 0) MenuItem("Move back", close, icon = Icons.AutoMirrored.Outlined.ArrowBack) { shift(at - 1) }
                    if (at < order.lastIndex) MenuItem("Move forward", close, icon = Icons.AutoMirrored.Outlined.ArrowForward) { shift(at + 1) }
                    MenuItem("Remove", close, danger = true, icon = Icons.Outlined.Delete) { browser.removeDial(dial) }
                }
            }
        }
        item(key = "add") {
            Tile("Add", Modifier.animateItem().clickable { adding = true }) { Icon(Icons.Outlined.Add, contentDescription = null, tint = MaterialTheme.colorScheme.primary) }
        }
    }
    if (adding) DialDialog("Add a site", "", "", onClose = { adding = false }) { title, address -> browser.addDial(address, title) }
    editing?.let { dial ->
        DialDialog("Edit", dial.title, dial.address, onClose = { editing = null }) { title, address -> browser.changeDial(dial, address, title) }
    }
}

@Composable
private fun Tile(title: String, modifier: Modifier, content: @Composable () -> Unit) {
    Column(Modifier.clip(TILE_SHAPE).then(modifier).padding(6.dp), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        TintedCard(Modifier.size(TILE), shape = TILE_SHAPE) { Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { content() } }
        Text(title, style = MaterialTheme.typography.labelMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** A site's own icon, or its first letter until there is one. */
@Composable
fun SiteIcon(title: String, icon: File?, modifier: Modifier = Modifier.size(36.dp)) {
    if (icon != null) {
        AsyncImage(icon, contentDescription = null, contentScale = ContentScale.Fit, modifier = modifier.clip(RoundedCornerShape(8.dp)))
        return
    }
    Box(modifier.clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.primaryContainer), contentAlignment = Alignment.Center) {
        Text(title.trim().take(1).uppercase(), color = MaterialTheme.colorScheme.onPrimaryContainer, style = MaterialTheme.typography.titleMedium)
    }
}

/** Asks for a tile's name and address; [onSave] tells whether the address will do. */
@Composable
private fun DialDialog(heading: String, title: String, address: String, onClose: () -> Unit, onSave: (String, String) -> Boolean) {
    var name by rememberSaveable { mutableStateOf(title) }
    var link by rememberSaveable { mutableStateOf(address) }
    var refused by remember { mutableStateOf(false) }
    fun save() {
        if (onSave(name.trim(), link.trim())) onClose() else refused = true
    }
    GlassDialog(onDismiss = onClose, title = heading, text = {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            GfgTextField(link, { link = it; refused = false }, "Address", isError = refused,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next))
            GfgTextField(name, { name = it }, "Name", keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { save() }))
        }
    }) {
        PillButton("Cancel", onClose, kind = PillKind.Ghost)
        PillButton("Save", ::save, enabled = link.isNotBlank())
    }
}
