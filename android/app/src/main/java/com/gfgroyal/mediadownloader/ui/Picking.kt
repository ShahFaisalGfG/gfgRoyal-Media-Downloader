package com.gfgroyal.mediadownloader.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.GfgIcons

/** The rows of a list picked to act on together. Holding one starts it, and it ends when none is left. */
class Picked<T> {
    var keys by mutableStateOf(emptySet<T>())
        private set
    val any: Boolean get() = keys.isNotEmpty()

    fun toggle(key: T) {
        keys = if (key in keys) keys - key else keys + key
    }

    fun all(of: Collection<T>) {
        keys = of.toSet()
    }

    /** Rows that have left the list aren't picked any more. */
    fun keep(of: Collection<T>) {
        if (any && !of.containsAll(keys)) keys = keys intersect of.toSet()
    }

    fun clear() {
        keys = emptySet()
    }

    /** Whether [key] is picked; null while nothing is. */
    fun mark(key: T): Boolean? = if (any) key in keys else null
}

/** The picked rows of a list that shows [shown]; Back lets them go. */
@Composable
fun <T> rememberPicked(shown: List<T>): Picked<T> {
    val picked = remember { Picked<T>() }
    LaunchedEffect(shown) { picked.keep(shown) }
    BackHandler(picked.any, picked::clear)
    return picked
}

/** Over the top of a list while rows are picked: how many, all of [shown], [actions], and a [menu] of what can be done with them. */
@Composable
fun <T> PickedBar(picked: Picked<T>, shown: List<T>, modifier: Modifier = Modifier, actions: @Composable () -> Unit = {},
                  menu: (@Composable ColumnScope.(close: () -> Unit) -> Unit)? = null) {
    if (!picked.any) return
    Surface(modifier.fillMaxWidth(), RoundedCornerShape(bottomStart = 24.dp, bottomEnd = 24.dp), MaterialTheme.colorScheme.surfaceContainerHighest, shadowElevation = 6.dp) {
        Row(Modifier.statusBarsPadding().height(68.dp).padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = picked::clear) { Icon(Icons.Rounded.Close, contentDescription = "Stop selecting") }
            Text("${picked.keys.size} selected", style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.weight(1f).padding(start = 4.dp).semantics { liveRegion = LiveRegionMode.Polite })
            if (picked.keys.size < shown.size) {
                IconButton(onClick = { picked.all(shown) }) { Icon(GfgIcons.SelectAll, contentDescription = "Select all") }
            }
            actions()
            if (menu != null) MoreMenu(items = menu)
        }
    }
}

/** Three dots that open a menu of [items]. */
@Composable
fun MoreMenu(label: String = "More options", tint: Color = LocalContentColor.current, items: @Composable ColumnScope.(close: () -> Unit) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        IconButton(onClick = { open = true }) { Icon(Icons.Rounded.MoreVert, contentDescription = label, tint = tint) }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) { items { open = false } }
    }
}

/** Whether a row is picked, in the place of its menu while rows are. */
@Composable
fun PickMark(chosen: Boolean, modifier: Modifier = Modifier, tint: Color = if (chosen) MaterialTheme.colorScheme.primary else LocalContentColor.current) =
    Icon(if (chosen) Icons.Rounded.CheckCircle else CircleIcon, contentDescription = null, tint = tint, modifier = modifier.padding(8.dp).size(24.dp))
