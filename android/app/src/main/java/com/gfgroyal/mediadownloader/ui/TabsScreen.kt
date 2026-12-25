package com.gfgroyal.mediadownloader.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.Circle
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.DeleteSweep
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.GridView
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.Restore
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.VisibilityOff
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.onLongClick
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.zIndex
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.ArtworkBackdrop
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GfgTextField
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.SearchPill
import com.gfgroyal.kit.SegmentedPill
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.mediadownloader.browser.PageAction
import com.gfgroyal.mediadownloader.browser.SpeedDials
import com.gfgroyal.mediadownloader.browser.TabCard
import com.gfgroyal.mediadownloader.browser.TabSet
import com.gfgroyal.mediadownloader.browser.TabState
import com.gfgroyal.mediadownloader.browser.cards
import java.io.File
import kotlin.math.abs
import kotlinx.coroutines.launch

/**
 * Every open tab as a card with a picture of its page, Normal's or Incognito's. A group is one card, which opens
 * on its tabs. Sliding a card aside closes it, and holding it selects it, to group or close several.
 */
@Composable
fun TabsScreen(state: TabsState, browser: BrowserViewModel) {
    val icons by browser.icons.collectAsStateWithLifecycle()
    val page by browser.state.collectAsStateWithLifecycle()
    val focus = LocalFocusManager.current
    var opened by rememberSaveable(state.private) { mutableIntStateOf(0) }
    var grouped by rememberSaveable { mutableStateOf(false) } // only the groups are listed
    var wanted by rememberSaveable(state.private) { mutableStateOf("") }
    val set = state.sets[opened]?.takeIf { set -> !state.covered && state.shown.any { it.set == set.id } }
    var picking by remember(state.private, state.locked, set?.id) { mutableStateOf(false) }
    var picked by remember(state.private, state.locked, set?.id) { mutableStateOf(emptySet<Int>()) }
    var naming by remember(state.covered) { mutableStateOf<SetNaming?>(null) }
    val shown = when {
        set != null -> state.shown.filter { it.set == set.id }.map { TabCard(listOf(it)) }
        grouped -> cards(state.shown, state.sets).filter { it.set != null } + state.shelf.map { (id, tabs) -> TabCard(tabs, state.sets[id], open = false) }
        wanted.isNotBlank() -> state.shown.filter { it.matches(wanted) }.map { TabCard(listOf(it)) }
        else -> cards(state.shown, state.sets)
    }
    fun leavePicking() {
        picking = false
        picked = emptySet()
    }
    fun pick(card: TabCard) {
        val ids = card.tabs.map { it.id }
        picking = true
        picked = if (picked.containsAll(ids)) picked - ids.toSet() else picked + ids
    }

    val dragging = remember { TabDragging() }
    // Cards can be moved in the whole list; inside a group they are together already.
    val moves = !picking && !grouped && wanted.isBlank()
    val mixes = set == null
    fun land(card: TabCard, to: Landing) {
        val ids = card.tabs.map { it.id }
        val target = shown.firstOrNull { it.key == to.key }
        when {
            to.key == OUT -> browser.takeOut(ids)
            target == null -> state.sets.keys.firstOrNull { into(it) == to.key }?.let { browser.putIn(it, ids) }
            to.side != Side.WITH -> browser.move(ids, target.tabs.map { it.id }, after = to.side == Side.AFTER)
            target.set != null -> browser.putIn(target.set.id, ids)
            card.set != null -> browser.putIn(card.set.id, target.tabs.map { it.id })
            else -> browser.putTogether(target.tabs.map { it.id } + ids, "", TabSet.nextColor(state.sets.values))
        }
    }

    BackHandler { browser.listTabs(false) }
    BackHandler(wanted.isNotEmpty()) { wanted = "" }
    BackHandler(grouped) { grouped = false }
    BackHandler(set != null) { opened = 0 }
    BackHandler(picking, ::leavePicking)
    if (state.private) HiddenFromRecents()
    ArtworkBackdrop(null, Modifier.fillMaxSize().pointerInput(Unit) { detectTapGestures { } }) {
        Column(Modifier.fillMaxSize().safeDrawingPadding()) {
            Row(Modifier.fillMaxWidth().heightIn(min = 60.dp).padding(horizontal = 8.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(4.dp),
                verticalAlignment = Alignment.CenterVertically) {
                when {
                    picking -> PickingBar(state.shown.count { it.id in picked }, inSet = set != null, ::leavePicking,
                        onGroup = {
                            val known = state.shown.firstOrNull { it.id in picked && it.set in state.sets }?.let { state.sets[it.set] }
                            naming = SetNaming(known ?: TabSet(0, color = TabSet.nextColor(state.sets.values)), picked)
                        },
                        onTakeOut = { browser.takeOut(picked); leavePicking() },
                        onClose = { browser.close(picked); leavePicking() })
                    set != null -> SetBar(set, shown.size, onBack = { opened = 0 }, onNew = { browser.openTabIn(set.id) }) { close ->
                        SetMenu(TabCard(shown.map { it.tabs.first() }, set), browser, close) { naming = SetNaming(set) }
                    }
                    else -> ModeBar(state, browser, grouped, onGrouped = { grouped = it }, onSelect = { picking = true })
                }
            }
            if (state.covered) {
                LockedIncognito(browser::unlockIncognito)
                return@Column
            }
            if (set == null && !grouped && !picking) {
                SearchPill(wanted, { wanted = it }, "Search your tabs", Icons.Outlined.Search, Icons.Outlined.Close, "Clear", { wanted = "" },
                    Modifier.fillMaxWidth().padding(horizontal = SCREEN_EDGE, vertical = 4.dp), onEnter = focus::clearFocus, height = 46.dp)
            }
            val grid = rememberLazyGridState()
            LaunchedEffect(state.private, set?.id, grouped) {
                grid.scrollToItem(shown.indexOfFirst { card -> card.tabs.any { it.id == state.front } }.coerceAtLeast(0))
            }
            if (shown.isEmpty()) {
                Text(if (grouped) "No groups yet" else "No tabs found", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.align(Alignment.CenterHorizontally).padding(24.dp))
            }
            var bounds by remember { mutableStateOf(Rect.Zero) }
            ScrollsWhileDragging(dragging, grid, { bounds }, mixes)
            LazyVerticalGrid(GridCells.Adaptive(150.dp), Modifier.weight(1f).fillMaxWidth().onGloballyPositioned { bounds = it.boundsInRoot() }, grid, PaddingValues(horizontal = SCREEN_EDGE, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                items(shown, key = { it.key }) { card ->
                    val ids = card.tabs.map { it.id }
                    val chosen = if (picking) picked.containsAll(ids) else null
                    fun leave() = when {
                        card.set == null -> browser.close(ids)
                        card.open -> browser.closeSet(card.set.id)
                        else -> browser.deleteSet(card.set.id)
                    }
                    fun enter() {
                        val chosenSet = card.set ?: return browser.show(ids.single())
                        if (!card.open) browser.openSet(chosenSet.id)
                        opened = chosenSet.id
                    }
                    val takes = Modifier.takesCard(dragging, card.key, moves, mixes, onHeld = { if (card.open) pick(card) }) { land(card, it) }
                    SlideAway(enabled = !picking, onAway = ::leave, Modifier.animateItem().dragged(dragging, card.key, MaterialTheme.colorScheme.primary)) {
                        CardOf(card, inFront = state.front in ids, chosen, icons, takes, onOpen = { if (picking) pick(card) else enter() },
                            onHold = { if (card.open) pick(card) }, onClose = ::leave) { close ->
                            SetMenu(card, browser, close) { naming = card.set?.let { SetNaming(it) } }
                        }
                    }
                }
            }
            if (set != null && dragging.key != null) WaysOut(dragging, state.sets.values.filter { other -> other.id != set.id && state.shown.any { it.set == other.id } }, state)
            // Incognito needs a newer WebView on some phones; the pages' own messages wait for their page.
            val update = page.notice?.takeIf { it.action == PageAction.UPDATE }
            if (update != null) NoticeStrip(update, browser) else UndoStrip(state, browser)
        }
    }
    naming?.let { asked ->
        SetDialog(asked.set, isNew = asked.set.id == 0, onDismiss = { naming = null }) { name, color ->
            if (asked.tabs.isEmpty()) browser.changeSet(asked.set.id, name, color) else browser.putTogether(asked.tabs, name, color)
            naming = null
            leavePicking()
        }
    }
}

/** What the group dialog is open for: a group's name and color, and the [tabs] to put in it. */
private data class SetNaming(val set: TabSet, val tabs: Set<Int> = emptySet())

/** What the list shows: Normal's tabs, Incognito's, or the groups of Normal's. */
private enum class Listing { NORMAL, INCOGNITO, GROUPS }

@Composable
private fun RowScope.ModeBar(state: TabsState, browser: BrowserViewModel, grouped: Boolean, onGrouped: (Boolean) -> Unit, onSelect: () -> Unit) {
    NewTabButton(browser::openTab)
    Spacer(Modifier.weight(1f))
    val open = state.normal.size
    // The groups listed there are Normal's; Incognito's stay among its tabs.
    val groups = state.normal.mapNotNullTo(mutableSetOf()) { tab -> tab.set.takeIf { it in state.sets } }.size + state.shelf.size
    val listing = if (state.private) Listing.INCOGNITO else if (grouped) Listing.GROUPS else Listing.NORMAL
    SegmentedPill(listOf(Listing.NORMAL to "Tabs ($open)", Listing.INCOGNITO to "Incognito (${state.incognito.size})", Listing.GROUPS to "Groups ($groups)"),
        listing, {
            browser.setPrivate(it == Listing.INCOGNITO)
            onGrouped(it == Listing.GROUPS)
        }, Modifier.width(174.dp), onGlass = true) {
        when (it) {
            Listing.NORMAL -> TabCount(open)
            Listing.INCOGNITO -> Icon(Icons.Outlined.VisibilityOff, contentDescription = null, modifier = Modifier.size(22.dp))
            Listing.GROUPS -> Icon(GroupsIcon, contentDescription = null, modifier = Modifier.size(22.dp))
        }
    }
    Spacer(Modifier.weight(1f))
    Menu { close ->
        MenuItem("Select tabs", close, icon = Icons.Outlined.CheckCircle, onClick = onSelect)
        if (state.reopens > 0) {
            MenuItem(if (state.reopens == 1) "Reopen closed tab" else "Reopen ${state.reopens} closed tabs", close, icon = Icons.Outlined.Restore) { browser.reopen() }
        }
        MenuItem("Close all", close, danger = true, icon = Icons.Outlined.DeleteSweep, onClick = browser::closeAll)
    }
}

@Composable
private fun RowScope.SetBar(set: TabSet, tabs: Int, onBack: () -> Unit, onNew: () -> Unit, menu: @Composable ColumnScope.(close: () -> Unit) -> Unit) {
    IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Outlined.ArrowBack, contentDescription = "Back to all tabs") }
    SetDot(set, 14.dp)
    Text(set.label(tabs), style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis,
        modifier = Modifier.weight(1f).padding(horizontal = 6.dp).semantics { heading() })
    NewTabButton(onNew)
    Menu(items = menu)
}

