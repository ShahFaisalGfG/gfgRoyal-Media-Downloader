package com.gfgroyal.mediadownloader.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.BugReport
import androidx.compose.material.icons.outlined.Code
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.PrivacyTip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.AboutLink
import com.gfgroyal.kit.AboutPage
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.mediadownloader.BuildConfig
import com.gfgroyal.mediadownloader.engine.AppUpdates.Companion.REPO_URL

/** Settings > About: the app's version and author, its update check, and its pages on GitHub. */
@Composable
fun AboutScreen(model: MainViewModel, contentPadding: PaddingValues, onBack: () -> Unit) {
    val context = LocalContext.current
    AboutPage(
        title = "About",
        name = "gfgRoyal Media Downloader",
        version = "Version ${BuildConfig.VERSION_NAME}",
        author = "Shah Faisal",
        links = listOf(
            AboutLink(Icons.Outlined.PrivacyTip, "Privacy policy") { context.browse("$REPO_URL/blob/main/PRIVACY.md") },
            // The Android app's own list: it includes software the desktop app doesn't, under the GPL.
            AboutLink(Icons.Outlined.Description, "Licences", "GPL-3.0") { context.browse("$REPO_URL/blob/main/android/THIRD_PARTY_NOTICES.md") },
            AboutLink(Icons.Outlined.BugReport, "Report a problem") { context.browse("$REPO_URL/issues/new") },
            AboutLink(Icons.Outlined.Code, "Source code") { context.browse(REPO_URL) },
        ),
        back = Icons.AutoMirrored.Outlined.ArrowBack,
        backLabel = "Back",
        onBack = onBack,
        contentPadding = contentPadding,
    ) { UpdateControls(model) }
}

/** The update check's button, whatever step it is on, and how the last check ended. */
@Composable
private fun UpdateControls(model: MainViewModel) {
    val update by model.appUpdateState.collectAsStateWithLifecycle()
    val context = LocalContext.current
    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        when (val state = update) {
            is AppUpdateState.Available -> if (state.found.file != null) {
                PillButton("Get ${state.found.release.version}", model::downloadUpdate)
            } else {
                PillButton("View ${state.found.release.version}", { context.browse(state.found.pageUrl) })
            }
            is AppUpdateState.Downloading -> PillButton("${percentOf(state.fraction.toDouble())}%", {}, kind = PillKind.Tonal, enabled = false)
            is AppUpdateState.Ready -> PillButton("Install", { model.installUpdate()?.let(context::startActivity) })
            else -> PillButton(if (state is AppUpdateState.Checking) "Checking" else "Check for updates", { model.checkAppUpdate() },
                kind = PillKind.Tonal, enabled = state !is AppUpdateState.Checking)
        }
        val note = when (val state = update) {
            AppUpdateState.UpToDate -> "Up to date"
            is AppUpdateState.Failed -> state.reason
            else -> ""
        }
        if (note.isNotEmpty()) {
            Text(note, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
        }
    }
}

private fun Context.browse(url: String) = startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
