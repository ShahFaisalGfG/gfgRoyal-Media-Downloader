package com.gfgroyal.mediadownloader.ui

import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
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
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.PlaylistPlay
import androidx.compose.material.icons.outlined.AccountCircle
import androidx.compose.material.icons.outlined.Audiotrack
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.ClosedCaption
import androidx.compose.material.icons.outlined.CloudDownload
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Dns
import androidx.compose.material.icons.outlined.Fingerprint
import androidx.compose.material.icons.outlined.GraphicEq
import androidx.compose.material.icons.outlined.HighQuality
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Language
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Lyrics
import androidx.compose.material.icons.outlined.Movie
import androidx.compose.material.icons.outlined.MusicNote
import androidx.compose.material.icons.outlined.NewReleases
import androidx.compose.material.icons.outlined.Public
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.Sell
import androidx.compose.material.icons.outlined.Translate
import androidx.compose.material.icons.outlined.Update
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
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
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.GfgSwitch
import com.gfgroyal.kit.GfgTextField
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.SegmentedPill
import com.gfgroyal.kit.SettingsRow
import com.gfgroyal.kit.SettingsSection
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.mediadownloader.BuildConfig
import com.gfgroyal.mediadownloader.core.CUSTOM
import com.gfgroyal.mediadownloader.core.DNS_AUTO
import com.gfgroyal.mediadownloader.core.DNS_OPTIONS
import com.gfgroyal.mediadownloader.core.FormatDefaults
import com.gfgroyal.mediadownloader.core.LANGUAGE_ORIGINAL
import com.gfgroyal.mediadownloader.core.LANGUAGE_PHONE
import com.gfgroyal.mediadownloader.core.PLAYER_LANGUAGES
import com.gfgroyal.mediadownloader.core.SEARCH_OPTIONS
import com.gfgroyal.mediadownloader.core.SITES
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.core.checkDnsServer
import com.gfgroyal.mediadownloader.core.checkSearch
import java.text.DateFormat
import java.util.Date

/** The Theme pill's short labels, in ThemeDefaults' order. */
private val THEMES = listOf("system" to "System", "light" to "Light", "dark" to "Dark")

/** Where and how downloads are saved, sign-ins, the vault, and the download tools, as grouped cards, and the About page. */
@Composable
fun SettingsScreen(
    model: MainViewModel,
    browser: BrowserViewModel,
    onSignIn: (Site) -> Unit,
    /** Show the DNS setting, which a page that couldn't open leads to; only once this screen is in place, as scrolling stops the tabs' own move. */
    seekDns: Boolean,
    onDnsShown: () -> Unit,
    scrollState: ScrollState,
    contentPadding: PaddingValues,
) {
    val prefs by model.prefs.collectAsStateWithLifecycle()
    val tools by model.toolsState.collectAsStateWithLifecycle()
    val update by model.appUpdateState.collectAsStateWithLifecycle()
    var about by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(Unit) { model.refreshToolsVersion() }
    LaunchedEffect(seekDns) { if (seekDns) about = false }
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
            Toggle(Icons.AutoMirrored.Outlined.PlaylistPlay, "Play the next video", checked = prefs.playerNext) { on ->
                model.updatePrefs { it.copy(playerNext = on) }
            }
        }

        SettingsSection("Covers and tags") {
            Toggle(Icons.Outlined.Image, "Cover art", checked = prefs.embedThumbnail,
                divider = false) { on -> model.updatePrefs { it.copy(embedThumbnail = on) } }
            Toggle(Icons.Outlined.Sell, "Title and artist tags", checked = prefs.embedMetadata) { on -> model.updatePrefs { it.copy(embedMetadata = on) } }
        }

        SignInsSection(model, onSignIn, browser::signOut)
        BrowserSection(model, browser::clearData, seekDns, onDnsShown)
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

/** The Browser's search engine, the DNS server (which downloads use too), and what Normal mode has kept. */
@Composable
private fun BrowserSection(model: MainViewModel, onClear: () -> Unit, seekDns: Boolean, onDnsShown: () -> Unit) {
    val prefs by model.prefs.collectAsStateWithLifecycle()
    val testing by model.testingDns.collectAsStateWithLifecycle()
    var asking by remember { mutableStateOf(false) }
    var searchAddress by rememberSaveable { mutableStateOf(false) }
    var dnsAddress by rememberSaveable { mutableStateOf(false) }
    val section = remember { BringIntoViewRequester() }
    LaunchedEffect(seekDns) {
        if (!seekDns) return@LaunchedEffect
        section.bringIntoView()
        onDnsShown()
    }
    Box(Modifier.bringIntoViewRequester(section)) { SettingsSection("Browser") {
        Pick(Icons.Outlined.Search, "Search engine", SEARCH_OPTIONS, prefs.search) { value ->
            if (value == CUSTOM) searchAddress = true else model.updatePrefs { it.copy(search = value) }
        }
        Pick(Icons.Outlined.Dns, "Browser and download DNS", DNS_OPTIONS, prefs.dns, divider = true, trailing = if (prefs.dns == DNS_AUTO) null else ({
            PillButton(if (testing) "Testing" else "Test", model::testDns, kind = PillKind.Tonal, enabled = !testing)
        })) { value ->
            if (value == CUSTOM) dnsAddress = true else model.updatePrefs { it.copy(dns = value) }
        }
        BlockerRows(model)
        val activity = LocalActivity.current
        val lock = rememberScreenLock("Lock Incognito") { model.updatePrefs { it.copy(lockIncognito = !it.lockIncognito) } }
        Toggle(Icons.Outlined.Fingerprint, "Lock Incognito", "With your fingerprint, face, or screen lock", prefs.lockIncognito) { on ->
            if (on && activity != null && !hasScreenLock(activity)) model.say("Set a screen lock on your phone first") else lock()
        }
        SettingsRow("Browsing data", subtitle = "History, sign-ins, and site data", icon = Icons.Outlined.Language, divider = true) {
            PillButton("Clear", { asking = true }, kind = PillKind.Tonal)
        }
    } }
    if (searchAddress) {
        AddressDialog("Search engine", "Address, with %s for the words", prefs.searchCustom, onDismiss = { searchAddress = false }) { typed ->
            val address = checkSearch(typed)
            model.updatePrefs { it.copy(search = CUSTOM, searchCustom = address) }
        }
    }
    if (dnsAddress) {
        AddressDialog("DNS server", "https:// address", prefs.dnsCustom, onDismiss = { dnsAddress = false }) { typed ->
            val address = checkDnsServer(typed)
            model.updatePrefs { it.copy(dns = CUSTOM, dnsCustom = address) }
        }
    }
    if (asking) {
        GlassDialog(onDismiss = { asking = false }, title = "Clear browsing data?", text = {
            Text("Sites opened in the Browser sign you out. The sign-ins in Settings stay.", style = MaterialTheme.typography.bodyMedium)
        }) {
            PillButton("Cancel", { asking = false }, kind = PillKind.Ghost)
            PillButton("Clear", { asking = false; onClear() }, kind = PillKind.Danger)
        }
    }
}

