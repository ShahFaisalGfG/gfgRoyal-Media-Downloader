package com.gfgroyal.mediadownloader.player

import android.content.Context
import android.media.AudioManager
import androidx.activity.compose.BackHandler
import androidx.annotation.OptIn
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.AspectRatio
import androidx.compose.material.icons.outlined.Audiotrack
import androidx.compose.material.icons.outlined.ClosedCaption
import androidx.compose.material.icons.outlined.Fullscreen
import androidx.compose.material.icons.outlined.FullscreenExit
import androidx.compose.material.icons.outlined.HighQuality
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.LockOpen
import androidx.compose.material.icons.outlined.Pause
import androidx.compose.material.icons.outlined.PictureInPictureAlt
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.SkipNext
import androidx.compose.material.icons.outlined.SkipPrevious
import androidx.compose.material.icons.outlined.Speed
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toAndroidRect
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.roundToIntRect
import androidx.compose.ui.unit.toSize
import androidx.compose.ui.viewinterop.AndroidView
import androidx.media3.common.C
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.AspectRatioFrameLayout
import androidx.media3.ui.PlayerView
import androidx.media3.ui.SubtitleView
import com.gfgroyal.kit.AuroraBackground
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.mediadownloader.core.pictureHeight
import com.gfgroyal.mediadownloader.core.volumePercent
import com.gfgroyal.mediadownloader.core.volumeStep
import com.gfgroyal.mediadownloader.ui.MenuItem
import com.gfgroyal.mediadownloader.ui.SeekSlider
import com.gfgroyal.mediadownloader.ui.clockOf
import kotlinx.coroutines.delay

/** How long the controls stay after the last touch. */
private const val CONTROLS_MS = 3_500L
private const val SKIP_MS = 10_000L
private val SPEEDS = listOf(0.5f, 0.75f, 1f, 1.25f, 1.5f, 1.75f, 2f)

/** How far from the bottom subtitles sit while the controls show: over the seek bar, which is a bigger share of a small picture. */
private const val SUBTITLES_ABOVE_CONTROLS = 0.2f
private const val SUBTITLES_ABOVE_SMALL_CONTROLS = 0.28f

/** A window on its side and lower than this has no room for the queue: the picture fills it. */
private val QUEUE_NEEDS = 480.dp

/** A picture narrower than this gets the small controls. */
private val SMALL_CONTROLS = 480.dp
private val QUEUE_WIDTH = 360.dp

/**
 * The player's window: the picture at the top with the queue under it (beside it on a tablet held on its
 * side), or the picture alone in full screen and picture-in-picture.
 */
@Composable
fun VideoScreen(activity: VideoPlayerActivity, player: ExoPlayer) {
    val window = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.toSize().toDpSize() }
    val onItsSide = window.width > window.height
    val filled = onItsSide && window.height < QUEUE_NEEDS
    val full = activity.inPip || activity.fullScreen || filled
    // In split screen the window's shape isn't the player's to change.
    val canLeave = activity.fullScreen || (filled && !activity.isInMultiWindowMode)
    val dark = GfgTheme.colors.dark
    LaunchedEffect(full, dark) { activity.showBars(show = !full, dark = dark) }
    BackHandler { if (canLeave) activity.leaveFullScreen() else activity.finish() }

    val bars = if (full) WindowInsets(0) else WindowInsets.systemBars.union(WindowInsets.displayCutout).only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal)
    BoxWithConstraints(Modifier.fillMaxSize().background(Color.Black).windowInsetsPadding(bars)) {
        val width = if (onItsSide && !full) maxWidth - QUEUE_WIDTH else maxWidth
        val height = if (full) maxHeight else pictureHeight(width.value, maxHeight.value, activity.aspect).dp
        if (!full) {
            AuroraBackground(Modifier.fillMaxSize(), still = true) {
                if (onItsSide) {
                    NowPlaying(activity, Modifier.padding(top = height).width(width))
                    VideoQueue(activity, Modifier.fillMaxSize().padding(start = width))
                } else {
                    Column(Modifier.fillMaxSize().padding(top = height)) {
                        NowPlaying(activity)
                        VideoQueue(activity, Modifier.weight(1f))
                    }
                }
            }
        }
        // Always the same place in the layout, so the picture goes on as it grows and shrinks.
        Box(Modifier.size(width, height).background(Color.Black).onGloballyPositioned { activity.pictureAt(it.boundsInWindow().roundToIntRect().toAndroidRect()) }) {
            Picture(activity, player, full = full, small = width < SMALL_CONTROLS, canLeave = canLeave)
        }
    }
}

