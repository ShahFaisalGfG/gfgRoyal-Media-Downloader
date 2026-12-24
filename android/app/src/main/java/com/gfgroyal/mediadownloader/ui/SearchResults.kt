package com.gfgroyal.mediadownloader.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Download
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.gfgroyal.mediadownloader.core.MORE_RESULTS
import com.gfgroyal.mediadownloader.core.SearchResult
import java.text.NumberFormat

/**
 * A search's results above the queue: tap one to see its details and choose how to save it, or use its
 * download button to save it with the Settings choices (a YouTube Music song as audio).
 */
fun LazyListScope.searchResults(state: SearchState, model: MainViewModel) {
    item(key = "search-head") {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
            Text(
                "${if (state.music) "Songs" else "Videos"} for \u201c${state.query}\u201d",
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.weight(1f),
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (state.loading) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
            IconButton(onClick = model::closeSearch) { Icon(Icons.Outlined.Close, contentDescription = "Close the results") }
        }
        if (state.error.isNotEmpty()) {
            Text(state.error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
        } else if (!state.loading && state.results.isEmpty()) {
            Text("No results", color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    items(state.results, key = { "result-${it.id}" }) { result -> ResultRow(result, state.music, model) }
    if (!state.loading && state.results.size >= state.limit && state.limit < MORE_RESULTS) {
        item(key = "search-more") {
            OutlinedButton(onClick = model::moreResults, modifier = Modifier.fillMaxWidth()) { Text("More results") }
        }
    }
}

@androidx.compose.runtime.Composable
private fun ResultRow(result: SearchResult, music: Boolean, model: MainViewModel) {
    Row(
        Modifier.fillMaxWidth().clickable { model.readLink(result.url) }.padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Thumbnail(result.thumbnail, if (result.liveStatus == "is_live") "LIVE" else "", Modifier.width(120.dp))
        Column(Modifier.weight(1f)) {
            Text(result.title, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.height(2.dp))
            val facts = listOfNotNull(
                result.channel.ifEmpty { null },
                result.duration.takeIf { it > 0 }?.let(::formatDuration),
                result.views.takeIf { it > 0 }?.let { "${NumberFormat.getIntegerInstance().format(it)} views" },
            )
            if (facts.isNotEmpty()) {
                Text(facts.joinToString(" · "), style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2)
            }
        }
        IconButton(onClick = { model.downloadResult(result, music) }) {
            Icon(Icons.Outlined.Download, contentDescription = "Download ${result.title}")
        }
    }
}
