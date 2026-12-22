package com.gfgroyal.mediadownloader.ui

import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsDraggedAsState
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.GfgTheme

/**
 * The players' seek bar: a thin rounded track with a round thumb that grows while it is held. [value] is
 * the shown share of the song or video (0 to 1); [onMove] runs while it is dragged and [onDone] when it is let go.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SeekSlider(
    value: Float,
    onMove: (Float) -> Unit,
    onDone: () -> Unit,
    label: String,
    modifier: Modifier = Modifier,
    color: Color = MaterialTheme.colorScheme.primary,
    trackColor: Color = color.copy(alpha = 0.24f),
) {
    val touch = remember { MutableInteractionSource() }
    val dragged by touch.collectIsDraggedAsState()
    val pressed by touch.collectIsPressedAsState()
    val thumb by animateDpAsState(
        if (dragged || pressed) 22.dp else 18.dp, if (GfgTheme.effects.motion) tween(150) else snap(), label = "thumb")
    val colors = SliderDefaults.colors(
        thumbColor = color, activeTrackColor = color, inactiveTrackColor = trackColor,
    )
    Slider(
        value = value.coerceIn(0f, 1f),
        onValueChange = onMove,
        onValueChangeFinished = onDone,
        interactionSource = touch,
        colors = colors,
        modifier = modifier.semantics { contentDescription = label },
        thumb = {
            Box(Modifier.size(thumb).shadow(2.dp, CircleShape).background(color, CircleShape))
        },
        track = { state ->
            SliderDefaults.Track(
                sliderState = state,
                colors = colors,
                modifier = Modifier.height(4.dp),
                drawStopIndicator = null,
                thumbTrackGapSize = 0.dp,
            )
        },
    )
}
