package com.gfgroyal.mediadownloader.player

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.GraphicEq
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.key
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.DOT
import com.gfgroyal.kit.EmptyState
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.Illustration
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.isOutside
import com.gfgroyal.mediadownloader.ui.MetaLine
import com.gfgroyal.mediadownloader.ui.Thumbnail
import com.gfgroyal.mediadownloader.ui.rememberPicture

/** The playing video's title, and its length and size, under the picture. */
@Composable
internal fun NowPlaying(activity: VideoPlayerActivity, modifier: Modifier = Modifier) {
    val item = activity.current ?: return
    Column(modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(item.title, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
        if (!item.isOutside) MetaLine(item.kind, listOf(item))
    }
}

/** Every video of the queue in its order, the playing one marked; a tap plays another. */
@Composable
internal fun VideoQueue(activity: VideoPlayerActivity, modifier: Modifier = Modifier) {
    val videos = activity.videos
    val playing = activity.index
    if (videos.size < 2) {
        if (videos.singleOrNull()?.isOutside == false) EmptyState(Illustration.Library, "No other videos", "Videos you save appear here", modifier)
        return
    }
    Column(modifier) {
        Text("Queue${DOT}${playing + 1} of ${videos.size}", style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp).semantics { contentDescription = "Queue, video ${playing + 1} of ${videos.size}" })
        key(videos) {
            val list = rememberLazyListState(playing.coerceAtLeast(0))
            // The next video comes into view when it starts, unless it is there already.
            LaunchedEffect(playing) {
                val whole = list.layoutInfo.run { visibleItemsInfo.filter { it.offset >= 0 && it.offset + it.size <= viewportEndOffset } }
                if (playing >= 0 && whole.isNotEmpty() && whole.none { it.index == playing }) list.animateScrollToItem(playing)
            }
            LazyColumn(state = list, contentPadding = PaddingValues(start = 8.dp, end = 8.dp,
                bottom = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding() + 8.dp)) {
                itemsIndexed(videos, key = { _, item -> item.id }) { at, item ->
                    QueueRow(item, playing = at == playing) { if (at != activity.index) activity.load(at) }
                }
            }
        }
    }
}

@Composable
private fun QueueRow(item: LibraryItem, playing: Boolean, onPlay: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(if (playing) colors.primary.copy(alpha = 0.12f) else Color.Transparent)
            .selectable(selected = playing, onClick = onPlay).padding(8.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.width(136.dp), contentAlignment = Alignment.Center) {
            val picture = rememberPicture(item.thumbnail, item.uri, "video")
            Thumbnail(picture, "", Modifier.fillMaxWidth())
            if (playing) {
                Icon(Icons.Rounded.GraphicEq, contentDescription = null, tint = Color.White,
                    modifier = Modifier.background(Color.Black.copy(alpha = 0.55f), RoundedCornerShape(50)).padding(8.dp))
            } else if (picture == null) {
                Icon(GfgIcons.Video, contentDescription = null, tint = colors.onSurfaceVariant)
            }
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(item.title, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis,
                color = if (playing) colors.primary else colors.onSurface)
            if (!item.isOutside) MetaLine(item.kind, listOf(item))
        }
    }
}
