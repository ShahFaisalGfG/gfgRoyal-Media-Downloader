package com.gfgroyal.mediadownloader.ui

import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AccountCircle
import androidx.compose.material.icons.outlined.Audiotrack
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.Translate
import androidx.compose.material.icons.outlined.ClosedCaption
import androidx.compose.material.icons.outlined.CloudDownload
import androidx.compose.material.icons.outlined.GraphicEq
import androidx.compose.material.icons.outlined.HighQuality
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Lyrics
import androidx.compose.material.icons.outlined.Movie
import androidx.compose.material.icons.outlined.MusicNote
import androidx.compose.material.icons.outlined.NewReleases
import androidx.compose.material.icons.outlined.Public
import androidx.compose.material.icons.outlined.Sell
import androidx.compose.material.icons.outlined.Update
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.GfgSwitch
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.SegmentedPill
import com.gfgroyal.kit.SettingsRow
import com.gfgroyal.kit.SettingsSection
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.mediadownloader.BuildConfig
import com.gfgroyal.mediadownloader.core.FormatDefaults
import com.gfgroyal.mediadownloader.core.LANGUAGE_ORIGINAL
import com.gfgroyal.mediadownloader.core.LANGUAGE_PHONE
import com.gfgroyal.mediadownloader.core.PLAYER_LANGUAGES
import com.gfgroyal.mediadownloader.core.SITES
import com.gfgroyal.mediadownloader.core.Site
import java.text.DateFormat
import java.util.Date

/** The Theme pill's short labels, in ThemeDefaults' order. */
private val THEMES = listOf("system" to "System", "light" to "Light", "dark" to "Dark")

