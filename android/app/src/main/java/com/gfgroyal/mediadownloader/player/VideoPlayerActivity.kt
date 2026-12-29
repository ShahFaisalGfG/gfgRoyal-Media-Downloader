package com.gfgroyal.mediadownloader.player

import android.app.PictureInPictureParams
import android.content.Context
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import android.graphics.Rect
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.util.Rational
import android.view.OrientationEventListener
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.lifecycleScope
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.Format
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.Player
import androidx.media3.common.TrackSelectionOverride
import androidx.media3.common.Tracks
import androidx.media3.common.VideoSize
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.session.MediaSession
import com.gfgroyal.kit.DOT
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.core.heldUpright
import com.gfgroyal.mediadownloader.core.keepPosition
import com.gfgroyal.mediadownloader.core.resumeFrom
import com.gfgroyal.mediadownloader.core.trackPreference
import com.gfgroyal.mediadownloader.data.isOutside
import java.util.Locale
import kotlin.math.roundToInt
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.sidecarFiles
import com.gfgroyal.mediadownloader.data.videoQueue
import com.gfgroyal.mediadownloader.ui.FilePictures
import com.gfgroyal.mediadownloader.ui.theme.MediaDownloaderTheme
import com.gfgroyal.mediadownloader.ui.turnTo
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/** One choice in the audio or subtitle menu: the track's group and index, and how it reads. */
data class TrackChoice(val group: Tracks.Group?, val index: Int, val label: String, val selected: Boolean)

/**
 * The built-in video player: the picture over the queue of the Library's videos, which play one after
 * another; full screen by its button or by turning the phone on its side; and picture-in-picture when
 * the owner leaves while it plays. Each video starts where it was left ([resumeFrom]); subtitles saved
 * beside it and the tracks inside it can be chosen. A media session lets Android's picture-in-picture
 * window and headset buttons control it.
 */
class VideoPlayerActivity : ComponentActivity() {
    private lateinit var player: ExoPlayer
    private var session: MediaSession? = null
    private val positions by lazy { getSharedPreferences(RESUME_PREFS, Context.MODE_PRIVATE) }

    internal var videos by mutableStateOf<List<LibraryItem>>(emptyList())
    internal var index by mutableIntStateOf(-1)
    internal var playing by mutableStateOf(false)
    internal var positionMs by mutableLongStateOf(0L)
    internal var durationMs by mutableLongStateOf(0L)
    internal var inPip by mutableStateOf(false)
    internal var tracks by mutableStateOf(Tracks.EMPTY)
    internal var speed by mutableFloatStateOf(1f)

    /** The playing video's width over its height; the last one's until the next is known, 0 before the first. */
    internal var aspect by mutableFloatStateOf(0f)
    internal var failed by mutableStateOf(false)

    /** Full screen by its button. A phone on its side is full screen without it. */
    internal var fullScreen by mutableStateOf(false)
    internal var locked by mutableStateOf(false)
    private var picture = Rect()

    /** How the phone is held: upright, or on its side; null until its sensor says. */
    private var upright: Boolean? = null
    private val pose by lazy {
        object : OrientationEventListener(this) {
            override fun onOrientationChanged(degrees: Int) {
                upright = heldUpright(degrees) ?: return
                followPhone()
            }
        }
    }

