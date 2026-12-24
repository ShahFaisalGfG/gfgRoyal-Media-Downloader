package com.gfgroyal.mediadownloader.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.core.graphics.drawable.toBitmap
import coil.imageLoader
import coil.request.ImageRequest
import coil.request.SuccessResult

/** The longest side the artwork backdrop needs: it is blurred or reduced to one colour anyway. */
private const val BACKDROP_SIZE = 256

/**
 * A thumbnail as a small software bitmap for the kit's ArtworkBackdrop (blurred, or read for its main
 * colour); null while it loads, when [url] is empty, or when it can't be fetched. Coil's cache serves the
 * picture the card already shows.
 */
@Composable
fun rememberArtwork(source: Any?): ImageBitmap? {
    val context = LocalContext.current
    val artwork by produceState<ImageBitmap?>(null, source) {
        if (source == null || source == "") {
            value = null
            return@produceState
        }
        val request = ImageRequest.Builder(context).data(source).size(BACKDROP_SIZE).allowHardware(false).build()
        val result = context.imageLoader.execute(request) as? SuccessResult ?: return@produceState
        value = result.drawable.toBitmap().asImageBitmap()
    }
    return artwork
}