private const val OUT = "out"
private fun into(set: Int) = "into $set"

/** While a tab of a group is dragged: a place to take it out of the group, and one for each other group. */
@Composable
private fun WaysOut(dragging: TabDragging, others: List<TabSet>, state: TabsState) {
    val row = Modifier.fillMaxWidth()
    Row((if (others.isEmpty()) row else row.horizontalScroll(rememberScrollState())).padding(horizontal = SCREEN_EDGE, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        // Easy to hit: as wide as there is room for.
        DropPill(dragging, OUT, "Take out", null, if (others.isEmpty()) Modifier.weight(1f) else Modifier.widthIn(min = 160.dp))
        others.forEach { other -> DropPill(dragging, into(other.id), other.label(state.shown.count { it.set == other.id }), other) }
    }
}

@Composable
private fun DropPill(dragging: TabDragging, key: String, label: String, set: TabSet?, modifier: Modifier = Modifier) {
    val scheme = MaterialTheme.colorScheme
    val over = dragging.landing?.key == key
    Row(modifier.landingPlace(dragging, key, button = true).height(56.dp).clip(GfgShapes.pill).background(if (over) scheme.primary else scheme.surfaceContainerHighest)
        .padding(horizontal = 20.dp), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally), verticalAlignment = Alignment.CenterVertically) {
        if (set != null) SetDot(set, 12.dp)
        Text(label, color = if (over) scheme.onPrimary else scheme.onSurface, style = MaterialTheme.typography.labelLarge, maxLines = 1)
    }
}

