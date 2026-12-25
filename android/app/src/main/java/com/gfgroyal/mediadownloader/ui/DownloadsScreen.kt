package com.gfgroyal.mediadownloader.ui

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
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.outlined.ContentPaste
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.Pause
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.PlaylistRemove
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.ArtworkBackdrop
import com.gfgroyal.kit.EmptyState
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.kit.Illustration
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.SearchPill
import com.gfgroyal.kit.SegmentedPill
import com.gfgroyal.kit.ThumbnailShape
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.kit.staggeredEntrance
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.core.isSearch
import com.gfgroyal.mediadownloader.core.resolveSite
import com.gfgroyal.mediadownloader.core.siteByKey
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.data.Job
import com.gfgroyal.mediadownloader.data.JobState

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
    val rows by model.jobs.collectAsStateWithLifecycle()
    val search by model.searchState.collectAsStateWithLifecycle()
    var typed by rememberSaveable { mutableStateOf("") }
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
            SearchPill(
                value = typed,
                onValueChange = { typed = it },
                placeholder = if (model.searchesMusic(prefs.saveAs)) "Search songs or enter a link" else "Search or enter a link",
                leading = Icons.Outlined.Search,
                submitIcon = Icons.AutoMirrored.Outlined.ArrowForward,
                submitLabel = if (isSearch(typed)) "Search" else "Open link",
                onSubmit = { model.submit(typed) },
                modifier = Modifier.fillMaxWidth(),
                whenEmpty = { PillButton("Paste", { model.pasteLink(clipboard()) }, icon = Icons.Outlined.ContentPaste) },
            )
        }
        item(key = "save-as") {
            Row(verticalAlignment = Alignment.CenterVertically) {
                SegmentedPill(SAVE_AS, prefs.saveAs, model::setSaveAs, Modifier.weight(1f))
                AnimatedVisibility(rows.any { it.job.state in listOf(JobState.DONE, JobState.CANCELLED) }) {
                    IconButton(onClick = model::clearFinished, modifier = Modifier.padding(start = 4.dp)) {
                        Icon(Icons.Outlined.PlaylistRemove, contentDescription = "Clear finished")
                    }
                }
            }
        }
        search?.let { state -> searchResults(state, model) }
        if (rows.isEmpty()) {
            item(key = "empty") {
                EmptyState(
                    Illustration.Downloads,
                    title = "No downloads yet",
                    body = "Paste a link or search to start",
                )
            }
        }
        itemsIndexed(rows, key = { _, row -> row.job.id }) { index, row ->
            JobCard(row, model, onShowLibrary, onBrowse, onSignIn, Modifier.animateItem().staggeredEntrance(index))
        }
    }
}

/**
 * One download. While it runs, a bar along the bottom shows how far it is and the thumbnail carries Pause
 * (Resume, Try again), so the title and status have the rest of the card's width; once done, the card
 * takes the cover art as its background and a tap opens the file (one file plays, a list's files are in
 * the Library). Everything else is in the three-dot menu, also opened by a long press.
 */
