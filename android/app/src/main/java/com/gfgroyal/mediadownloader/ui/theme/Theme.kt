package com.gfgroyal.mediadownloader.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.Brand
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.mediadownloader.BuildConfig
import com.gfgroyal.mediadownloader.app

/**
 * The kit's gfgRoyal Aurora look in Media Downloader's rose (the desktop app's accent, #be123c light and
 * #fb7185 dark), light or dark as Settings > Theme says or as the phone is set ("system"). Debug builds
 * can force the simple effects every older or slower phone gets.
 */
@Composable
fun MediaDownloaderTheme(content: @Composable () -> Unit) {
    val prefs by LocalContext.current.app.settings.flow.collectAsStateWithLifecycle()
    val dark = when (prefs.theme) {
        "light" -> false
        "dark" -> true
        else -> isSystemInDarkTheme()
    }
    GfgTheme(brand = Brand.Rose, dark = dark, forceSimple = BuildConfig.DEBUG && prefs.forceSimpleEffects, content = content)
}
