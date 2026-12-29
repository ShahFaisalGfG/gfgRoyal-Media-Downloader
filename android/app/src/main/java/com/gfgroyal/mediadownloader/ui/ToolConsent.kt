package com.gfgroyal.mediadownloader.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind

/**
 * F-Droid's build (gfgmd.fdroid in app/build.gradle.kts) asks before it fetches yt-dlp: the copy in the app was
 * checked by F-Droid, a newer one from yt-dlp's own releases wasn't. Both answers look the same, as F-Droid's
 * inclusion policy wants. [everyDay] asks for the daily update, else for this one.
 */
@Composable
fun ToolConsentDialog(everyDay: Boolean, onAnswer: (Boolean) -> Unit) {
    GlassDialog(onDismiss = { onAnswer(false) }, title = if (everyDay) "Keep yt-dlp up to date?" else "Update yt-dlp?", text = {
        Text(
            "yt-dlp is the program that reads links. Sites change often, and an old copy stops working with some of them. " +
                (if (everyDay) "The app can look for a newer copy once a day" else "The app can get the newest copy now") +
                ", from yt-dlp's releases on GitHub. F-Droid doesn't check that copy; the app compares it with yt-dlp's published checksum." +
                if (everyDay) " You can change this in Settings > Download tools." else "",
            style = MaterialTheme.typography.bodyMedium,
        )
    }) {
        PillButton("Not now", { onAnswer(false) }, kind = PillKind.Tonal)
        PillButton("Allow", { onAnswer(true) }, kind = PillKind.Tonal)
    }
}