@Composable
private fun JobCard(row: JobRow, model: MainViewModel, onShowLibrary: () -> Unit, onBrowse: (String) -> Unit, onSignIn: (Site) -> Unit, modifier: Modifier) {
    val job = row.job
    val live = row.live
    val context = LocalContext.current
    val options = remember(job.optionsJson) { runCatching { DownloadOptions.fromJson(job.optionsJson) }.getOrNull() }
    val thumbnail = live?.thumbnail?.ifEmpty { null } ?: job.thumbnail
    // A private download's progress doesn't name it; its row here does.
    val title = live?.title?.takeIf { it.isNotEmpty() && !job.isPrivate } ?: job.title.ifEmpty { job.url }
    val active = job.state == JobState.RUNNING || job.state == JobState.QUEUED
    val waiting = active || job.state == JobState.PAUSED
    // One value for the line and the bar: the live step while it runs, the last known when paused.
    val fraction = live?.shownFraction() ?: job.progress.takeIf { job.state == JobState.PAUSED && it > 0 }
    val done = job.state == JobState.DONE && row.files.isNotEmpty()
    val single = row.files.singleOrNull()
    val kind = single?.kind ?: row.files.firstOrNull()?.kind ?: options?.kind ?: "video"
    val artwork = rememberArtwork(thumbnail)
    var menu by remember { mutableStateOf(false) }
    var details by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    val open: (() -> Unit)? = when {
        !done -> null
        single != null -> { { openSaved(context, single) } }
        else -> onShowLibrary
    }
    val body: @Composable () -> Unit = {
        Row(Modifier.padding(start = 10.dp, top = 10.dp, bottom = if (waiting) 16.dp else 10.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Box(Modifier.width(116.dp)) {
                CardThumbnail(kind, thumbnail, artwork, single)
                ThumbnailAction(job, model, Modifier.matchParentSize())
            }
            Column(Modifier.weight(1f)) {
                Row {
                    Text(title, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f).padding(top = 2.dp))
                    Box {
                        IconButton(onClick = { menu = true }, modifier = Modifier.size(40.dp)) {
                            Icon(Icons.Outlined.MoreVert, contentDescription = "More options for $title")
                        }
                        JobMenu(menu, { menu = false }, row, model, onShowLibrary, onDetails = { details = true }, onDelete = { deleting = true })
                    }
                }
                Column(Modifier.padding(top = 2.dp, end = 12.dp)) {
                    if (done) {
                        MetaLine(kind, row.files)
                        if (job.message.isNotEmpty()) {
                            Text(job.message, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    } else {
                        Text(
                            statusOf(row),
                            style = MaterialTheme.typography.bodySmall,
                            color = if (job.state == JobState.FAILED) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = if (waiting) 2 else 4,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    WideAction(job, model, onBrowse, onSignIn)
                }
            }
        }
    }
    TintedCard(
        modifier.fillMaxWidth(),
        onClick = open,
        onClickLabel = open?.let { "Open $title" },
        onLongClick = { menu = true },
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
    if (details && single != null) DetailsDialog(single, options) { details = false }
    if (deleting) DeleteFilesDialog(row.files, onDismiss = { deleting = false }) { model.deleteDownload(job.id, row.files) }
}

/** A 3 dp accent bar along a download card's bottom, from [fraction]; it slides while the size isn't known yet. */
@Composable
private fun CardProgress(fraction: Float?, running: Boolean, modifier: Modifier) {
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

/** The harmless button on the thumbnail: Pause or Resume while a download runs, Try again when it failed. */
@Composable
private fun ThumbnailAction(job: Job, model: MainViewModel, modifier: Modifier) {
    val (icon, label, onClick) = when (job.state) {
        JobState.RUNNING, JobState.QUEUED -> Triple(Icons.Outlined.Pause, "Pause") { model.pause(job.id); Unit }
        JobState.PAUSED -> Triple(Icons.Outlined.PlayArrow, "Resume") { model.resume(job.id); Unit }
        // Without its page, a video from the Browser would only fail again: the wide button opens it.
        JobState.FAILED -> if (job.isPrivate || (job.fromPage && job.action == OPEN_PAGE)) return else Triple(Icons.Outlined.Refresh, "Try again") { model.resume(job.id); Unit }
        else -> return
    }
    Box(modifier.clip(ThumbnailShape).background(Color.Black.copy(alpha = 0.3f)), contentAlignment = Alignment.Center) {
        // White on black whatever the theme, as it sits on a picture.
        IconButton(onClick, Modifier.size(48.dp).background(Color.Black.copy(alpha = 0.55f), CircleShape)) {
            Icon(icon, contentDescription = label, tint = Color.White)
        }
    }
}

/** A failed download's action when opening its page in the Browser may help. */
private const val OPEN_PAGE = "open_browser"

/** The wider buttons that need words, under the card's text: Sign in, Download again, Open in Browser. */
@Composable
private fun WideAction(job: Job, model: MainViewModel, onBrowse: (String) -> Unit, onSignIn: (Site) -> Unit) {
    val signIn = job.action == "signin" && job.state in listOf(JobState.FAILED, JobState.DONE)
    val again = job.action == "again" && job.state == JobState.DONE
    val browse = job.action == OPEN_PAGE && job.state == JobState.FAILED && job.url.isNotEmpty()
    if (!signIn && !again && !browse) return
    Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (signIn) SignInButton(job, model, onSignIn)
        if (browse) PillButton(BROWSE, { onBrowse(job.url) }, kind = PillKind.Tonal)
        if (again) PillButton("Download again", { model.again(job.id) }, kind = PillKind.Tonal)
    }
}

/** The card's three-dot menu: a finished file's menu, a list's, or Cancel and Remove for the rest. */
@Composable
private fun JobMenu(
    expanded: Boolean,
    onClose: () -> Unit,
    row: JobRow,
    model: MainViewModel,
    onShowLibrary: () -> Unit,
    onDetails: () -> Unit,
    onDelete: () -> Unit,
) {
    val job = row.job
    val single = row.files.singleOrNull()
    val done = job.state == JobState.DONE && row.files.isNotEmpty()
    if (done && single != null) {
        FileMenu(expanded, onClose, single, "Remove from list", onRemove = { model.remove(job.id) },
            onExtract = { model.extractAudio(single) }, onDetails = onDetails, onDelete = onDelete)
        return
    }
    DropdownMenu(expanded = expanded, onDismissRequest = onClose) {
        when {
            done -> {
                MenuItem("Show in Library", onClose, onClick = onShowLibrary)
                MenuItem("Remove from list", onClose) { model.remove(job.id) }
                MenuItem("Delete files", onClose, danger = true, onClick = onDelete)
            }
            job.state in listOf(JobState.RUNNING, JobState.QUEUED, JobState.PAUSED) -> MenuItem("Cancel", onClose) { model.cancel(job.id) }
            else -> MenuItem("Remove from list", onClose) { model.remove(job.id) }
        }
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

