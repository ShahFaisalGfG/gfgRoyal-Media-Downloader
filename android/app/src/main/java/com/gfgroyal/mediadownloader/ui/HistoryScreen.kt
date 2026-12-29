package com.gfgroyal.mediadownloader.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.DeleteSweep
import androidx.compose.material.icons.rounded.Search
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
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.ArtworkBackdrop
import com.gfgroyal.kit.EmptyState
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.Illustration
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.mediadownloader.browser.SpeedDials
import com.gfgroyal.mediadownloader.core.shownAddress
import com.gfgroyal.mediadownloader.data.WebVisit
import com.gfgroyal.mediadownloader.data.matching
import java.io.File
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

/**
 * The pages opened in Normal, by day. A tap opens one in a tab of its own; holding pages picks them, to open together,
 * as a group or not, or to remove.
 */
@Composable
fun HistoryScreen(browser: BrowserViewModel, onOpened: () -> Unit, onClose: () -> Unit) {
    val all by browser.history.collectAsStateWithLifecycle()
    val icons by browser.icons.collectAsStateWithLifecycle()
    val focus = LocalFocusManager.current
    var wanted by rememberSaveable { mutableStateOf("") }
    var clearing by remember { mutableStateOf(false) }
    val pages = remember(all, wanted) { all.orEmpty().let { if (wanted.isBlank()) it else it.matching(wanted, it.size) } }
    val days = remember(pages) { pages.groupBy { dayOf(it.updated) } }
    BackHandler(onBack = onClose)
    BackHandler(wanted.isNotEmpty()) { wanted = "" }
    val addresses = remember(pages) { pages.map { it.address } }
    val picked = rememberPicked(addresses)
    fun chosen() = pages.filter { it.address in picked.keys }
    fun open(some: List<WebVisit>, together: Boolean = false) {
        picked.clear()
        browser.openPages(some, together)
        onOpened()
    }

    ArtworkBackdrop(null, Modifier.fillMaxSize().pointerInput(Unit) { detectTapGestures { } }) {
        Column(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal))) {
            if (picked.any) {
                PickedBar(picked, addresses, actions = {
                    IconButton(onClick = { browser.forget(chosen()); picked.clear() }) { Icon(GfgIcons.Delete, contentDescription = "Remove from history") }
                })
            } else {
                Row(Modifier.statusBarsPadding().fillMaxWidth().heightIn(min = 60.dp).padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = onClose) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = "Back") }
                    Text("History", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f).padding(start = 4.dp).semantics { heading() })
                    IconButton(onClick = { clearing = true }, enabled = !all.isNullOrEmpty()) { Icon(Icons.Rounded.DeleteSweep, contentDescription = "Clear history") }
                }
            }
            SearchField(wanted, { wanted = it }, "Search your history", Icons.Rounded.Search, Icons.Rounded.Close, "Clear", { wanted = "" },
                Modifier.fillMaxWidth().padding(horizontal = SCREEN_EDGE, vertical = 6.dp), whenEmpty = {}, onEnter = focus::clearFocus, height = 46.dp)
            val foot = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding()
            LazyColumn(Modifier.weight(1f), contentPadding = PaddingValues(start = SCREEN_EDGE, end = SCREEN_EDGE, bottom = if (picked.any) 8.dp else foot + 16.dp)) {
                // Nothing is said until the history has been read.
                if (pages.isEmpty() && all != null) {
                    item(key = "empty") {
                        if (wanted.isBlank()) EmptyState(Illustration.Browser, "No history yet", "Pages you open appear here")
                        else EmptyState(Illustration.Search, "No results", "Try another search")
                    }
                }
                days.forEach { (day, some) ->
                    item(key = "day $day") {
                        Text(nameOf(day), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.padding(start = 12.dp, top = 14.dp, bottom = 4.dp).semantics { heading() })
                    }
                    items(some, key = { it.address }) { page ->
                        PageRow(page, icons[SpeedDials.siteOf(page.address)], picked.mark(page.address), onOpen = { open(listOf(page)) },
                            onPick = { picked.toggle(page.address) }, onRemove = { browser.forget(listOf(page)) }, Modifier.animateItem())
                    }
                }
            }
            if (picked.any) {
                val count = picked.keys.size
                Row(Modifier.navigationBarsPadding().fillMaxWidth().padding(horizontal = SCREEN_EDGE, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (count > 1) PillButton("Open as group", { open(chosen(), together = true) }, Modifier.weight(1f), kind = PillKind.Tonal)
                    PillButton(if (count == 1) "Open" else "Open $count", { open(chosen()) }, Modifier.weight(1f))
                }
            }
        }
    }
    if (clearing) {
        GlassDialog(onDismiss = { clearing = false }, title = "Clear history?", text = {
            Text("You stay signed in, and your open tabs stay.", style = MaterialTheme.typography.bodyMedium)
        }) {
            PillButton("Cancel", { clearing = false }, kind = PillKind.Ghost)
            PillButton("Clear", { clearing = false; browser.clearHistory() }, kind = PillKind.Danger)
        }
    }
}

@Composable
private fun PageRow(page: WebVisit, icon: File?, chosen: Boolean?, onOpen: () -> Unit, onPick: () -> Unit, onRemove: () -> Unit, modifier: Modifier) {
    val scheme = MaterialTheme.colorScheme
    val haptics = LocalHapticFeedback.current
    val title = page.title.ifEmpty { shownAddress(page.address) }
    Row(modifier.fillMaxWidth().clip(GfgShapes.field).background(if (chosen == true) scheme.primaryContainer else scheme.surface.copy(alpha = 0f))
        .semantics { if (chosen != null) selected = chosen }
        .combinedClickable(onClickLabel = if (chosen == null) "Open" else "Select", onLongClickLabel = "Select",
            onLongClick = { haptics.performHapticFeedback(HapticFeedbackType.LongPress); onPick() }, onClick = if (chosen == null) onOpen else onPick)
        .heightIn(min = 60.dp).padding(start = 12.dp),
        horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
        SiteIcon(title, icon, Modifier.size(28.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(shownAddress(page.address), style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis, color = scheme.onSurfaceVariant)
        }
        Box(Modifier.size(48.dp), contentAlignment = Alignment.Center) {
            if (chosen != null) PickMark(chosen) else IconButton(onClick = onRemove) {
                Icon(Icons.Rounded.Close, contentDescription = "Remove $title", tint = scheme.onSurfaceVariant, modifier = Modifier.size(18.dp))
            }
        }
    }
}

private fun dayOf(time: Long): LocalDate = Instant.ofEpochMilli(time).atZone(ZoneId.systemDefault()).toLocalDate()

private fun nameOf(day: LocalDate): String = when (day) {
    LocalDate.now() -> "Today"
    LocalDate.now().minusDays(1) -> "Yesterday"
    else -> day.format(DateTimeFormatter.ofLocalizedDate(FormatStyle.FULL))
}
