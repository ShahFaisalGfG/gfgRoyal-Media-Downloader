package com.gfgroyal.mediadownloader.player

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat
import androidx.lifecycle.lifecycleScope
import coil.compose.AsyncImage
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.isOutside
import com.gfgroyal.mediadownloader.ui.DeleteFilesDialog
import com.gfgroyal.mediadownloader.ui.DetailsDialog
import com.gfgroyal.mediadownloader.ui.MenuItem
import com.gfgroyal.mediadownloader.ui.shareSaved
import com.gfgroyal.mediadownloader.ui.theme.MediaDownloaderTheme
import kotlinx.coroutines.launch

/**
 * The built-in picture viewer: full screen, swiping between the Library's pictures, pinch or double-tap
 * to zoom and drag to look around, and a swipe down to close. Its menu has Share, Details, and Delete,
 * which asks first; pictures another app opened ([OpenActivity]) have no menu.
 */
class PhotoViewerActivity : ComponentActivity() {
    private var pictures by mutableStateOf<List<LibraryItem>>(emptyList())
    private var start by mutableIntStateOf(-1)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        val outside = OpenActivity.outsideFilesOf(intent)
        if (outside != null) {
            pictures = outside.items
            start = outside.start
        } else {
            openFromLibrary(intent.getLongExtra(EXTRA_ID, -1))
        }
        setContent { MediaDownloaderTheme { if (start >= 0) Viewer(pictures, start, onClose = ::finish, onDelete = ::delete) } }
    }

    private fun openFromLibrary(id: Long) {
        lifecycleScope.launch {
            val all = app.db.library().everything().filter { it.kind == "image" && it.uri.isNotEmpty() }
            pictures = all
            start = all.indexOfFirst { it.id == id }.takeIf { it >= 0 } ?: run { finish(); return@launch }
        }
    }

    private fun delete(item: LibraryItem) {
        lifecycleScope.launch {
            if (!app.savedPlaces.delete(item)) {
                Toast.makeText(this@PhotoViewerActivity, "Couldn't delete it. Use the Files app.", Toast.LENGTH_LONG).show()
                return@launch
            }
            pictures = pictures.filter { it.id != item.id }
            if (pictures.isEmpty()) finish()
        }
    }

    companion object {
        private const val EXTRA_ID = "item"

        fun intent(context: Context, id: Long): Intent = Intent(context, PhotoViewerActivity::class.java).putExtra(EXTRA_ID, id)
    }
}

@Composable
private fun Viewer(pictures: List<LibraryItem>, start: Int, onClose: () -> Unit, onDelete: (LibraryItem) -> Unit) {
    val pager = rememberPagerState(initialPage = start.coerceAtMost(pictures.lastIndex)) { pictures.size }
    var chrome by remember { mutableStateOf(true) }
    var zoomed by remember { mutableStateOf(false) }
    var drop by remember { mutableFloatStateOf(0f) }
    val fade by animateFloatAsState(1f - (kotlin.math.abs(drop) / 900f).coerceIn(0f, 0.7f), label = "drop")
    Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = fade))) {
        HorizontalPager(pager, userScrollEnabled = !zoomed, modifier = Modifier.fillMaxSize()) { page ->
            ZoomableImage(
                pictures[page],
                onTap = { chrome = !chrome },
                onZoomed = { zoomed = it },
                onDrop = { drop = it },
                onClose = onClose,
            )
        }
        val item = pictures.getOrNull(pager.currentPage) ?: return@Box
        AnimatedVisibility(chrome, enter = fadeIn(), exit = fadeOut(), modifier = Modifier.align(Alignment.TopStart)) {
            TopBar(item, onClose, onDelete)
        }
    }
}