/** Where and how downloads are saved, sign-ins, the vault, and the download tools, as grouped cards, and the About page. */
@Composable
fun SettingsScreen(model: MainViewModel, scrollState: ScrollState, contentPadding: PaddingValues) {
    val prefs by model.prefs.collectAsStateWithLifecycle()
    val tools by model.toolsState.collectAsStateWithLifecycle()
    val update by model.appUpdateState.collectAsStateWithLifecycle()
    var about by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(Unit) { model.refreshToolsVersion() }
    if (about) {
        BackHandler { about = false }
        AboutScreen(model, contentPadding, onBack = { about = false })
        return
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(scrollState)
            .padding(start = SCREEN_EDGE, end = SCREEN_EDGE, top = contentPadding.calculateTopPadding() + 8.dp, bottom = contentPadding.calculateBottomPadding()),
    ) {
        SettingsSection("Theme") {
            SegmentedPill(THEMES, prefs.theme, { value -> model.updatePrefs { it.copy(theme = value) } }, Modifier.fillMaxWidth().padding(10.dp))
        }

        SettingsSection("Downloads") {
            SaveFolderRow(model, remember(prefs) { model.saveFolderLabel() }, picked = prefs.saveTreeUri.isNotEmpty())
            BackgroundRow()
        }

        SettingsSection("Video") {
            Pick(Icons.Outlined.HighQuality, "Highest quality", FormatDefaults.HEIGHT_OPTIONS.map { it.second to it.first }, prefs.maxHeight) { value ->
                model.updatePrefs { it.copy(maxHeight = value) }
            }
            Pick(Icons.Outlined.Movie, "File type", FormatDefaults.CONTAINER_OPTIONS.map { it.second to it.first }, prefs.container, divider = true) { value ->
                model.updatePrefs { it.copy(container = value) }
            }
            Pick(Icons.Outlined.ClosedCaption, "Subtitles", FormatDefaults.SUBTITLE_OPTIONS.map { it.second to it.first }, prefs.subtitles, divider = true) { value ->
                model.updatePrefs { it.copy(subtitles = value) }
            }
        }

        SettingsSection("Audio") {
            Pick(Icons.Outlined.MusicNote, "Format", FormatDefaults.AUDIO_OPTIONS.map { it.second to it.first }, prefs.audioFormat) { value ->
                model.updatePrefs { it.copy(audioFormat = value) }
            }
            Pick(Icons.Outlined.GraphicEq, "Quality", FormatDefaults.AUDIO_QUALITY_OPTIONS.map { it.second to it.first }, prefs.audioQuality, divider = true) { value ->
                model.updatePrefs { it.copy(audioQuality = value) }
            }
            Toggle(Icons.Outlined.Lyrics, "Save lyrics", checked = prefs.lyrics) { on -> model.updatePrefs { it.copy(lyrics = on) } }
            if (prefs.lyrics) {
                Toggle(Icons.Outlined.Public, "Find lyrics online", "From LRCLIB", prefs.lyricsOnline) { on -> model.updatePrefs { it.copy(lyricsOnline = on) } }
            }
        }

        SettingsSection("Video player") {
            Pick(Icons.Outlined.ClosedCaption, "Subtitles", listOf("on" to "On", "off" to "Off"),
                prefs.playerSubtitles) { value -> model.updatePrefs { it.copy(playerSubtitles = value) } }
            Pick(Icons.Outlined.Translate, "Subtitle language", listOf(LANGUAGE_PHONE to "Phone language", LANGUAGE_ORIGINAL to "First available") +
                PLAYER_LANGUAGES, prefs.playerSubtitleLanguage, divider = true) { value -> model.updatePrefs { it.copy(playerSubtitleLanguage = value) } }
            Pick(Icons.Outlined.Audiotrack, "Audio language", listOf(LANGUAGE_ORIGINAL to "Original", LANGUAGE_PHONE to "Phone language") +
                PLAYER_LANGUAGES, prefs.playerAudioLanguage, divider = true) { value -> model.updatePrefs { it.copy(playerAudioLanguage = value) } }
        }

        SettingsSection("Covers and tags") {
            Toggle(Icons.Outlined.Image, "Cover art", checked = prefs.embedThumbnail,
                divider = false) { on -> model.updatePrefs { it.copy(embedThumbnail = on) } }
            Toggle(Icons.Outlined.Sell, "Title and artist tags", checked = prefs.embedMetadata) { on -> model.updatePrefs { it.copy(embedMetadata = on) } }
        }

        SignInsSection(model)
        VaultSection(model)

        SettingsSection("Download tools") {
            SettingsRow("yt-dlp", subtitle = tools.version.ifEmpty { null }, icon = Icons.Outlined.CloudDownload) {
                PillButton(if (tools.updating) "Updating" else "Update", model::updateTools, kind = PillKind.Tonal, enabled = !tools.updating)
            }
            Toggle(Icons.Outlined.Update, "Update automatically", checked = prefs.toolsAutoUpdate) { on ->
                model.updatePrefs { it.copy(toolsAutoUpdate = on) }
            }
            Pick(Icons.Outlined.NewReleases, "Release", listOf("stable" to "Stable", "nightly" to "Nightly"),
                prefs.toolsChannel, divider = true) { value -> model.updatePrefs { it.copy(toolsChannel = value, toolsTag = "") } }
        }

        if (BuildConfig.DEBUG) {
            SettingsSection("Testing") {
                Toggle(Icons.Outlined.AutoAwesome, "Force simple effects", checked = prefs.forceSimpleEffects, divider = false) { on ->
                    model.updatePrefs { it.copy(forceSimpleEffects = on) }
                }
            }
        }

        TintedCard(Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
            SettingsRow("About", icon = Icons.Outlined.Info, onClick = { about = true },
                subtitle = if (update is AppUpdateState.Available) "Update available" else null)
        }
    }
}

/**
 * Sign-ins for the sites that need them for some videos (age-restricted, members-only, private ones) or
 * that turn signed-out phones away. Sign in on the site's own page, or import a cookies.txt saved from a
 * browser; the app keeps them encrypted.
 */