    val current: LibraryItem? get() = videos.getOrNull(index)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // The volume keys set the media volume while playback is paused too.
        volumeControlStream = AudioManager.STREAM_MUSIC
        WindowCompat.setDecorFitsSystemWindows(window, false)
        player = ExoPlayer.Builder(this)
            .setAudioAttributes(AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(), true)
            .setHandleAudioBecomingNoisy(true)
            .build()
        player.addListener(object : Player.Listener {
            override fun onEvents(player: Player, events: Player.Events) {
                playing = player.isPlaying
                durationMs = player.duration.takeIf { it > 0 } ?: durationMs
                tracks = player.currentTracks
                speed = player.playbackParameters.speed
                failed = player.playerError != null
                takeShape(player.videoSize)
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) setPictureInPictureParams(pipParams())
            }

            override fun onPlaybackStateChanged(playbackState: Int) {
                if (playbackState == Player.STATE_ENDED && hasNext() && app.settings.current.playerNext) next()
            }
        })
        session = MediaSession.Builder(this, player).setId("video").build()
        applyPreferences()
        // Made anew (the phone's theme changed, say), it goes on with the video that played, not the first one opened.
        val last = savedInstanceState?.getLong(EXTRA_ID) ?: 0
        open(if (last == 0L) intent else Intent(intent).putExtra(EXTRA_ID, last))
        lifecycleScope.launch {
            while (isActive) {
                positionMs = player.currentPosition.coerceAtLeast(0)
                delay(500)
            }
        }
        setContent { MediaDownloaderTheme { VideoScreen(this, player) } }
    }

    /** Another video was opened while this player was up, perhaps in its small window. */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        open(intent)
    }

    /** Play what [intent] asks for: a video from another app, or one of the Library's. */
    private fun open(intent: Intent) {
        val id = intent.getLongExtra(EXTRA_ID, 0)
        OpenActivity.outsideFilesOf(intent)?.let { files ->
            return playAll(files.items, files.items.indexOfFirst { it.id == id }.takeIf { it >= 0 } ?: files.start)
        }
        lifecycleScope.launch {
            val everything = app.db.library().everything()
            val queue = videoQueue(everything)
            val start = queue.indexOfFirst { it.id == id }
            if (start >= 0) playAll(queue, start) else everything.firstOrNull { it.id == id }?.let { playAll(listOf(it), 0) } ?: finish()
        }
    }

    private fun playAll(queue: List<LibraryItem>, start: Int) {
        savePosition()
        index = -1 // the position just saved belongs to the old queue
        videos = queue
        load(start)
    }

    /** Settings' track choices: audio and subtitle languages, and whether subtitles show. */
    private fun applyPreferences() {
        val prefs = app.settings.current
        val choice = trackPreference(prefs.playerSubtitles, prefs.playerSubtitleLanguage, prefs.playerAudioLanguage, Locale.getDefault().language)
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon()
            .setPreferredAudioLanguage(choice.audioLanguage)
            .setPreferredTextLanguage(choice.subtitleLanguage)
            .setSelectUndeterminedTextLanguage(true)
            .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, !choice.subtitlesOn)
            .build()
    }

    /** Play the [at]th video of the queue from where it was left. */
    internal fun load(at: Int) {
        val item = videos.getOrNull(at) ?: return
        savePosition()
        index = at
        val subtitles = item.sidecarFiles.filter { it.isSubtitles }.mapIndexed { n, sidecar ->
            val name = sidecar.name.ifEmpty { Uri.decode(sidecar.uri) }.lowercase()
            MediaItem.SubtitleConfiguration.Builder(Uri.parse(sidecar.uri))
                .setMimeType(
                    when {
                        name.endsWith(".vtt") -> MimeTypes.TEXT_VTT
                        name.endsWith(".ass") -> MimeTypes.TEXT_SSA
                        name.endsWith(".ttml") -> MimeTypes.APPLICATION_TTML
                        else -> MimeTypes.APPLICATION_SUBRIP
                    },
                )
                .setLanguage(SUBTITLE_LANGUAGE.find(name)?.groupValues?.get(1))
                .setLabel(SUBTITLE_LANGUAGE.find(name)?.groupValues?.get(1)?.uppercase() ?: "Subtitles ${n + 1}")
                // With no language preferred, the first saved subtitles show (unless Settings turns them off).
                .setSelectionFlags(if (n == 0) C.SELECTION_FLAG_DEFAULT else 0)
                .build()
        }
        val media = MediaItem.Builder().setMediaId(item.id.toString()).setUri(Uri.parse(item.uri)).setSubtitleConfigurations(subtitles).build()
        durationMs = item.durationMs
        player.setMediaItem(media, resumeFrom(positions.getLong(item.uri, 0), item.durationMs))
        player.prepare()
        player.play()
    }

    /** Play, from the start when the video has ended, and again after a failure. */
    internal fun play() {
        if (player.playbackState == Player.STATE_ENDED) player.seekTo(0)
        if (player.playerError != null) player.prepare()
        player.play()
    }

    fun hasNext() = index + 1 < videos.size
    fun hasPrevious() = index > 0
    fun next() = load(index + 1)
    fun previous() = load(index - 1)

    /** The tracks of [type] (video, audio, or text) in the playing video, for its menu. */
    internal fun choices(type: Int): List<TrackChoice> {
        var count = 0
        return tracks.groups.filter { it.type == type }.flatMap { group ->
            (0 until group.length).filter { group.isTrackSupported(it) }.map { n ->
                count++
                TrackChoice(group, n, trackLabel(group.getTrackFormat(n), type, count), group.isTrackSelected(n))
            }
        }
    }

    /** How a track reads in its menu: "English • Stereo", "1080p • 60 fps", "Spanish". */
    private fun trackLabel(format: Format, type: Int, number: Int): String {
        val language = format.language?.takeIf { it != C.LANGUAGE_UNDETERMINED }?.let { Locale.forLanguageTag(it).displayLanguage.ifEmpty { it } }
        val parts = when (type) {
            C.TRACK_TYPE_VIDEO -> listOfNotNull(
                format.height.takeIf { it > 0 }?.let { "${it}p" },
                format.frameRate.takeIf { it > 0 }?.let { "${it.roundToInt()} fps" },
                format.label,
            )
            C.TRACK_TYPE_AUDIO -> listOfNotNull(
                format.label ?: language,
                when (format.channelCount) { 1 -> "Mono"; 2 -> "Stereo"; 6 -> "5.1"; 8 -> "7.1"; else -> null },
            )
            else -> listOfNotNull(format.label ?: language)
        }
        val kind = when (type) { C.TRACK_TYPE_VIDEO -> "Video"; C.TRACK_TYPE_AUDIO -> "Audio"; else -> "Subtitles" }
        return parts.distinct().joinToString(DOT).ifEmpty { "$kind $number" }
    }

    /** Use [choice] for its type; a null group turns subtitles off. */
    internal fun choose(type: Int, choice: TrackChoice?) {
        val params = player.trackSelectionParameters.buildUpon()
        if (choice?.group == null) {
            params.setTrackTypeDisabled(type, true)
        } else {
            params.setTrackTypeDisabled(type, false).setOverrideForType(TrackSelectionOverride(choice.group.mediaTrackGroup, choice.index))
        }
        player.trackSelectionParameters = params.build()
    }

    internal fun changeSpeed(value: Float) = player.setPlaybackSpeed(value)

    /** Set the screen's brightness for this window only (0 to 1). */
    internal fun setBrightness(value: Float) {
        window.attributes = window.attributes.apply { screenBrightness = value.coerceIn(0.02f, 1f) }
    }

    internal fun brightness(): Float = window.attributes.screenBrightness.takeIf { it >= 0 } ?: 0.5f

    /** Take the playing video's shape once it is known; full screen turns with it. */
    private fun takeShape(size: VideoSize) {
        if (size.width <= 0 || size.height <= 0) return
        val wasTall = isTall
        aspect = size.width * size.pixelWidthHeightRatio / size.height
        if (fullScreen && !locked && isTall != wasTall) turn(isTall)
    }

    private val isTall: Boolean get() = aspect > 0 && aspect < 1

    internal fun enterFullScreen() {
        fullScreen = true
        turn(isTall)
    }

    /** Back to the picture over the queue, upright even while the phone is still held on its side. */
    internal fun leaveFullScreen() {
        fullScreen = false
        locked = false
        turn(portrait = true)
    }

    /** Hide the controls behind a lock, which also keeps the picture from turning with the phone. */
    internal fun lock(on: Boolean) {
        locked = on
        if (on) requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_LOCKED
        else turn(resources.configuration.orientation == Configuration.ORIENTATION_PORTRAIT)
    }

    /** Turn a phone's window. A tablet has room for both either way up, so it stays as it is held. */
    private fun turn(portrait: Boolean) {
        if (resources.configuration.smallestScreenWidthDp >= TABLET_DP) {
            requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
            return
        }
        turnTo(portrait)
        followPhone()
    }

    /**
     * Once the phone is held the way the window was turned, its own rotation decides again (when that is
     * on), so turning it upright leaves the full screen that turning it on its side opened.
     */
    private fun followPhone() {
        val portrait = when (requestedOrientation) {
            ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT -> true
            ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE -> false
            else -> return
        }
        if (upright != portrait || Settings.System.getInt(contentResolver, Settings.System.ACCELEROMETER_ROTATION, 0) != 1) return
        if (!portrait) fullScreen = false
        requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
    }

    /** Show or hide the status and navigation bars; they lie over black, but for the navigation bar over the queue. */
    internal fun showBars(show: Boolean, dark: Boolean) = WindowInsetsControllerCompat(window, window.decorView).run {
        systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        isAppearanceLightStatusBars = false
        isAppearanceLightNavigationBars = show && !dark
        // Later versions put this behind the buttons by themselves.
        @Suppress("DEPRECATION")
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) window.navigationBarColor = if (dark) BUTTONS_DARK else BUTTONS_LIGHT
        if (show) show(WindowInsetsCompat.Type.systemBars()) else hide(WindowInsetsCompat.Type.systemBars())
    }

    /** Where the picture is in the window, which Android shrinks into the picture-in-picture window. */
    internal fun pictureAt(place: Rect) {
        if (inPip || place == picture) return
        picture = place
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) setPictureInPictureParams(pipParams())
    }

    private fun pipParams(): PictureInPictureParams {
        val ratio = (if (aspect > 0) aspect else 16f / 9).coerceIn(1 / PIP_WIDEST, PIP_WIDEST)
        return PictureInPictureParams.Builder().setAspectRatio(Rational((ratio * 1000).roundToInt(), 1000)).apply {
            if (!picture.isEmpty) {
                // The video inside its black bars: Android leaves out a hint of another shape.
                val width = minOf(picture.width().toFloat(), picture.height() * ratio)
                setSourceRectHint(Rect(picture).apply {
                    inset(((picture.width() - width) / 2).roundToInt(), ((picture.height() - width / ratio) / 2).roundToInt())
                })
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) setAutoEnterEnabled(player.isPlaying)
        }.build()
    }

    /** Go to picture-in-picture (the button, or leaving while the video plays on Android 8 to 11). */
    internal fun enterPip() {
        runCatching { enterPictureInPictureMode(pipParams()) }
    }

    // Android 12 and later enter on their own (setAutoEnterEnabled); this covers older ones, and phones
    // whose launcher doesn't start the automatic entry.
    override fun onUserLeaveHint() {
        super.onUserLeaveHint()
        if (player.isPlaying && !isInPictureInPictureMode) enterPip()
    }

    override fun onPictureInPictureModeChanged(isInPictureInPictureMode: Boolean, newConfig: Configuration) {
        super.onPictureInPictureModeChanged(isInPictureInPictureMode, newConfig)
        inPip = isInPictureInPictureMode
    }

    override fun onStart() {
        super.onStart()
        pose.enable()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        current?.let { outState.putLong(EXTRA_ID, it.id) }
    }

    override fun onPause() {
        super.onPause()
        savePosition()
    }

    override fun onStop() {
        super.onStop()
        pose.disable()
        // Closing the picture-in-picture window stops the video too.
        player.pause()
        savePosition()
    }

    override fun onDestroy() {
        savePosition()
        session?.release()
        player.release()
        if (isFinishing) FilePictures.forget()
        super.onDestroy()
    }

    private fun savePosition() {
        val item = current?.takeUnless { it.isOutside } ?: return
        val position = player.currentPosition
        val duration = player.duration.takeIf { it > 0 } ?: item.durationMs
        positions.edit().apply {
            if (keepPosition(position, duration)) putLong(item.uri, position) else remove(item.uri)
        }.apply()
    }

    companion object {
        private const val EXTRA_ID = "item"

        /** What lies between the queue and the navigation buttons on Android 8 and 9, as Android 10 and later draw it. */
        private const val BUTTONS_LIGHT = 0xE6FFFFFF.toInt()
        private const val BUTTONS_DARK = 0x801B1B1B.toInt()
        private const val RESUME_PREFS = "video_positions"
        private const val TABLET_DP = 600

        /** The widest picture-in-picture window, just inside Android's limit of 2.39; the tallest is this on its side. */
        private const val PIP_WIDEST = 2.38f
        private val SUBTITLE_LANGUAGE = Regex("""\.([a-z]{2,3}(?:-[a-z0-9]+)?)\.(?:srt|vtt|ass|ttml)$""")

        fun intent(context: Context, id: Long): Intent = Intent(context, VideoPlayerActivity::class.java).putExtra(EXTRA_ID, id)
    }
}
