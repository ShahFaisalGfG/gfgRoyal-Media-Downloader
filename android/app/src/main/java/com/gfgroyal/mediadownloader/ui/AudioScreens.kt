package com.gfgroyal.mediadownloader.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.SkipNext
import androidx.compose.material.icons.rounded.SkipPrevious
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.Player
import coil.compose.AsyncImage
import com.gfgroyal.kit.ArtworkBackdrop
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.kit.GlassSurface
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.mediadownloader.core.currentLine
import com.gfgroyal.mediadownloader.player.AudioState
import kotlinx.coroutines.delay

/** The mini player's height, which the scaffold keeps clear above the bottom bar. */
val MINI_PLAYER_HEIGHT = 56.dp

private val SPEEDS = listOf(0.75f to "0.75×", 1f to "1×", 1.25f to "1.25×", 1.5f to "1.5×", 2f to "2×")

/** A song's square cover (never the record: players keep the picture as it is). */
@Composable
private fun SquareCover(cover: Any?, modifier: Modifier, corner: Int = 12) {
    Box(modifier.clip(RoundedCornerShape(corner.dp)).background(MaterialTheme.colorScheme.surfaceVariant), contentAlignment = Alignment.Center) {
        if (cover != null && cover != "") {
            AsyncImage(cover, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
        } else {
            Icon(GfgIcons.Music, contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** The song playing, above the bottom bar: a tap opens the player; play, next, and stop are at hand. */
@Composable
fun MiniPlayer(state: AudioState, model: MainViewModel, onOpen: () -> Unit) {
    GlassSurface(
        Modifier.padding(horizontal = SCREEN_EDGE).fillMaxWidth().height(MINI_PLAYER_HEIGHT),
        shape = RoundedCornerShape(22.dp),
        shadow = 10.dp,
    ) {
        Row(
            Modifier.fillMaxSize().clickable(onClickLabel = "Open the player", onClick = onOpen).padding(start = 10.dp, end = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            SquareCover(state.cover, Modifier.size(40.dp), corner = 10)
            Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
                Text(state.title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                if (state.artist.isNotEmpty()) {
                    Text(state.artist, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
                }
            }
            IconButton(onClick = model.audio::toggle) {
                Icon(if (state.playing) Icons.Rounded.Pause else Icons.Rounded.PlayArrow, contentDescription = if (state.playing) "Pause" else "Play")
            }
            IconButton(onClick = model.audio::next) { Icon(Icons.Rounded.SkipNext, contentDescription = "Next song") }
            IconButton(onClick = model.audio::stop) { Icon(Icons.Rounded.Close, contentDescription = "Stop and close the player") }
        }
        // How far the song is, as a hairline along the bottom.
        val fraction = if (state.durationMs > 0) state.positionMs.toFloat() / state.durationMs else 0f
        Box(Modifier.align(Alignment.BottomStart).padding(horizontal = 22.dp).fillMaxWidth(fraction.coerceIn(0f, 1f)).height(2.dp)
            .background(MaterialTheme.colorScheme.primary))
    }
}

/**
 * The full player: the square cover over its own blurred colours, the seek bar, the controls, speed, the
 * lyrics' current line, and the queue. The wave fills the screen from under the controls to its edges, and the
 * lyrics and the queue lie on it. Back or a swipe down closes it; [onLyrics] opens the lyrics full screen.
 */
@Composable
fun AudioPlayerScreen(model: MainViewModel, onClose: () -> Unit, onLyrics: () -> Unit) {
    val state by model.audioState.collectAsStateWithLifecycle()
    val lyrics by model.lyrics.collectAsStateWithLifecycle()
    val library by model.library.collectAsStateWithLifecycle()
    var screen by remember { mutableStateOf<LayoutCoordinates?>(null) }
    // Where the controls end, which moves as the page scrolls. Unknown until the first layout.
    var controlsEnd by remember { mutableFloatStateOf(Float.NaN) }
    BackHandler(onBack = onClose)
    ArtworkBackdrop(rememberArtwork(state.cover), Modifier.fillMaxSize().onGloballyPositioned { screen = it }.pointerInput(Unit) { detectTapGestures { } }) {
        PlayingWave(state, top = { controlsEnd }, behindText = lyrics != null || state.queue.size > 1)
        Column(Modifier.fillMaxSize().statusBarsPadding().verticalScroll(rememberScrollState()).navigationBarsPadding().padding(horizontal = 24.dp)) {
            Row(Modifier.fillMaxWidth().swipeDownToClose(onClose), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = onClose) { Icon(Icons.Rounded.KeyboardArrowDown, contentDescription = "Close the player") }
                Text("Now playing", style = MaterialTheme.typography.titleSmall, textAlign = TextAlign.Center, modifier = Modifier.weight(1f))
                SpeedButton(state.speed, model.audio::setSpeed)
                if (lyrics != null) {
                    IconButton(onClick = onLyrics) { Icon(LyricsIcon, contentDescription = "Lyrics, full screen") }
                }
            }
            Spacer(Modifier.height(12.dp))
            SquareCover(state.cover, Modifier.fillMaxWidth().aspectRatio(1f).shadow(24.dp, RoundedCornerShape(28.dp)), corner = 28)
            Spacer(Modifier.height(24.dp))
            Text(state.title, style = MaterialTheme.typography.headlineSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
            if (state.artist.isNotEmpty()) {
                Text(state.artist, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Spacer(Modifier.height(12.dp))
            SeekBar(state, model)
            Controls(state, model, Modifier.onGloballyPositioned { controls ->
                screen?.takeIf { it.isAttached }?.let { controlsEnd = it.localPositionOf(controls, Offset(0f, controls.size.height.toFloat())).y }
            })
            Spacer(Modifier.height(WAVE_ROOM))
            when (val words = lyrics) {
                is SongLyrics.Timed -> {
                    val at = currentLine(words.cues, state.positionMs / 1000.0)
                    LyricsPreview(words.cues.getOrNull(at)?.text ?: words.cues.first().text, words.cues.getOrNull(at + 1)?.text.orEmpty(), onLyrics)
                }
                is SongLyrics.Plain -> LyricsPreview(words.text.lineSequence().firstOrNull().orEmpty(), words.text.lineSequence().drop(1).firstOrNull().orEmpty(), onLyrics)
                null -> Unit
            }
            if (state.queue.size > 1) {
                Text("Up next", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 24.dp, bottom = 8.dp))
                val byId = remember(library) { library.associateBy { it.id } }
                state.queue.forEachIndexed { index, song ->
                    val duration = byId[song.id]?.durationMs ?: 0
                    val playing = index == state.index
                    Row(
                        Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).clickable(onClickLabel = "Play ${song.title}") { model.audio.skipTo(index) }
                            .padding(vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        SquareCover(rememberPicture(song.artwork, song.uri, "audio"), Modifier.size(48.dp), corner = 10)
                        Text(song.title, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis,
                            color = if (playing) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
                            modifier = Modifier.weight(1f).padding(horizontal = 12.dp))
                        if (duration > 0) {
                            Text(formatDuration(duration / 1000.0), style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

/** The seek bar and the times beside it; dragging previews the time and seeks on release. */
@Composable
private fun SeekBar(state: AudioState, model: MainViewModel) {
    var dragging by remember { mutableStateOf(false) }
    var dragged by remember { mutableFloatStateOf(0f) }
    val duration = state.durationMs.coerceAtLeast(1)
    val shown = if (dragging) dragged else state.positionMs.toFloat() / duration
    SeekSlider(
        value = shown,
        onMove = { dragging = true; dragged = it },
        onDone = { model.audio.seekTo((dragged * duration).toLong()); dragging = false },
        label = "Position in the song",
    )
    Row(Modifier.fillMaxWidth()) {
        Text(clockOf((shown * duration).toLong()), style = MaterialTheme.typography.labelMedium, modifier = Modifier.weight(1f))
        Text(clockOf(state.durationMs), style = MaterialTheme.typography.labelMedium)
    }
}

/** "3:07" for a time in milliseconds. */
fun clockOf(ms: Long): String {
    val seconds = (ms / 1000).coerceAtLeast(0)
    return if (seconds >= 3600) "%d:%02d:%02d".format(seconds / 3600, seconds % 3600 / 60, seconds % 60) else "%d:%02d".format(seconds / 60, seconds % 60)
}

/** Shuffle, previous, play or pause, next, and repeat (off, all, one). */
@Composable
private fun Controls(state: AudioState, model: MainViewModel, modifier: Modifier = Modifier) {
    val scheme = MaterialTheme.colorScheme
    Row(modifier.fillMaxWidth().padding(vertical = 8.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = { model.audio.setShuffle(!state.shuffle) }) {
            Icon(ShuffleIcon, contentDescription = if (state.shuffle) "Shuffle is on" else "Shuffle is off",
                tint = if (state.shuffle) scheme.primary else scheme.onSurfaceVariant)
        }
        IconButton(onClick = model.audio::previous) { Icon(Icons.Rounded.SkipPrevious, contentDescription = "Previous song", modifier = Modifier.size(32.dp)) }
        FilledIconButton(onClick = model.audio::toggle, modifier = Modifier.size(76.dp),
            colors = IconButtonDefaults.filledIconButtonColors(containerColor = scheme.primary, contentColor = scheme.onPrimary)) {
            Icon(if (state.playing) Icons.Rounded.Pause else Icons.Rounded.PlayArrow, contentDescription = if (state.playing) "Pause" else "Play",
                modifier = Modifier.size(40.dp))
        }
        IconButton(onClick = model.audio::next) { Icon(Icons.Rounded.SkipNext, contentDescription = "Next song", modifier = Modifier.size(32.dp)) }
        IconButton(onClick = model.audio::cycleRepeat) {
            val (icon, label) = when (state.repeat) {
                Player.REPEAT_MODE_ONE -> RepeatOneIcon to "Repeat this song"
                Player.REPEAT_MODE_ALL -> RepeatIcon to "Repeat the queue"
                else -> RepeatIcon to "Repeat is off"
            }
            Icon(icon, contentDescription = label, tint = if (state.repeat == Player.REPEAT_MODE_OFF) scheme.onSurfaceVariant else scheme.primary)
        }
    }
}

/** The current lyric line and the next one, dimmed; a tap opens the lyrics full screen. */
@Composable
private fun LyricsPreview(line: String, next: String, onOpen: () -> Unit) {
    TintedCard(Modifier.fillMaxWidth().padding(top = 20.dp), onClick = onOpen, onClickLabel = "Open the lyrics full screen") {
        Column(Modifier.padding(18.dp)) {
            Text("Lyrics", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.height(8.dp))
            Text(line, style = MaterialTheme.typography.titleLarge)
            if (next.isNotEmpty()) Text(next, style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** The speed as a small pill ("1\u00d7") that opens the choices. */
@Composable
private fun SpeedButton(speed: Float, onPick: (Float) -> Unit) {
    var open by remember { mutableStateOf(false) }
    val shown = SPEEDS.minByOrNull { kotlin.math.abs(it.first - speed) }!!
    Box {
        Box(
            Modifier.padding(horizontal = 4.dp).clip(RoundedCornerShape(50)).background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.7f))
                .clickable(onClickLabel = "Change the speed") { open = true }.padding(horizontal = 12.dp, vertical = 6.dp)
                .semantics { contentDescription = "Speed ${shown.second}" },
        ) {
            Text(shown.second, style = MaterialTheme.typography.labelLarge)
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            SPEEDS.forEach { (value, label) -> MenuItem(if (value == shown.first) "\u2713  $label" else label, { open = false }) { onPick(value) } }
        }
    }
}

/** One ripple of the liquid: how many crests across the width, how fast it runs (a whole number, so the loop is seamless), and its share of the height. */
private class Ripple(val crests: Float, val speed: Int, val share: Float, val offset: Float)

/** The part of the page that shows the wave's crests alone, before the lyrics or the queue. */
private val WAVE_ROOM = 76.dp

/**
 * A liquid wave from under the controls ([top]) to the screen's sides and foot: one filled surface of a few ripples shaped for the song (the same
 * each time it plays) in the accent colour. It runs while the song plays, settles when it is paused, and
 * stays still when motion is off. It is decoration: drawn to suit the song, not measured from the audio,
 * and it shows no progress (the seek bar above does). [behindText] keeps it faint, so words on it stay readable.
 */
@Composable
private fun BoxScope.PlayingWave(state: AudioState, top: () -> Float, behindText: Boolean) {
    val scheme = MaterialTheme.colorScheme
    val motion = GfgTheme.effects.motion
    val ripples = remember(state.itemId) {
        val random = kotlin.random.Random(state.itemId ?: 0L)
        listOf(
            Ripple(1.2f + random.nextFloat(), 1, 0.55f, random.nextFloat() * 6.28f),
            Ripple(2.4f + random.nextFloat() * 1.5f, -1, 0.3f, random.nextFloat() * 6.28f),
            Ripple(4.5f + random.nextFloat() * 2f, 2, 0.15f, random.nextFloat() * 6.28f),
        )
    }
    val time by if (state.playing && motion) {
        rememberInfiniteTransition(label = "wave").animateFloat(0f, (2 * Math.PI).toFloat(),
            infiniteRepeatable(tween(2600, easing = LinearEasing)), label = "flow")
    } else {
        remember { mutableFloatStateOf(0f) }
    }
    // A calm surface while paused; the change itself eases unless motion is off.
    val swell by animateFloatAsState(
        if (state.playing) 1f else 0.35f, if (motion) tween(600) else snap(), label = "swell")
    val strength = if (behindText) 0.3f else 0.85f
    Canvas(Modifier.matchParentSize()) {
        val start = top()
        if (start.isNaN() || start >= size.height) return@Canvas
        val height = WAVE_ROOM.toPx() / 3
        val amplitude = height * swell
        val level = start + 8.dp.toPx() + height
        val liquid = Path().apply {
            moveTo(0f, size.height)
            var x = 0f
            while (x <= size.width + 3f) {
                val at = x.coerceAtMost(size.width)
                lineTo(at, level - amplitude * ripples.sumOf { ripple ->
                    kotlin.math.sin(ripple.crests * 2 * Math.PI * at / size.width + ripple.speed * time + ripple.offset) * ripple.share
                }.toFloat())
                x += 3f
            }
            lineTo(size.width, size.height)
            close()
        }
        drawPath(liquid, Brush.verticalGradient(
            listOf(scheme.primary.copy(alpha = strength), scheme.primary.copy(alpha = strength * 0.3f)), startY = level - height))
    }
}

/** A downward swipe on this area closes the screen it heads. */
private fun Modifier.swipeDownToClose(onClose: () -> Unit): Modifier = pointerInput(onClose) {
    var travelled = 0f
    detectVerticalDragGestures(
        onDragStart = { travelled = 0f },
        onVerticalDrag = { _, amount -> travelled += amount },
        onDragEnd = { if (travelled > 120.dp.toPx()) onClose() },
    )
}

/** Room above the first line and below the last, so either can sit mid-screen. */
private val LYRICS_PAD = 220.dp

/** How long a hand-scroll pauses following the song before the lyrics follow it again. */
private const val FOLLOW_AGAIN_MS = 4_000L

/**
 * The lyrics full screen: the current line large and in full colour, the rest dimmed, kept near the
 * middle as the song goes on; a tap on a line seeks there. Scrolling by hand stops the following until
 * "Back to current line" or a few seconds pass. Plain lyrics (no times) show as a page. The screen
 * stays awake while it shows.
 */
@Composable
fun LyricsScreen(model: MainViewModel, onClose: () -> Unit) {
    val state by model.audioState.collectAsStateWithLifecycle()
    val lyrics by model.lyrics.collectAsStateWithLifecycle()
    BackHandler(onBack = onClose)
    val view = LocalView.current
    DisposableEffect(view) {
        view.keepScreenOn = true
        onDispose { view.keepScreenOn = false }
    }
    ArtworkBackdrop(rememberArtwork(state.cover), Modifier.fillMaxSize().pointerInput(Unit) { detectTapGestures { } }) {
        Column(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Row(Modifier.fillMaxWidth().swipeDownToClose(onClose).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = onClose) { Icon(Icons.Rounded.KeyboardArrowDown, contentDescription = "Close the lyrics") }
                Column(Modifier.weight(1f)) {
                    Text(state.title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    if (state.artist.isNotEmpty()) Text(state.artist, style = MaterialTheme.typography.bodySmall, maxLines = 1)
                }
            }
            Box(Modifier.weight(1f).fillMaxWidth()) {
                when (val words = lyrics) {
                    is SongLyrics.Timed -> TimedLyrics(words, state, model)
                    is SongLyrics.Plain -> Text(words.text, style = MaterialTheme.typography.titleLarge,
                        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp))
                    null -> Text("This song has no lyrics.", modifier = Modifier.align(Alignment.Center))
                }
            }
            GlassSurface(Modifier.padding(16.dp).fillMaxWidth(), shape = RoundedCornerShape(24.dp)) {
                Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp)) {
                    SeekBar(state, model)
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceEvenly, verticalAlignment = Alignment.CenterVertically) {
                        IconButton(onClick = model.audio::previous) { Icon(Icons.Rounded.SkipPrevious, contentDescription = "Previous song") }
                        FilledIconButton(onClick = model.audio::toggle, modifier = Modifier.size(56.dp)) {
                            Icon(if (state.playing) Icons.Rounded.Pause else Icons.Rounded.PlayArrow, contentDescription = if (state.playing) "Pause" else "Play")
                        }
                        IconButton(onClick = model.audio::next) { Icon(Icons.Rounded.SkipNext, contentDescription = "Next song") }
                    }
                }
            }
        }
    }
}

@Composable
private fun TimedLyrics(words: SongLyrics.Timed, state: AudioState, model: MainViewModel) {
    val cues = words.cues
    val current = currentLine(cues, state.positionMs / 1000.0)
    val list = rememberLazyListState()
    var following by remember { mutableStateOf(true) }
    var touches by remember { mutableIntStateOf(0) }
    var moving by remember { mutableStateOf(false) }
    val motion = GfgTheme.effects.motion
    val density = LocalDensity.current
    val lineHalf = with(density) { 28.dp.roundToPx() }
    val padTop = with(density) { LYRICS_PAD.roundToPx() }
    // A scroll the app didn't make is the owner's hand: stop following for a while.
    LaunchedEffect(list.isScrollInProgress) {
        if (list.isScrollInProgress && !moving) {
            following = false
            touches++
        }
    }
    LaunchedEffect(touches) {
        if (touches == 0) return@LaunchedEffect
        delay(FOLLOW_AGAIN_MS)
        following = true
    }
    LaunchedEffect(current, following) {
        if (!following || current < 0) return@LaunchedEffect
        // The list's top padding already sits above the first line, so the line lands mid-screen.
        val offset = padTop + lineHalf - list.layoutInfo.viewportSize.height / 2
        moving = true
        if (motion) list.animateScrollToItem(current, offset) else list.scrollToItem(current, offset)
        moving = false
    }
    // TalkBack reads each new line once, without interrupting.
    Box(Modifier.size(1.dp).semantics {
        liveRegion = LiveRegionMode.Polite
        contentDescription = cues.getOrNull(current)?.text.orEmpty()
    })
    LazyColumn(state = list, modifier = Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = 28.dp, vertical = LYRICS_PAD),
        verticalArrangement = Arrangement.spacedBy(18.dp)) {
        itemsIndexed(cues) { index, cue ->
            val now = index == current
            val colour by animateColorAsState(
                if (now) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurface.copy(alpha = 0.38f),
                if (motion) com.gfgroyal.kit.GfgMotion.fade(250) else snap(), label = "line",
            )
            Text(
                cue.text.ifEmpty { "♪" },
                style = if (now) MaterialTheme.typography.headlineMedium else MaterialTheme.typography.titleLarge,
                color = colour,
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
                    .clickable(onClickLabel = "Play from this line") { model.audio.seekTo((cue.start * 1000).toLong()); following = true },
            )
        }
    }
    AnimatedVisibility(!following, enter = fadeIn(), exit = fadeOut(), modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp)) {
        Box(Modifier.fillMaxWidth().fillMaxHeight(), contentAlignment = Alignment.BottomCenter) {
            PillButton("Back to current line", { following = true }, kind = PillKind.Primary)
        }
    }
}