/** The ad blocker: its switch, its lists, and the sites where ads are allowed. */
@Composable
private fun BlockerRows(model: MainViewModel) {
    val prefs by model.prefs.collectAsStateWithLifecycle()
    val blocker by model.blocker.collectAsStateWithLifecycle()
    Toggle(if (prefs.blockAds) FilledShieldIcon else ShieldIcon, "Block ads and trackers", "uBlock Origin's and Ghostery's lists", prefs.blockAds, onChange = model::blockAds)
    val record = blocker.record
    if (prefs.blockAds) {
        SettingsRow("Blocker updates", icon = Icons.Outlined.Refresh, divider = true, subtitle = when {
            record != null -> "Lists of " + DateFormat.getDateInstance(DateFormat.MEDIUM).format(Date(record.updated))
            blocker.busy -> "Getting the lists"
            blocker.failed -> "The lists couldn't be downloaded"
            else -> "Downloaded when the Browser first opens"
        }) {
            PillButton(if (blocker.busy) "Checking" else "Check", model::updateBlocker, kind = PillKind.Tonal, enabled = !blocker.busy)
        }
        prefs.allowedSites.forEach { site ->
            SettingsRow(site, subtitle = "Ads are allowed", icon = ShieldIcon, divider = true) {
                PillButton("Block", { model.blockAgain(site) }, kind = PillKind.Tonal)
            }
        }
    } else if (record != null) {
        SettingsRow("Blocker lists", subtitle = formatBytes(blocker.size), icon = Icons.Outlined.Delete, divider = true) {
            PillButton("Remove", model::removeBlocker, kind = PillKind.Tonal, enabled = !blocker.busy)
        }
    }
}

/** Asks for an address; [onSave] throws IllegalArgumentException, whose message is shown, for one that can't be used. */
@Composable
private fun AddressDialog(title: String, label: String, current: String, onDismiss: () -> Unit, onSave: (String) -> Unit) {
    var typed by rememberSaveable { mutableStateOf(current) }
    var wrong by rememberSaveable { mutableStateOf("") }
    val save = {
        try {
            onSave(typed)
            onDismiss()
        } catch (error: IllegalArgumentException) {
            wrong = error.message.orEmpty()
        }
    }
    GlassDialog(onDismiss, title, text = {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            GfgTextField(typed, { typed = it; wrong = "" }, label, isError = wrong.isNotEmpty(), keyboardActions = KeyboardActions(onDone = { save() }),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Done, autoCorrectEnabled = false))
            if (wrong.isNotEmpty()) Text(wrong, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error,
                modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        }
    }) {
        PillButton("Cancel", onDismiss, kind = PillKind.Ghost)
        PillButton("Save", save, enabled = typed.isNotBlank())
    }
}

/**
 * Sign-ins for the sites that need them for some videos (age-restricted, members-only, private ones) or
 * that turn signed-out phones away: on the site's own page in the Browser, kept encrypted for downloads.
 */
@Composable
private fun SignInsSection(model: MainViewModel, onSignIn: (Site) -> Unit, onSignOut: (Site) -> Unit) {
    val signedIn by model.signIns.collectAsStateWithLifecycle()
    SettingsSection("Sign-ins") {
        SITES.filter { it.signsIn && !it.galleryOnly }.forEachIndexed { index, site ->
            SignInRow(site, signedIn[site.key], divider = index > 0, onSignIn, onSignOut)
        }
    }
}

/** One site: whether it is signed in ([expiry] null when not, 0 when its end isn't known), which a tap changes. */
@Composable
private fun SignInRow(site: Site, expiry: Long?, divider: Boolean, onSignIn: (Site) -> Unit, onSignOut: (Site) -> Unit) {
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
            onClick = { if (expiry != null) menu = true else onSignIn(site) },
        )
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            MenuItem("Sign out", { menu = false }) { onSignOut(site) }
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
private fun <T> Pick(icon: ImageVector, label: String, options: List<Pair<T, String>>, selected: T, divider: Boolean = false,
                     trailing: (@Composable () -> Unit)? = null, onPick: (T) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        SettingsRow(label, icon = icon, divider = divider, onClick = { open = true },
            subtitle = options.firstOrNull { it.first == selected }?.second ?: selected.toString(), trailing = trailing)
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
