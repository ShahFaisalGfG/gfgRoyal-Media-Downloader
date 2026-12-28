package com.gfgroyal.mediadownloader.ui

import android.app.Activity
import android.content.ActivityNotFoundException
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.rounded.ContentPaste
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.PlaylistRemove
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.ArtworkBackdrop
import com.gfgroyal.kit.EmptyState
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.kit.Illustration
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.SegmentedPill
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.kit.staggeredEntrance
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.core.isSearch
import com.gfgroyal.mediadownloader.core.resolveSite
import com.gfgroyal.mediadownloader.core.siteByKey
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.data.Job
import com.gfgroyal.mediadownloader.data.JobState
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.download.DownloadQueue

private val SAVE_AS = listOf("auto" to "Auto", "video" to "Video", "audio" to "Audio")

/**
 * The home screen: the search box with Paste, how to save (with Clear finished), and the queue. Its
 * [listState] belongs to the app's scaffold, which turns the status bar to glass as it scrolls.
 */
@Composable
fun DownloadsScreen(
    model: MainViewModel,
    clipboard: () -> String?,
    onShowLibrary: () -> Unit,
    onBrowse: (String) -> Unit,
    onSignIn: (Site) -> Unit,
    listState: LazyListState,
    contentPadding: PaddingValues,
) {
    val prefs by model.prefs.collectAsStateWithLifecycle()
    val listed by model.jobs.collectAsStateWithLifecycle()
    // Followed in the background too: hidden when the app was left, a vault's downloads don't flash up on the way back.
    val shown by model.shownVaults.collectAsState()
    val items = remember(listed, shown) { listed.map { if (it is VaultRow && it.open && it.id !in shown) it.copy(open = false, rows = emptyList()) else it } }
    val rows = remember(items) { items.flatMap { if (it is VaultRow) it.rows else listOf(it as JobRow) } }
    val openVault = rememberVaultCheck(model)
    val search by model.searchState.collectAsStateWithLifecycle()
    var typed by rememberSaveable { mutableStateOf("") }
    val ids = remember(rows) { rows.map { it.job.id } }
    val picked = rememberPicked(ids)
    val reach = rememberReach(model)
    var deleting by remember { mutableStateOf(emptyList<LibraryItem>()) }
    Box(Modifier.fillMaxSize()) {
    LazyColumn(
        state = listState,
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(
            start = SCREEN_EDGE,
            end = SCREEN_EDGE,
            top = contentPadding.calculateTopPadding() + 8.dp,
            bottom = contentPadding.calculateBottomPadding(),
        ),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item(key = "search") {
            SearchField(
                value = typed,
                onValueChange = { typed = it },
                placeholder = if (model.searchesMusic(prefs.saveAs)) "Search songs or enter a link" else "Search or enter a link",
                leading = Icons.Rounded.Search,
                submitIcon = Icons.AutoMirrored.Rounded.ArrowForward,
                submitLabel = if (isSearch(typed)) "Search" else "Open link",
                onSubmit = {
                    model.submit(typed)
                    // A link goes on in its sheet; a search's words stay above its results.
                    if (!isSearch(typed)) typed = ""
                },
                modifier = Modifier.fillMaxWidth(),
                whenEmpty = { PillButton("Paste", { model.pasteLink(clipboard()) }, icon = Icons.Rounded.ContentPaste) },
            )
        }
        item(key = "save-as") {
            Row(verticalAlignment = Alignment.CenterVertically) {
                SegmentedPill(SAVE_AS, prefs.saveAs, model::setSaveAs, Modifier.weight(1f))
                AnimatedVisibility(items.any { if (it is VaultRow) it.clearable else (it as JobRow).job.state in listOf(JobState.DONE, JobState.CANCELLED) }) {
                    IconButton(onClick = model::clearFinished, modifier = Modifier.padding(start = 4.dp)) {
                        Icon(Icons.Rounded.PlaylistRemove, contentDescription = "Clear finished")
                    }
                }
            }
        }
        search?.let { state -> searchResults(state, model) }
        if (items.isEmpty()) {
            item(key = "empty") {
                EmptyState(
                    Illustration.Downloads,
                    title = "No downloads yet",
                    body = "Paste a link or search to start",
                )
            }
        }
        items.forEachIndexed { index, item ->
            when (item) {
                is JobRow -> item(key = item.job.id) {
                    JobCard(item, model, reach, picked, onShowLibrary, onBrowse, onSignIn, Modifier.animateItem().staggeredEntrance(index))
                }
                is VaultRow -> {
                    item(key = "vault-${item.id}") {
                        VaultCard(item, model, onOpen = { openVault(item.id) }, Modifier.animateItem().staggeredEntrance(index))
                    }
                    // Not animated out: hidden is gone at once.
                    items(item.rows, key = { it.job.id }) { row ->
                        JobCard(row, model, reach, picked, onShowLibrary, onBrowse, onSignIn, Modifier.padding(start = 16.dp))
                    }
                }
            }
        }
    }
    PickedBar(picked, ids) { close ->
        PickedMenu(rows.filter { it.job.id in picked.keys }, model, reach, onClose = { close(); picked.clear() }, onDelete = { deleting = it })
    }
    }
    if (deleting.isNotEmpty()) DeleteFilesDialog(deleting, onDismiss = { deleting = emptyList() }) { model.deleteFiles(it) }
}