@Composable
private fun SignInsSection(model: MainViewModel) {
    val signedIn by model.signIns.collectAsStateWithLifecycle()
    val context = LocalContext.current
    var importing by remember { mutableStateOf<Site?>(null) }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        val site = importing
        if (uri != null && site != null) model.importCookies(site, uri)
        importing = null
    }
    SettingsSection("Sign-ins") {
        SITES.filter { it.signsIn && !it.galleryOnly }.forEachIndexed { index, site ->
            SignInRow(site, signedIn[site.key], divider = index > 0, model, onImport = { importing = site; pick.launch(arrayOf("text/plain", "application/octet-stream", "*/*")) })
        }
    }
}

/** One site: whether it is signed in ([expiry] null when not, 0 when its end isn't known), and a menu to change that. */
@Composable
private fun SignInRow(site: Site, expiry: Long?, divider: Boolean, model: MainViewModel, onImport: () -> Unit) {
    val context = LocalContext.current
    var menu by remember { mutableStateOf(false) }
    Box {
        SettingsRow(
            site.label,
            icon = Icons.Outlined.AccountCircle,
            divider = divider,
            subtitle = when {
                expiry == null -> null
                expiry > 0 -> "Signed in until ${DateFormat.getDateInstance().format(Date(expiry * 1000))}"
                else -> "Signed in"
            },
            onClick = { menu = true },
        )
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            if (expiry != null) {
                MenuItem("Sign out", { menu = false }) { model.signOut(site) }
            } else {
                MenuItem("Sign in", { menu = false }) { context.startActivity(SignInActivity.intent(context, site)) }
                MenuItem("Import cookies file", { menu = false }, onClick = onImport)
            }
        }
    }
}

/**
 * Saving into a gfgLock vault: pair once in gfgLock (the vault's password is typed there, never here),
 * then downloads go into the vault, encrypted, instead of the phone's folders.
 */
@Composable
private fun VaultSection(model: MainViewModel) {
    val prefs by model.prefs.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val pair = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == android.app.Activity.RESULT_OK) model.paired(result.data)
    }
    SettingsSection("gfgLock vault") {
        if (prefs.vaultId.isEmpty()) {
            SettingsRow(
                "Save into a vault",
                icon = Icons.Outlined.Lock,
                subtitle = if (model.gfgLockInstalled) null else "Requires gfgLock",
                onClick = if (model.gfgLockInstalled) ({ pair.launch(model.pairIntent()) }) else null,
            )
        } else {
            Toggle(Icons.Outlined.Lock, "Save into ${prefs.vaultName.ifEmpty { "the vault" }}", checked = prefs.saveToVault, divider = false) { on -> model.updatePrefs { it.copy(saveToVault = on) } }
            Row(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                model.openGfgLockIntent()?.let { intent -> PillButton("Open gfgLock", { context.startActivity(intent) }, kind = PillKind.Tonal) }
                PillButton("Unpair", model::unpairVault, kind = PillKind.Ghost)
            }
        }
    }
}

/** A setting with a fixed list of choices, shown as its current choice; tapping opens the list. */
@Composable
private fun <T> Pick(icon: ImageVector, label: String, options: List<Pair<T, String>>, selected: T, divider: Boolean = false, onPick: (T) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        SettingsRow(label, icon = icon, divider = divider, onClick = { open = true },
            subtitle = options.firstOrNull { it.first == selected }?.second ?: selected.toString())
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            options.forEach { (value, text) ->
                DropdownMenuItem(text = { Text(if (value == selected) "✓  $text" else text) }, onClick = { open = false; onPick(value) })
            }
        }
    }
}

/** An on-or-off setting; the whole row toggles it. */
@Composable
private fun Toggle(icon: ImageVector, label: String, detail: String? = null, checked: Boolean, divider: Boolean = true, onChange: (Boolean) -> Unit) {
    SettingsRow(label, icon = icon, subtitle = detail, divider = divider, toggled = checked, onClick = { onChange(!checked) }) {
        GfgSwitch(checked, onCheckedChange = null)
    }
}