/** What can be done with a group. */
@Composable
private fun SetMenu(card: TabCard, browser: BrowserViewModel, close: () -> Unit, onRename: () -> Unit) {
    val set = card.set ?: return
    if (card.open) MenuItem("Close", close, icon = Icons.Outlined.Close) { browser.closeSet(set.id) }
    MenuItem("Rename", close, icon = Icons.Outlined.Edit, onClick = onRename)
    if (card.open) MenuItem("Ungroup", close, icon = Icons.Outlined.GridView) { browser.takeOut(card.tabs.map { it.id }) }
    // Incognito's groups aren't kept when they close, so that is all there is to it.
    if (!card.tabs.first().private) MenuItem("Delete", close, danger = true, icon = Icons.Outlined.Delete) { browser.deleteSet(set.id) }
}

@Composable
private fun RowScope.PickingBar(count: Int, inSet: Boolean, onLeave: () -> Unit, onGroup: () -> Unit, onTakeOut: () -> Unit, onClose: () -> Unit) {
    IconButton(onClick = onLeave) { Icon(Icons.Outlined.Close, contentDescription = "Stop selecting") }
    Text("$count selected", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f).semantics { liveRegion = LiveRegionMode.Polite })
    IconButton(onClick = onClose, enabled = count > 0) { Icon(Icons.Outlined.Delete, contentDescription = "Close selected") }
    if (inSet) PillButton("Ungroup", onTakeOut, enabled = count > 0) else PillButton("Group", onGroup, enabled = count > 0)
}

