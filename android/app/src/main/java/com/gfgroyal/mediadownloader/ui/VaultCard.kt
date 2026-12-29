package com.gfgroyal.mediadownloader.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.TintedCard

/**
 * A vault's downloads as one card. Locked, a tap has gfgLock ask for the vault's password or fingerprint ([onOpen]);
 * opened, the downloads are listed under it until it is hidden.
 */
@Composable
fun VaultCard(vault: VaultRow, model: MainViewModel, onOpen: () -> Unit, modifier: Modifier) {
    var menu by remember { mutableStateOf(false) }
    var removing by remember { mutableStateOf(false) }
    val hide = { model.hideVault(vault.id) }
    val scheme = MaterialTheme.colorScheme
    TintedCard(modifier.fillMaxWidth(), onClick = if (vault.open) null else onOpen, onClickLabel = "Show downloads",
        onLongClick = { menu = true }) {
        Box {
            Row(Modifier.padding(start = 14.dp, top = 12.dp, end = 4.dp, bottom = 18.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
                Box(Modifier.size(48.dp).clip(GfgShapes.field).background(scheme.primary.copy(alpha = 0.14f)), Alignment.Center) {
                    Icon(if (vault.open) GfgIcons.LockOpen else GfgIcons.Lock, contentDescription = if (vault.open) null else "Locked", tint = scheme.primary)
                }
                Column(Modifier.weight(1f)) {
                    Text(vault.name, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(vault.headline, style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant)
                    if (vault.figures.isNotEmpty()) {
                        Text(vault.figures, style = MaterialTheme.typography.bodySmall, color = if (vault.troubled > 0) scheme.error else scheme.onSurfaceVariant)
                    }
                }
                Row {
                    if (vault.canPause) CardButton(Icons.Rounded.Pause, "Pause all") { model.pauseVault(vault.id) }
                    else if (vault.canResume) CardButton(Icons.Rounded.PlayArrow, "Resume all") { model.resumeVault(vault.id) }
                    if (vault.open) CardButton(GfgIcons.Hidden, "Hide", hide)
                    Box {
                        CardButton(Icons.Rounded.MoreVert, "More options for ${vault.name}") { menu = true }
                        DropdownMenu(menu, { menu = false }) {
                            val close = { menu = false }
                            if (vault.open) MenuItem("Hide", close, onClick = hide) else MenuItem("Show downloads", close, onClick = onOpen)
                            if (vault.canPause) MenuItem("Pause all", close) { model.pauseVault(vault.id) }
                            if (vault.canResume) MenuItem("Resume all", close) { model.resumeVault(vault.id) }
                            MenuItem("Remove all", close, danger = true) { removing = true }
                        }
                    }
                }
            }
            CardProgress(vault.fraction.toFloat(), running = vault.canPause, Modifier.align(Alignment.BottomCenter))
        }
    }
    if (removing) {
        GlassDialog(
            onDismiss = { removing = false },
            title = "Remove these downloads?",
            text = { Text("Downloads for ${vault.name} stop and leave the list. Files already in the vault stay there.", style = MaterialTheme.typography.bodyMedium) },
        ) {
            PillButton("Keep", { removing = false }, kind = PillKind.Ghost)
            PillButton("Remove", { removing = false; model.removeVault(vault.id) }, kind = PillKind.Danger)
        }
    }
}

@Composable
private fun CardButton(icon: ImageVector, label: String, onClick: () -> Unit) {
    IconButton(onClick, Modifier.size(40.dp)) { Icon(icon, contentDescription = label) }
}
