package com.gfgroyal.mediadownloader.ui

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.BatteryChargingFull
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.gfgroyal.kit.GfgSwitch
import com.gfgroyal.kit.SettingsRow
import com.gfgroyal.kit.openBatterySettings
import com.gfgroyal.kit.runsFreely

/** Settings' switch for Android's battery optimization, which can stop downloads once the screen is off. */
@Composable
fun BackgroundRow() {
    val context = LocalContext.current
    var allowed by remember { mutableStateOf(runsFreely(context)) }
    // Read again on the way back from Android's question or list.
    LifecycleResumeEffect(Unit) {
        allowed = runsFreely(context)
        onPauseOrDispose { }
    }
    SettingsRow("Background downloads", icon = Icons.Outlined.BatteryChargingFull, divider = true, toggled = allowed,
        subtitle = if (allowed) null else "Limited by battery saving",
        onClick = { openBatterySettings(context, allowed) }) {
        GfgSwitch(allowed, onCheckedChange = null)
    }
}