@Composable
private fun Menu(tint: Color = LocalContentColor.current, items: @Composable ColumnScope.(close: () -> Unit) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        IconButton(onClick = { open = true }) { Icon(Icons.Outlined.MoreVert, contentDescription = "More options", tint = tint) }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) { items { open = false } }
    }
}

/** Lets its content be slid sideways, off the screen, which [onAway] answers; let go sooner, it slides back. */
@Composable
private fun SlideAway(enabled: Boolean, onAway: () -> Unit, modifier: Modifier, content: @Composable () -> Unit) {
    val shift = remember { Animatable(0f) }
    var width by remember { mutableIntStateOf(1) }
    val scope = rememberCoroutineScope()
    val flung = with(LocalDensity.current) { 700.dp.toPx() }
    val sliding = rememberDraggableState { by -> scope.launch { shift.snapTo(shift.value + by) } }
    Box(modifier.zIndex(if (shift.value != 0f) 1f else 0f).onSizeChanged { width = it.width }
        .graphicsLayer {
            translationX = shift.value
            alpha = 1f - (abs(shift.value) / width).coerceAtMost(1f) * 0.8f
        }
        .draggable(sliding, Orientation.Horizontal, enabled, onDragStopped = { speed ->
            val thrown = abs(speed) > flung && speed * shift.value > 0
            if (thrown || abs(shift.value) > width * 0.45f) {
                shift.animateTo(if (shift.value > 0) width * 1.3f else width * -1.3f, tween(140))
                onAway()
            } else {
                shift.animateTo(0f, spring(stiffness = Spring.StiffnessMediumLow))
            }
        })) { content() }
}

