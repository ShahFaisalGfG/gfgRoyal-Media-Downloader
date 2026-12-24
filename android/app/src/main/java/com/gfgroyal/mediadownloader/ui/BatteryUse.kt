package com.gfgroyal.mediadownloader.ui

import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.PowerManager
import android.provider.Settings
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

/**
 * Settings' switch for Android's battery optimization, which can stop downloads once the screen is off.
 * Turning it on asks Android, which asks the owner; turning it off opens Android's list, as only the
 * owner may put an app back.
 */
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

private fun runsFreely(context: Context): Boolean =
    context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName)

@SuppressLint("BatteryLife") // a download manager: long downloads are what it is for
private fun openBatterySettings(context: Context, allowed: Boolean) {
    val list = Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
    val ask = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${context.packageName}"))
    val app = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}"))
    // Some phones leave a page out; the app's own page in Android's settings is always there.
    for (intent in listOf(if (allowed) list else ask, app)) {
        try {
            return context.startActivity(intent)
        } catch (error: ActivityNotFoundException) {
            continue
        } catch (error: SecurityException) {
            continue
        }
    }
}