/** Has gfgLock ask for a vault's password or fingerprint, and shows that vault's downloads once it had it. */
@Composable
private fun rememberVaultCheck(model: MainViewModel): (String) -> Unit {
    // Android may end the app behind gfgLock's screen.
    var asked by rememberSaveable { mutableStateOf("") }
    val check = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        model.vaultConfirmed(asked, result.resultCode == Activity.RESULT_OK, result.data)
        asked = ""
    }
    return { id ->
        asked = id
        try {
            check.launch(model.confirmIntent(id))
        } catch (error: ActivityNotFoundException) {
            asked = ""
            model.say(if (model.gfgLockInstalled) "Update gfgLock to open this" else "Requires gfgLock")
        }
    }
}

/** What can be done with the picked downloads: each choice acts on those of them it is for. */
@Composable
private fun PickedMenu(rows: List<JobRow>, model: MainViewModel, reach: Reach, onClose: () -> Unit, onDelete: (List<LibraryItem>) -> Unit) {
    fun among(vararg states: String) = rows.filter { it.job.state in states }.map { it.job.id }
    val files = rows.flatMap { it.files }
    val running = among(JobState.RUNNING, JobState.QUEUED)
    val stopped = among(JobState.PAUSED, JobState.FAILED)
    val unfinished = among(JobState.RUNNING, JobState.QUEUED, JobState.PAUSED)
    val ended = rows.map { it.job.id } - unfinished.toSet()
    FilesMenuItems(files, model, reach, onClose)
    rows.singleOrNull()?.takeIf { it.link.isNotEmpty() && it.job.state == JobState.DONE }?.let { row ->
        MenuItem("Download again", onClose) { model.downloadAgain(row.link, row.kind) }
    }
    if (running.isNotEmpty()) MenuItem("Pause", onClose) { running.forEach(model::pause) }
    if (stopped.isNotEmpty()) MenuItem("Resume", onClose) { stopped.forEach(model::resume) }
    if (unfinished.isNotEmpty()) MenuItem("Cancel", onClose) { unfinished.forEach(model::cancel) }
    if (ended.isNotEmpty()) MenuItem("Remove from list", onClose) { model.remove(ended) }
    if (files.isNotEmpty()) MenuItem(if (files.size == 1) "Delete file" else "Delete files", onClose, danger = true) { onDelete(files) }
}

/**
 * One download. While it runs, a bar along the bottom shows how far it is and the thumbnail carries Pause
 * (Resume, Try again), so the title and status have the rest of the card's width; once done, the card
 * takes the cover art as its background and a tap opens the file (one file plays, a list's files are in
 * the Library). Everything else is in the three-dot menu; a long press picks the card, to act on several.
 */