@Composable
private fun TopBar(item: LibraryItem, onClose: () -> Unit, onDelete: (LibraryItem) -> Unit) {
    val context = androidx.compose.ui.platform.LocalContext.current
    var menu by remember { mutableStateOf(false) }
    var details by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().background(Color.Black.copy(alpha = 0.45f)).safeDrawingPadding().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = onClose) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = "Close the picture", tint = Color.White) }
        Text(item.title, color = Color.White, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f))
        if (!item.isOutside) Box {
            IconButton(onClick = { menu = true }) { Icon(Icons.Rounded.MoreVert, contentDescription = "More options for ${item.title}", tint = Color.White) }
            DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                MenuItem("Share", { menu = false }) { shareSaved(context, listOf(item)) }
                MenuItem("Details", { menu = false }) { details = true }
                MenuItem("Delete file", { menu = false }, danger = true) { deleting = true }
            }
        }
    }
    if (details) DetailsDialog(item, null) { details = false }
    if (deleting) DeleteFilesDialog(listOf(item), onDismiss = { deleting = false }) { onDelete(item) }
}

/** The most a picture zooms in. */
private const val MAX_ZOOM = 5f
private const val DOUBLE_TAP_ZOOM = 2.5f

/**
 * One picture: two fingers zoom and move it, a double tap zooms in at that spot (or back out), one
 * finger moves it while zoomed, and a swipe down while not zoomed closes the viewer.
 */
@Composable
private fun ZoomableImage(item: LibraryItem, onTap: () -> Unit, onZoomed: (Boolean) -> Unit, onDrop: (Float) -> Unit, onClose: () -> Unit) {
    var scale by remember { mutableFloatStateOf(1f) }
    var offset by remember { mutableStateOf(Offset.Zero) }
    var drop by remember { mutableFloatStateOf(0f) }
    val motion = GfgTheme.effects.motion
    val shownScale by animateFloatAsState(scale, if (motion) androidx.compose.animation.core.spring() else androidx.compose.animation.core.snap(), label = "zoom")
    fun setScale(value: Float) {
        scale = value.coerceIn(1f, MAX_ZOOM)
        if (scale == 1f) offset = Offset.Zero
        onZoomed(scale > 1f)
    }
    Box(
        Modifier.fillMaxSize()
            .pointerInput(item.id) {
                detectTapGestures(
                    onTap = { onTap() },
                    onDoubleTap = { at ->
                        if (scale > 1f) {
                            setScale(1f)
                        } else {
                            val centre = Offset(size.width / 2f, size.height / 2f)
                            offset = (centre - at) * (DOUBLE_TAP_ZOOM - 1f)
                            setScale(DOUBLE_TAP_ZOOM)
                        }
                    },
                )
            }
            .pointerInput(item.id) {
                awaitEachGesture {
                    awaitFirstDown(requireUnconsumed = false)
                    do {
                        val event = awaitPointerEvent()
                        val fingers = event.changes.count { it.pressed }
                        if (fingers >= 2 || scale > 1f) {
                            setScale(scale * event.calculateZoom())
                            if (scale > 1f) {
                                val limit = Offset(size.width * (scale - 1) / 2, size.height * (scale - 1) / 2)
                                val moved = offset + event.calculatePan()
                                offset = Offset(moved.x.coerceIn(-limit.x, limit.x), moved.y.coerceIn(-limit.y, limit.y))
                            }
                            event.changes.forEach { if (it.positionChanged()) it.consume() }
                        }
                    } while (event.changes.any { it.pressed })
                }
            }
            .pointerInput(item.id) {
                detectVerticalDragGestures(
                    onDragEnd = {
                        if (kotlin.math.abs(drop) > size.height / 5f) onClose()
                        drop = 0f
                        onDrop(0f)
                    },
                    onVerticalDrag = { change, amount ->
                        if (scale > 1f) return@detectVerticalDragGestures
                        change.consume()
                        drop += amount
                        onDrop(drop)
                    },
                )
            },
    ) {
        AsyncImage(
            model = item.uri,
            contentDescription = item.title,
            contentScale = ContentScale.Fit,
            modifier = Modifier.fillMaxSize().graphicsLayer {
                scaleX = shownScale
                scaleY = shownScale
                translationX = offset.x
                translationY = offset.y + drop
            },
        )
    }
}