/**
 * The picture, gestures over it (tap shows the controls, double-tap a side skips 10 seconds; in full
 * screen a vertical swipe on the left sets brightness and on the right the volume, and a pinch fills or
 * fits the screen), and the controls, which a lock button can hide in full screen until it is tapped again.
 */
@OptIn(UnstableApi::class)
@Composable
private fun Picture(activity: VideoPlayerActivity, player: ExoPlayer, full: Boolean, small: Boolean, canLeave: Boolean) {
    val context = LocalContext.current
    val audio = remember { context.getSystemService(Context.AUDIO_SERVICE) as AudioManager }
    var shown by remember { mutableStateOf(true) }
    var touches by remember { mutableIntStateOf(0) }
    val locked = activity.locked
    var wantsFill by remember { mutableStateOf(false) }
    val fill = wantsFill && full
    var hint by remember { mutableStateOf("") }
    var hintTouch by remember { mutableIntStateOf(0) }
    // While a menu is open the controls stay, so the menu doesn't vanish mid-choice.
    var menuOpen by remember { mutableStateOf(false) }
    fun poke() { touches++ }
    LaunchedEffect(touches, activity.playing, menuOpen) {
        if (!activity.playing || menuOpen) return@LaunchedEffect
        delay(CONTROLS_MS)
        shown = false
    }
    LaunchedEffect(hintTouch) {
        delay(900)
        hint = ""
    }

    Box(Modifier.fillMaxSize()) {
        AndroidView(
            factory = { PlayerView(it).apply { useController = false; this.player = player } },
            update = {
                it.keepScreenOn = activity.playing
                it.resizeMode = if (fill) AspectRatioFrameLayout.RESIZE_MODE_ZOOM else AspectRatioFrameLayout.RESIZE_MODE_FIT
                it.subtitleView?.setBottomPaddingFraction(
                    when {
                        !shown || locked -> SubtitleView.DEFAULT_BOTTOM_PADDING_FRACTION
                        full -> SUBTITLES_ABOVE_CONTROLS
                        else -> SUBTITLES_ABOVE_SMALL_CONTROLS
                    },
                )
            },
            modifier = Modifier.fillMaxSize(),
        )
        if (activity.inPip) return@Box
        if (activity.failed) {
            Text("This video can't be played", color = Color.White, style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.align(Alignment.TopCenter).padding(top = 64.dp))
        }
        // Gestures; while locked, a tap only shows the lock button.
        Box(
            Modifier.fillMaxSize()
                .semantics {
                    onClick(if (shown) "Hide the controls" else "Show the controls") { shown = !shown; poke(); true }
                }
                .pointerInput(locked) {
                    detectTapGestures(
                        onTap = { shown = !shown; poke() },
                        onDoubleTap = { at ->
                            if (locked) return@detectTapGestures
                            val forward = at.x > size.width / 2
                            player.seekTo((player.currentPosition + if (forward) SKIP_MS else -SKIP_MS).coerceAtLeast(0))
                            hint = if (forward) "+10 s" else "−10 s"
                            hintTouch++
                        },
                    )
                }
                .pointerInput(locked, full) {
                    if (locked || !full) return@pointerInput
                    var left = true
                    var level = 0f
                    detectVerticalDragGestures(
                        onDragStart = {
                            left = it.x < size.width / 2
                            level = audio.getStreamVolume(AudioManager.STREAM_MUSIC).toFloat()
                        },
                        onVerticalDrag = { _, amount ->
                            val step = -amount / size.height
                            if (left) {
                                val next = activity.brightness() + step
                                activity.setBrightness(next)
                                hint = "Brightness ${(next.coerceIn(0f, 1f) * 100).toInt()}%"
                            } else {
                                val max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
                                level = (level + step * max * 1.5f).coerceIn(0f, max.toFloat())
                                audio.setStreamVolume(AudioManager.STREAM_MUSIC, volumeStep(level, max), 0)
                                // What the phone took, which can be less than asked (a headphone limit).
                                hint = "Volume ${volumePercent(audio.getStreamVolume(AudioManager.STREAM_MUSIC), max)}%"
                            }
                            hintTouch++
                        },
                    )
                }
                .pointerInput(locked, full) {
                    if (locked || !full) return@pointerInput
                    // Two fingers apart fill the screen, together fit the whole picture.
                    awaitEachGesture {
                        awaitFirstDown(requireUnconsumed = false)
                        var zoom = 1f
                        do {
                            val event = awaitPointerEvent()
                            if (event.changes.size >= 2) zoom *= event.calculateZoom()
                        } while (event.changes.any { it.pressed })
                        if (zoom > 1.15f && !wantsFill) { wantsFill = true; hint = "Fill the screen"; hintTouch++ }
                        if (zoom < 0.87f && wantsFill) { wantsFill = false; hint = "Fit the picture"; hintTouch++ }
                    }
                },
        )
        // The lock is there for stray touches, and a swipe from the edge is one.
        BackHandler(locked) { shown = true; poke() }
        if (hint.isNotEmpty()) {
            Text(hint, color = Color.White, style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.align(Alignment.Center).clip(RoundedCornerShape(50)).background(Color.Black.copy(alpha = 0.6f))
                    .padding(horizontal = 20.dp, vertical = 10.dp))
        }
        AnimatedVisibility(shown, enter = fadeIn(), exit = fadeOut(), modifier = Modifier.fillMaxSize()) {
            if (locked) {
                Box(Modifier.fillMaxSize().safeDrawingPadding()) {
                    Round(Icons.Outlined.Lock, "Unlock the controls", Modifier.align(Alignment.CenterStart)) { activity.lock(false); poke() }
                }
            } else {
                CompositionLocalProvider(LocalSmallControls provides small) {
                    Controls(activity, player, full, canLeave, fill, onFill = { wantsFill = !wantsFill; poke() }, poke = ::poke, onMenu = { menuOpen = it; poke() })
                }
            }
        }
    }
}

