package com.gfgroyal.mediadownloader.player

import android.content.ComponentName
import android.content.Context
import android.net.Uri
import android.util.Log
import androidx.core.content.ContextCompat
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.playQueue
import com.gfgroyal.mediadownloader.ui.FilePictures
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** A song in the queue: its Library item (below zero for one another app opened), its title, its cover's address, and its own. */
data class QueuedSong(val id: Long, val title: String, val artwork: String, val uri: String)

/** What the audio player is doing, for the mini player, the player screen, and the playing list row. */
data class AudioState(
    /** The Library item playing (or paused), null when nothing is loaded. */
    val itemId: Long? = null,
    val title: String = "",
    val artist: String = "",
    /** The cover: the thumbnail's address. */
    val artwork: String = "",
    val playing: Boolean = false,
    val positionMs: Long = 0,
    val durationMs: Long = 0,
    val shuffle: Boolean = false,
    /** Player.REPEAT_MODE_OFF, _ALL, or _ONE. */
    val repeat: Int = Player.REPEAT_MODE_OFF,
    val speed: Float = 1f,
    /** The queue in the order the songs were queued, and which one plays ([Player.getCurrentMediaItemIndex]). */
    val queue: List<QueuedSong> = emptyList(),
    val index: Int = -1,
    /** The cover inside the song itself, for one without an [artwork] address. */
    val artworkData: ByteArray? = null,
) {
    /** The cover to show, as Coil takes it: an address or the picture's bytes; null for none. */
    val cover: Any? get() = artwork.ifEmpty { artworkData }
}

/**
 * The app's side of [PlaybackService]: it starts plays from the Library ([library] lists it) and mirrors the session's state
 * as [state], refreshed twice a second while music plays (for the seek bar and the lyrics).
 */
class AudioPlayer(private val context: Context, private val library: suspend () -> List<LibraryItem>) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val current = MutableStateFlow(AudioState())
    val state: StateFlow<AudioState> = current.asStateFlow()
    private var controller: MediaController? = null
    private var ticker: Job? = null

    /** Where each queued song is: the session gives its items back without their addresses. */
    private var places: Map<Long, String> = emptyMap()

    private val listener = object : Player.Listener {
        override fun onEvents(player: Player, events: Player.Events) = publish(player)
    }

    /** Connect to the session (once); the service starts with the first play. */
    private suspend fun connect(): MediaController {
        controller?.let { return it }
        val token = SessionToken(context, ComponentName(context, PlaybackService::class.java))
        val future = MediaController.Builder(context, token).buildAsync()
        val made = suspendCancellableCoroutine { done ->
            future.addListener({
                try {
                    done.resume(future.get())
                } catch (error: Exception) {
                    done.resumeWithException(error)
                }
            }, ContextCompat.getMainExecutor(context))
            done.invokeOnCancellation { future.cancel(true) }
        }
        made.addListener(listener)
        controller = made
        publish(made)
        return made
    }

    /** Re-read the session once the app comes back, so a play started earlier shows. */
    fun attach() {
        scope.launch { runCatching { connect() }.onFailure { Log.w(TAG, "the player session didn't connect", it) } }
    }

    /** Play the songs among [items] (in their order) from [start]. */
    fun play(items: List<LibraryItem>, start: LibraryItem) {
        val (songs, index) = playQueue(items, start)
        if (songs.isEmpty()) return
        scope.launch {
            try {
                val player = connect()
                places = songs.associate { it.id to it.uri }
                player.setMediaItems(songs.map(::mediaItem), index, 0)
                player.prepare()
                player.play()
            } catch (error: Exception) {
                Log.w(TAG, "the song couldn't be played", error)
            }
        }
    }

    /** Play [item] from a card or a menu: with the Library's other songs, newest first, after it. */
    fun playFromLibrary(item: LibraryItem) {
        scope.launch {
            val everything = runCatching { library() }.getOrDefault(emptyList())
            play(everything, item)
        }
    }

    private fun mediaItem(item: LibraryItem): MediaItem = MediaItem.Builder()
        .setMediaId(item.id.toString())
        .setUri(Uri.parse(item.uri))
        .setMimeType(item.mime.ifEmpty { null })
        .setMediaMetadata(
            MediaMetadata.Builder().setTitle(item.title).setDisplayTitle(item.title)
                .setArtworkUri(item.thumbnail.ifEmpty { null }?.let(Uri::parse)).build(),
        )
        .build()

    fun toggle() = with { if (it.isPlaying) it.pause() else { if (it.playbackState == Player.STATE_ENDED) it.seekTo(0); it.play() } }
    fun next() = with { it.seekToNext() }
    fun previous() = with { it.seekToPrevious() }
    fun seekTo(positionMs: Long) = with { it.seekTo(positionMs) }
    fun skipTo(index: Int) = with { if (index in 0 until it.mediaItemCount) { it.seekTo(index, 0); it.play() } }
    fun setShuffle(on: Boolean) = with { it.shuffleModeEnabled = on }
    fun setSpeed(speed: Float) = with { it.setPlaybackSpeed(speed) }

    /** Repeat steps off, all, one. */
    fun cycleRepeat() = with {
        it.repeatMode = when (it.repeatMode) {
            Player.REPEAT_MODE_OFF -> Player.REPEAT_MODE_ALL
            Player.REPEAT_MODE_ALL -> Player.REPEAT_MODE_ONE
            else -> Player.REPEAT_MODE_OFF
        }
    }

    /** Stop and forget the queue; the mini player goes away. */
    fun stop() = with {
        it.stop()
        it.clearMediaItems()
        FilePictures.forget()
    }

    private fun with(action: (MediaController) -> Unit) {
        controller?.let(action)
    }

    private fun publish(player: Player) {
        val item = player.currentMediaItem
        val meta = player.mediaMetadata
        val queue = (0 until player.mediaItemCount).mapNotNull { at ->
            val song = player.getMediaItemAt(at)
            song.mediaId.toLongOrNull()?.let { QueuedSong(it, song.mediaMetadata.title?.toString().orEmpty(), song.mediaMetadata.artworkUri?.toString().orEmpty(), places[it].orEmpty()) }
        }
        // The same picture keeps its bytes, so the screen doesn't load it again.
        val art = meta.artworkData?.let { data -> current.value.artworkData?.takeIf { it.contentEquals(data) } ?: data }
        current.value = AudioState(
            itemId = item?.mediaId?.toLongOrNull(),
            title = meta.title?.toString() ?: item?.mediaMetadata?.title?.toString().orEmpty(),
            artist = meta.artist?.toString().orEmpty(),
            artwork = item?.mediaMetadata?.artworkUri?.toString().orEmpty(),
            playing = player.isPlaying,
            positionMs = player.currentPosition.coerceAtLeast(0),
            durationMs = player.duration.takeIf { it > 0 } ?: 0,
            shuffle = player.shuffleModeEnabled,
            repeat = player.repeatMode,
            speed = player.playbackParameters.speed,
            queue = queue,
            index = player.currentMediaItemIndex,
            artworkData = art,
        )
        if (player.isPlaying) startTicker(player) else ticker?.cancel()
    }

    private fun startTicker(player: Player) {
        if (ticker?.isActive == true) return
        ticker = scope.launch {
            while (isActive && player.isPlaying) {
                current.value = current.value.copy(positionMs = player.currentPosition.coerceAtLeast(0),
                    durationMs = player.duration.takeIf { it > 0 } ?: current.value.durationMs)
                delay(TICK_MS)
            }
        }
    }

    private companion object {
        const val TAG = "AudioPlayer"
        const val TICK_MS = 250L
    }
}
