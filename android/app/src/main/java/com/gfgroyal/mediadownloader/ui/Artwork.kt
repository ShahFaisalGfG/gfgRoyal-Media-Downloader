package com.gfgroyal.mediadownloader.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.core.graphics.drawable.toBitmap
import coil.imageLoader
import coil.request.CachePolicy
import coil.request.ImageRequest
import coil.request.SuccessResult

/** The longest side the artwork backdrop needs: it is blurred or reduced to one colour anyway. */
private const val BACKDROP_SIZE = 256

/** The picture of a download for a vault, for Coil: kept in memory, never in the cache on disk. */
@Composable
fun rememberSecretPicture(url: String): Any {
    val context = LocalContext.current
    return remember(url) { if (url.isEmpty()) url else ImageRequest.Builder(context).data(url).keeping(secret = true).build() }
}

private fun ImageRequest.Builder.keeping(secret: Boolean) = apply { if (secret) diskCachePolicy(CachePolicy.DISABLED) }

/**
 * A thumbnail as a small software bitmap for the kit's ArtworkBackdrop (blurred, or read for its main
 * colour); null while it loads, when [url] is empty, or when it can't be fetched. Coil's cache serves the
 * picture the card already shows. A [secret] one never goes into the cache on disk.
 */
@Composable
fun rememberArtwork(source: Any?, secret: Boolean = false): ImageBitmap? {
    val context = LocalContext.current
    val artwork by produceState<ImageBitmap?>(null, source) {
        if (source == null || source == "") {
            value = null
            return@produceState
        }
        val request = ImageRequest.Builder(context).data(source).keeping(secret).size(BACKDROP_SIZE).allowHardware(false).build()
        val result = context.imageLoader.execute(request) as? SuccessResult ?: return@produceState
        // A picture without a size of its own can't be drawn into one.
        value = result.drawable.takeIf { it.intrinsicWidth > 0 && it.intrinsicHeight > 0 }?.toBitmap()?.asImageBitmap()
    }
    return artwork
}