/** Whether the controls lie on a small picture, where the buttons stand closer together. */
private val LocalSmallControls = staticCompositionLocalOf { false }

@Composable
private fun Round(icon: ImageVector, label: String, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val look = if (LocalSmallControls.current) modifier else modifier.padding(8.dp).clip(RoundedCornerShape(50)).background(Color.Black.copy(alpha = 0.45f))
    IconButton(onClick = onClick, modifier = look) { Icon(icon, contentDescription = label, tint = Color.White) }
}

@Composable
private fun Controls(
    activity: VideoPlayerActivity,
    player: ExoPlayer,
    full: Boolean,
    canLeave: Boolean,
    fill: Boolean,
    onFill: () -> Unit,
    poke: () -> Unit,
    onMenu: (Boolean) -> Unit,
) {
    val small = LocalSmallControls.current
    val edge = if (small) 4.dp else 8.dp
    Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.35f)).then(if (full) Modifier.safeDrawingPadding() else Modifier)) {
        Row(Modifier.fillMaxWidth().align(Alignment.TopStart).padding(edge), verticalAlignment = Alignment.CenterVertically) {
            Round(Icons.AutoMirrored.Outlined.ArrowBack, if (canLeave) "Leave full screen" else "Close the video") {
                if (canLeave) activity.leaveFullScreen() else activity.finish()
            }
            // Over the queue the title is under the picture.
            Text(if (full) activity.current?.title.orEmpty() else "", color = Color.White, style = MaterialTheme.typography.titleMedium, maxLines = 1,
                overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).padding(horizontal = 8.dp))
            MenuButton(Icons.Outlined.Speed, "Speed, now ${activity.speed}×", onMenu) { close ->
                SPEEDS.forEach { value ->
                    MenuItem(if (value == activity.speed) "✓  ${value}×" else "${value}×", close) { activity.changeSpeed(value) }
                }
            }
            // Subtitles, audio, and video tracks are always at hand; a video with one track says so.
            val subtitles = activity.choices(C.TRACK_TYPE_TEXT)
            MenuButton(Icons.Outlined.ClosedCaption, "Subtitles", onMenu) { close ->
                if (subtitles.isEmpty()) {
                    MenuItem("No subtitles in this video", close) {}
                } else {
                    MenuItem((if (subtitles.none { it.selected }) "\u2713  " else "") + "Off", close) { activity.choose(C.TRACK_TYPE_TEXT, null) }
                    subtitles.forEach { choice -> MenuItem((if (choice.selected) "\u2713  " else "") + choice.label, close) { activity.choose(C.TRACK_TYPE_TEXT, choice) } }
                }
            }
            TrackMenu(activity, C.TRACK_TYPE_AUDIO, Icons.Outlined.Audiotrack, "Audio track", "One audio track", onMenu)
            TrackMenu(activity, C.TRACK_TYPE_VIDEO, Icons.Outlined.HighQuality, "Video track", "One video track", onMenu)
            Round(Icons.Outlined.PictureInPictureAlt, "Picture in picture") { activity.enterPip() }
        }
        Row(Modifier.align(Alignment.Center), horizontalArrangement = Arrangement.spacedBy(28.dp), verticalAlignment = Alignment.CenterVertically) {
            if (activity.hasPrevious()) Round(Icons.Outlined.SkipPrevious, "Previous video") { activity.previous(); poke() }
            FilledIconButton(onClick = { if (player.isPlaying) player.pause() else activity.play(); poke() }, modifier = Modifier.size(if (small) 56.dp else 76.dp)) {
                Icon(if (activity.playing) Icons.Outlined.Pause else Icons.Outlined.PlayArrow, contentDescription = if (activity.playing) "Pause" else "Play",
                    modifier = Modifier.size(if (small) 32.dp else 40.dp))
            }
            if (activity.hasNext()) Round(Icons.Outlined.SkipNext, "Next video") { activity.next(); poke() }
        }
        var dragging by remember { mutableStateOf(false) }
        var dragged by remember { mutableFloatStateOf(0f) }
        val duration = activity.durationMs.coerceAtLeast(1)
        val at = if (dragging) dragged else activity.positionMs.toFloat() / duration
        Row(Modifier.fillMaxWidth().align(Alignment.BottomStart).padding(start = 16.dp, end = edge, bottom = if (small) 0.dp else 8.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Text(clockOf((at * duration).toLong()), color = Color.White, style = MaterialTheme.typography.labelMedium)
            SeekSlider(
                value = at,
                onMove = { dragging = true; dragged = it; poke() },
                onDone = { player.seekTo((dragged * duration).toLong()); dragging = false },
                label = "Position in the video",
                modifier = Modifier.weight(1f).padding(horizontal = 12.dp),
                trackColor = Color.White.copy(alpha = 0.3f),
            )
            Text(clockOf(activity.durationMs), color = Color.White, style = MaterialTheme.typography.labelMedium)
            if (full) {
                Round(Icons.Outlined.AspectRatio, if (fill) "Fit the picture" else "Fill the screen", onClick = onFill)
                Round(Icons.Outlined.LockOpen, "Lock the controls") { activity.lock(true); poke() }
                if (canLeave) Round(Icons.Outlined.FullscreenExit, "Leave full screen") { activity.leaveFullScreen(); poke() }
            } else {
                Round(Icons.Outlined.Fullscreen, "Full screen") { activity.enterFullScreen(); poke() }
            }
        }
    }
}

/** A menu of one kind of track (audio or video), each with a tick on the one playing. */
@Composable
private fun TrackMenu(activity: VideoPlayerActivity, type: Int, icon: ImageVector, label: String, single: String, onMenu: (Boolean) -> Unit) {
    val tracks = activity.choices(type)
    MenuButton(icon, label, onMenu) { close ->
        if (tracks.size <= 1) {
            MenuItem(tracks.firstOrNull()?.let { "\u2713  ${it.label}" } ?: single, close) {}
        } else {
            tracks.forEach { choice -> MenuItem((if (choice.selected) "\u2713  " else "") + choice.label, close) { activity.choose(type, choice) } }
        }
    }
}

/** A round icon button that opens a menu; [onMenu] hears it open and close, and [items] get a way to close it. */
@Composable
private fun MenuButton(icon: ImageVector, label: String, onMenu: (Boolean) -> Unit, items: @Composable (close: () -> Unit) -> Unit) {
    var open by remember { mutableStateOf(false) }
    fun show(value: Boolean) { open = value; onMenu(value) }
    Box {
        Round(icon, label) { show(true) }
        DropdownMenu(expanded = open, onDismissRequest = { show(false) }) { items { show(false) } }
    }
}