@Composable
private fun JobCard(row: JobRow, model: MainViewModel, reach: Reach, picked: Picked<Long>, onShowLibrary: () -> Unit, onBrowse: (String) -> Unit, onSignIn: (Site) -> Unit, modifier: Modifier) {
    val job = row.job
    val live = row.live
    val context = LocalContext.current
    val thumbnail = live?.thumbnail?.ifEmpty { null } ?: job.thumbnail
    // A private download's progress doesn't name it; its row here does.
    val title = live?.title?.takeIf { it.isNotEmpty() && !job.isPrivate } ?: job.title.ifEmpty { job.url }
    val active = job.state == JobState.RUNNING || job.state == JobState.QUEUED
    val waiting = active || job.state == JobState.PAUSED
    // One value for the line and the bar: the live step while it runs, the last known when paused.
    val fraction = live?.shownFraction() ?: job.progress.takeIf { job.state == JobState.PAUSED && it > 0 }
    val done = job.state == JobState.DONE && row.files.isNotEmpty()
    val single = row.files.singleOrNull()
    val kind = row.kind
    val chosen = picked.mark(job.id)
    val secret = row.vault.isNotEmpty()
    val picture: Any? = if (secret) rememberSecretPicture(thumbnail) else rememberCover(thumbnail, row.files.firstOrNull())
    val artwork = rememberArtwork(if (secret) thumbnail else picture, secret)
    var menu by remember { mutableStateOf(false) }
    var details by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    val open: (() -> Unit)? = when {
        !done -> null
        single != null -> { { reach(single) { openSaved(context, it) } } }
        else -> onShowLibrary
    }
    val body: @Composable () -> Unit = {
        MediaRow(title, MaterialTheme.colorScheme.onSurface, chosen, onMenu = { menu = true },
            menu = { JobMenu(menu, { menu = false }, row, model, reach, onShowLibrary, onDetails = { details = true }, onSelect = { picked.toggle(job.id) }, onDelete = { deleting = true }) },
            picture = {
                CardThumbnail(kind, picture, artwork, single)
                if (chosen == null) ThumbnailAction(row, model, Modifier.matchParentSize())
            },
            modifier = Modifier.padding(bottom = if (waiting) 16.dp else 10.dp)) {
            Column(Modifier.padding(top = 2.dp, end = 12.dp)) {
                if (done) {
                    MetaLine(kind, row.files)
                    if (job.message.isNotEmpty()) {
                        Text(job.message, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                } else {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        if (job.state == JobState.DONE) KindMark(kind)
                        Text(
                            statusOf(row),
                            style = MaterialTheme.typography.bodySmall,
                            color = if (job.state == JobState.FAILED) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = if (waiting) 2 else 4,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
                if (chosen == null) WideAction(row, model, onBrowse, onSignIn)
            }
        }
    }
    TintedCard(
        modifier.fillMaxWidth().pickRing(chosen).semantics { if (chosen != null) selected = chosen },
        onClick = if (chosen != null) ({ picked.toggle(job.id) }) else open,
        onClickLabel = if (chosen != null) "Select" else open?.let { "Open $title" },
        onLongClick = { picked.toggle(job.id) },
        onLongClickLabel = "Select",
        color = if (done) Color.Transparent else MaterialTheme.colorScheme.surfaceContainerLow,
    ) {
        if (done) {
            ArtworkBackdrop(artwork, Modifier.fillMaxWidth()) { body() }
        } else {
            Box {
                body()
                // Progress at a glance along the bottom edge, inside the card's corners.
                if (waiting) CardProgress(fraction?.toFloat(), running = job.state == JobState.RUNNING, Modifier.align(Alignment.BottomCenter))
            }
        }
    }
    if (details && single != null) DetailsDialog(single, row.options) { details = false }
    if (deleting) DeleteFilesDialog(row.files, onDismiss = { deleting = false }) { model.deleteFiles(it) }
}

/** A 3 dp accent bar along a download card's bottom, from [fraction]; it slides while the size isn't known yet. */
@Composable
fun CardProgress(fraction: Float?, running: Boolean, modifier: Modifier) {
    val scheme = MaterialTheme.colorScheme
    val bar = modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 5.dp).height(3.dp)
    when {
        fraction != null -> LinearProgressIndicator(
            progress = { fraction.coerceIn(0f, 1f) }, modifier = bar, color = scheme.primary, trackColor = scheme.primary.copy(alpha = 0.18f),
            strokeCap = StrokeCap.Round, gapSize = 0.dp, drawStopIndicator = {},
        )
        running && GfgTheme.effects.motion -> LinearProgressIndicator(
            modifier = bar, color = scheme.primary, trackColor = scheme.primary.copy(alpha = 0.18f), strokeCap = StrokeCap.Round, gapSize = 0.dp,
        )
        else -> Box(bar.clip(RoundedCornerShape(50)).background(scheme.primary.copy(alpha = 0.18f)))
    }
}

/**
 * The harmless button on the thumbnail: Pause or Resume while a download runs, Try again when it failed, and
 * Download again when it was downloaded before and left alone.
 */
@Composable
private fun ThumbnailAction(row: JobRow, model: MainViewModel, modifier: Modifier) {
    val job = row.job
    val (icon, label, onClick) = when (job.state) {
        JobState.RUNNING, JobState.QUEUED -> Triple(Icons.Rounded.Pause, "Pause") { model.pause(job.id); Unit }
        JobState.PAUSED -> Triple(Icons.Rounded.PlayArrow, "Resume") { model.resume(job.id); Unit }
        // Without its page, a video from the Browser would only fail again: the wide button opens it.
        JobState.FAILED -> if (job.fromPage && job.action == OPEN_PAGE) return else Triple(Icons.Rounded.Refresh, "Try again") { model.resume(job.id); Unit }
        JobState.DONE -> if (row.link.isEmpty() || job.action != "again") return
            else Triple(GfgIcons.Download, "Download again") { model.downloadAgain(row.link, row.kind) }
        else -> return
    }
    PictureAction(icon, label, modifier, onClick)
}

/** A failed download's action when opening its page in the Browser may help. */
private const val OPEN_PAGE = DownloadQueue.NEEDS_PAGE

/** The wider buttons that need words, under the card's text: Sign in, Open in Browser. */
@Composable
private fun WideAction(row: JobRow, model: MainViewModel, onBrowse: (String) -> Unit, onSignIn: (Site) -> Unit) {
    val job = row.job
    val signIn = job.action == "signin" && job.state in listOf(JobState.FAILED, JobState.DONE)
    val browse = job.action == OPEN_PAGE && job.state == JobState.FAILED && job.url.isNotEmpty()
    if (!signIn && !browse) return
    Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (signIn) SignInButton(job, model, onSignIn)
        if (browse) PillButton(BROWSE, { onBrowse(job.url) }, kind = PillKind.Tonal)
    }
}

/** The card's three-dot menu: a finished file's menu, a list's, or Cancel and Remove for the rest. */
@Composable
private fun JobMenu(
    expanded: Boolean,
    onClose: () -> Unit,
    row: JobRow,
    model: MainViewModel,
    reach: Reach,
    onShowLibrary: () -> Unit,
    onDetails: () -> Unit,
    onSelect: () -> Unit,
    onDelete: () -> Unit,
) {
    val job = row.job
    val single = row.files.singleOrNull()
    val done = job.state == JobState.DONE && row.files.isNotEmpty()
    if (done && single != null) {
        FileMenu(expanded, onClose, single, row.link, model, reach, "Remove from list", onRemove = { model.remove(job.id) },
            onDetails = onDetails, onSelect = onSelect, onDelete = onDelete)
        return
    }
    DropdownMenu(expanded = expanded, onDismissRequest = onClose) {
        if (done) MenuItem("Show in Library", onClose, onClick = onShowLibrary)
        if (job.state == JobState.DONE && row.link.isNotEmpty()) MenuItem("Download again", onClose) { model.downloadAgain(row.link, row.kind) }
        MenuItem("Select", onClose, onClick = onSelect)
        if (job.state in listOf(JobState.RUNNING, JobState.QUEUED, JobState.PAUSED)) MenuItem("Cancel", onClose) { model.cancel(job.id) }
        else MenuItem("Remove from list", onClose) { model.remove(job.id) }
        if (done) MenuItem("Delete files", onClose, danger = true, onClick = onDelete)
    }
}

/** Sign in to the site a download needs (its error asked for it), which then tries it again. */
@Composable
private fun SignInButton(job: Job, model: MainViewModel, onSignIn: (Site) -> Unit) {
    val site = resolveSite(urlSplit(job.url).hostname)
    if (site.signsIn && siteByKey(site.key) != null) {
        PillButton("Sign in", {
            model.awaitSignIn(job.id, site)
            onSignIn(site)
        }, kind = PillKind.Tonal)
    }
}

private fun statusOf(row: JobRow): String {
    val job = row.job
    return when (job.state) {
        JobState.RUNNING -> row.live?.cardLine() ?: job.stage
        JobState.QUEUED -> "Waiting"
        JobState.PAUSED -> job.message.ifEmpty { "Paused" }
        JobState.DONE -> listOfNotNull(
            if (job.saved > 0) "Saved ${job.saved} ${if (job.saved == 1) "file" else "files"}" else null,
            job.message.ifEmpty { null },
        ).joinToString(". ").ifEmpty { "Finished" }
        JobState.FAILED -> job.message.ifEmpty { "Failed" }
        else -> "Cancelled"
    }
}

