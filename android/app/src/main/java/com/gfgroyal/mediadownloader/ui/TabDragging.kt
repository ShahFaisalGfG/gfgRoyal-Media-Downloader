package com.gfgroyal.mediadownloader.ui

import androidx.compose.foundation.gestures.detectDragGesturesAfterLongPress
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.LocalPinnableContainer
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.unit.dp
import androidx.compose.ui.zIndex

/** How large a card is while it is dragged. */
private const val LIFTED = 0.86f

/** Where a card lands on another: before or after it, or together with it. */
enum class Side { BEFORE, WITH, AFTER }

/** A place for a dragged card: beside or on the card or button with this [key]. */
data class Landing(val key: String, val side: Side)

/** Where on [spot] a finger is that carries a card; [mixes] when cards can be put together there. */
fun sideOf(spot: Rect, finger: Offset, mixes: Boolean): Side {
    val across = (finger.x - spot.left) / spot.width
    val edge = if (mixes) 0.2f else 0.5f
    return if (across < edge) Side.BEFORE else if (across >= 1f - edge) Side.AFTER else Side.WITH
}

/** The card of the list of tabs that is under the finger, and where it would land. */
@Stable
class TabDragging {
    var key by mutableStateOf<String?>(null)
        private set
    var landing by mutableStateOf<Landing?>(null)
        private set
    var finger by mutableStateOf(Offset.Zero)
        private set
    private var grip = Offset.Zero // where in the card it was taken
    private var moved = false
    private val spots = mutableMapOf<String, Rect>()
    private val buttons = mutableSetOf<String>()

    fun place(key: String, spot: Rect, button: Boolean) {
        spots[key] = spot
        if (button) buttons += key
    }

    fun leave(key: String) {
        spots -= key
        buttons -= key
    }

    fun take(key: String, at: Offset) {
        val home = spots[key] ?: return
        this.key = key
        grip = at
        finger = home.topLeft + at
        moved = false
    }

    fun carry(by: Offset, mixes: Boolean) {
        finger += by
        moved = true
        aim(mixes)
    }

    /** Find what is under the finger now; the cards may have moved below it. A button lies over the cards. */
    fun aim(mixes: Boolean) {
        val under = spots.keys.filter { it != key && finger in spots.getValue(it) }
        val over = under.firstOrNull { it in buttons } ?: under.firstOrNull()
        landing = over?.let { Landing(it, if (it in buttons) Side.WITH else sideOf(spots.getValue(it), finger, mixes)) }
    }

    /** How far the card is from where it stands. */
    fun shift(): Offset = spots[key]?.let { finger - grip - it.topLeft } ?: Offset.Zero

    /** The finger is up: where the card lands, or whether it was only held. */
    fun drop(onHeld: () -> Unit, onLanding: (Landing) -> Unit) {
        val to = landing
        val still = key != null && !moved
        cancel()
        if (still) onHeld() else to?.let(onLanding)
    }

    fun cancel() {
        key = null
        landing = null
    }
}

/** Makes this a place a card can be dropped on. */
fun Modifier.landingPlace(dragging: TabDragging, key: String, button: Boolean = false): Modifier = composed {
    DisposableEffect(key) { onDispose { dragging.leave(key) } }
    onGloballyPositioned { dragging.place(key, it.boundsInRoot(), button) }
}

/** The card with [key] follows the finger while it is dragged, and shows a mark when another would land on it. */
fun Modifier.dragged(dragging: TabDragging, key: String, mark: Color): Modifier = composed {
    val held = dragging.key == key
    // Its place in the list must stay while the list scrolls under it.
    val list = LocalPinnableContainer.current
    DisposableEffect(held) {
        val pin = if (held) list?.pin() else null
        onDispose { pin?.release() }
    }
    val side = dragging.landing?.takeIf { it.key == key }?.side
    zIndex(if (held) 2f else 0f).landingPlace(dragging, key).graphicsLayer {
        if (held) {
            val shift = dragging.shift()
            translationX = shift.x
            translationY = shift.y
            scaleX = LIFTED
            scaleY = LIFTED
            alpha = 0.9f
        } else if (side == Side.WITH) {
            scaleX = 0.94f
            scaleY = 0.94f
        }
    }.drawWithContent {
        drawContent()
        when (side) {
            Side.WITH -> drawRoundRect(mark.copy(alpha = 0.35f), cornerRadius = CornerRadius(24.dp.toPx()))
            Side.BEFORE, Side.AFTER -> {
                val bar = Size(4.dp.toPx(), size.height * 0.8f)
                val left = if (side == Side.BEFORE) -8.dp.toPx() else size.width + 4.dp.toPx()
                drawRoundRect(mark, Offset(left, size.height * 0.1f), bar, CornerRadius(bar.width / 2))
            }
            null -> Unit
        }
    }
}

/**
 * Holding this, the content of the card with [key], takes the card: [onHeld] when it is let go where it was,
 * [onLanding] when it is dropped. It belongs inside what makes the card clickable, whose click it prevents.
 */
fun Modifier.takesCard(dragging: TabDragging, key: String, moves: Boolean, mixes: Boolean, onHeld: () -> Unit, onLanding: (Landing) -> Unit): Modifier = composed {
    val haptics = LocalHapticFeedback.current
    val held by rememberUpdatedState(onHeld)
    val landed by rememberUpdatedState(onLanding)
    pointerInput(key, moves, mixes) {
        detectDragGesturesAfterLongPress(
            onDragStart = {
                haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                dragging.take(key, it)
            },
            onDragEnd = { dragging.drop({ held() }, { landed(it) }) },
            onDragCancel = dragging::cancel,
            onDrag = { change, by ->
                change.consume()
                // The movement is measured in the card, which is drawn smaller while it is held.
                if (moves) dragging.carry(by * LIFTED, mixes)
            },
        )
    }
}

/** Scroll the list while a card is held near the top or the bottom of its [bounds] in the window. */
@Composable
fun ScrollsWhileDragging(dragging: TabDragging, list: LazyGridState, bounds: () -> Rect, mixes: Boolean) {
    val density = LocalDensity.current
    LaunchedEffect(dragging.key != null) {
        if (dragging.key == null) return@LaunchedEffect
        val near = with(density) { 72.dp.toPx() }
        val step = with(density) { 9.dp.toPx() }
        while (true) {
            withFrameNanos { }
            val within = bounds()
            val by = when {
                dragging.finger.y < within.top + near -> -step
                dragging.finger.y > within.bottom - near -> step
                else -> 0f
            }
            // Only what is dragged, not what is held to be selected.
            if (by != 0f && dragging.landing != null && list.scrollBy(by) != 0f) dragging.aim(mixes)
        }
    }
}