@Composable
private fun NewTabButton(onClick: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    IconButton(onClick = onClick, Modifier.padding(start = 6.dp).size(44.dp), shape = GfgShapes.field,
        colors = IconButtonDefaults.iconButtonColors(containerColor = scheme.primary, contentColor = scheme.onPrimary)) {
        Icon(Icons.Outlined.Add, contentDescription = "New tab")
    }
}

/** Whether the tab is one of those looked for: each word is in its title or its address. */
private fun TabState.matches(words: String): Boolean = words.trim().split(' ').all { name.contains(it, ignoreCase = true) || address.contains(it, ignoreCase = true) }

/**
 * One card: a tab's, or a group's with small pictures of its first tabs, in a frame that is lit for the tab in
 * front. [chosen] is null unless tabs are being selected.
 */
@Composable
private fun CardOf(card: TabCard, inFront: Boolean, chosen: Boolean?, icons: Map<String, File>, takes: Modifier, onOpen: () -> Unit, onHold: () -> Unit,
                   onClose: () -> Unit, menu: @Composable ColumnScope.(close: () -> Unit) -> Unit) {
    val scheme = MaterialTheme.colorScheme
    val set = card.set
    val first = card.tabs.first()
    val name = set?.label(card.tabs.size) ?: first.name
    val lit = chosen ?: inFront
    val ink = if (lit) scheme.onPrimary else scheme.onSurface
    TintedCard(Modifier.fillMaxWidth().semantics {
        selected = lit
        onLongClick("Select") { onHold(); true }
    }, onClick = onOpen, onClickLabel = if (chosen == null) "Open" else "Select", color = if (lit) scheme.primary else scheme.surfaceContainerHigh) { Column(takes) {
        Row(Modifier.height(44.dp).padding(start = 12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            when {
                set != null -> SetDot(set, 14.dp)
                first.blank -> Icon(HomeIcon, contentDescription = null, tint = ink, modifier = Modifier.size(18.dp))
                else -> SiteIcon(first.name, icons[SpeedDials.siteOf(first.address)], Modifier.size(18.dp))
            }
            Text(name, color = ink, style = MaterialTheme.typography.labelLarge, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            if (chosen == null && set != null) {
                Menu(ink, menu)
            } else if (chosen == null) {
                IconButton(onClick = onClose) { Icon(Icons.Outlined.Close, contentDescription = "Close $name", tint = ink, modifier = Modifier.size(18.dp)) }
            } else {
                Icon(if (chosen) Icons.Filled.CheckCircle else Icons.Outlined.Circle, contentDescription = null, tint = ink, modifier = Modifier.padding(12.dp).size(20.dp))
            }
        }
        val inside = Modifier.padding(start = 5.dp, end = 5.dp, bottom = 5.dp).fillMaxWidth().aspectRatio(0.92f).clip(RoundedCornerShape(19.dp))
            .background(scheme.surfaceContainerLow)
        if (set == null) {
            Picture(first, icons, inside, 44.dp)
        } else {
            Column(inside.padding(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                for (row in 0..1) {
                    Row(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        for (place in row * 2..row * 2 + 1) SmallPicture(card.tabs, place, icons, Modifier.weight(1f).fillMaxHeight())
                    }
                }
            }
        }
    } }
}

/** One of a group card's four places: a tab's picture, or how many more there are. */
@Composable
private fun SmallPicture(tabs: List<TabState>, place: Int, icons: Map<String, File>, modifier: Modifier) {
    val tile = modifier.clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.surfaceContainerHighest)
    val tab = tabs.getOrNull(place)
    when {
        place == 3 && tabs.size > 4 -> Box(tile, contentAlignment = Alignment.Center) { Text("+${tabs.size - 3}", style = MaterialTheme.typography.titleSmall) }
        tab != null -> Box(tile) {
            Picture(tab, icons, Modifier.fillMaxSize(), 26.dp)
            if (tab.picture != null) {
                SiteIcon(tab.name, icons[SpeedDials.siteOf(tab.address)], Modifier.padding(5.dp).clip(RoundedCornerShape(7.dp))
                    .background(MaterialTheme.colorScheme.surface).padding(3.dp).size(14.dp))
            }
        }
        else -> Box(modifier)
    }
}

@Composable
private fun Picture(tab: TabState, icons: Map<String, File>, modifier: Modifier, iconSize: Dp) {
    Box(modifier, contentAlignment = Alignment.Center) {
        val picture = tab.picture
        if (picture != null) {
            Image(remember(picture) { picture.asImageBitmap() }, contentDescription = null, contentScale = ContentScale.Crop, alignment = Alignment.TopCenter,
                modifier = Modifier.fillMaxSize())
        } else if (tab.blank) {
            Icon(HomeIcon, contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(iconSize))
        } else {
            SiteIcon(tab.name, icons[SpeedDials.siteOf(tab.address)], Modifier.size(iconSize))
        }
    }
}

private val SET_COLORS = listOf("Pink" to Color(0xFFE8629A), "Violet" to Color(0xFF9B7BEA), "Blue" to Color(0xFF4F9CF0), "Green" to Color(0xFF45B483),
    "Amber" to Color(0xFFE6A33A), "Red" to Color(0xFFE5645C)).also { check(it.size == TabSet.COLORS) }

@Composable
private fun SetDot(set: TabSet, size: Dp) = Box(Modifier.size(size).background(SET_COLORS[set.color.coerceIn(SET_COLORS.indices)].second, CircleShape))

/** Asks for a group's name and color. */
@Composable
private fun SetDialog(set: TabSet, isNew: Boolean, onDismiss: () -> Unit, onSave: (String, Int) -> Unit) {
    var name by rememberSaveable { mutableStateOf(set.name) }
    var color by rememberSaveable { mutableIntStateOf(set.color) }
    GlassDialog(onDismiss = onDismiss, title = if (isNew) "New group" else "Edit group", text = {
        Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
            GfgTextField(name, { name = it }, "Name", keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { onSave(name, color) }))
            Row(Modifier.fillMaxWidth().selectableGroup(), horizontalArrangement = Arrangement.SpaceBetween) {
                SET_COLORS.forEachIndexed { place, (label, shade) ->
                    Box(Modifier.size(40.dp).clip(CircleShape).selectable(place == color, role = Role.RadioButton) { color = place }
                        .semantics { contentDescription = label }, contentAlignment = Alignment.Center) {
                        Box(Modifier.size(30.dp).background(shade, CircleShape), contentAlignment = Alignment.Center) {
                            if (place == color) Icon(Icons.Outlined.Check, contentDescription = null, tint = Color.White, modifier = Modifier.size(18.dp))
                        }
                    }
                }
            }
        }
    }) {
        PillButton("Cancel", onDismiss, kind = PillKind.Ghost)
        PillButton(if (isNew) "Group" else "Save", { onSave(name, color) })
    }
}

/** Opens the list of tabs; it shows how many there are. */
@Composable
fun TabsButton(count: Int, onClick: () -> Unit) {
    IconButton(onClick = onClick) { TabCount(count, Modifier.clearAndSetSemantics { contentDescription = "Tabs ($count)" }) }
}

@Composable
private fun TabCount(count: Int, modifier: Modifier = Modifier) {
    Box(modifier.size(22.dp).border(BorderStroke(2.dp, LocalContentColor.current), RoundedCornerShape(6.dp)), contentAlignment = Alignment.Center) {
        Text(if (count > 99) "99" else "$count", style = MaterialTheme.typography.labelSmall, maxLines = 1)
    }
}
