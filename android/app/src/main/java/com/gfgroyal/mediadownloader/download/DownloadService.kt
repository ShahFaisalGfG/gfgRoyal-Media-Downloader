package com.gfgroyal.mediadownloader.download

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.lifecycle.LifecycleService
import androidx.lifecycle.lifecycleScope
import com.gfgroyal.mediadownloader.R
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.core.Snapshot
import com.gfgroyal.mediadownloader.data.JobState
import com.gfgroyal.mediadownloader.ui.MainActivity
import com.gfgroyal.mediadownloader.ui.describe
import com.gfgroyal.mediadownloader.ui.percentOf
import com.gfgroyal.mediadownloader.ui.shownFraction
import kotlinx.coroutines.Job as CoroutineJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Runs the queue in the foreground, one download at a time, with a notification that shows the running
 * download and offers Pause and Cancel. Android 15 and later allow this kind of work six hours a day;
 * when that runs out ([onTimeout]) the download goes back to the queue, to resume once the app is opened.
 */
class DownloadService : LifecycleService() {
    private var loop: CoroutineJob? = null
    private var title = ""
    /** A private download isn't named here: phones can keep a list of past notifications. */
    private var nameless = false
    private var finished = 0
    private var lastSaved = ""

    override fun onCreate() {
        super.onCreate()
        Notifications.createChannels(this)
        foreground(Notifications.progress(this, getString(R.string.app_name), "Starting", null))
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        val queue = app.queue
        when (intent?.action) {
            ACTION_PAUSE -> queue.current?.stop(StopReason.PAUSE)
            ACTION_CANCEL -> queue.current?.stop(StopReason.CANCEL)
        }
        if (loop?.isActive != true) loop = lifecycleScope.launch { runQueue() }
        return START_NOT_STICKY
    }

    private suspend fun runQueue() {
        val graph = app
        val watcher = lifecycleScope.launch { watchProgress() }
        // Keeps the phone's processor on, or it sleeps soon after the screen goes off and the download with it.
        val awake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "gfgmd:downloads")
        awake.acquire(MAX_AWAKE_MILLIS)
        try {
            while (true) {
                val job = graph.db.jobs().next() ?: break
                val control = RunControl(job.id)
                graph.queue.current = control
                title = job.title.ifEmpty { job.url }
                nameless = job.isPrivate
                graph.runner.run(job, control)
                graph.queue.current = null
                val after = graph.db.jobs().get(job.id)
                if (after?.state == JobState.DONE && after.saved > 0) {
                    finished += after.saved
                    lastSaved = if (after.intoVault) SAVED_TO_VAULT else after.title
                }
                if (after?.sealed == true) {
                    graph.queue.remove(after.id)
                    graph.say(SAVED_TO_VAULT)
                }
                if (after?.state == JobState.PAUSED && after.message.isNotEmpty()) {
                    graph.queue.pauseAll() // the storage is full: nothing else can be saved either
                    Notifications.notice(this, after.title.ifEmpty { "Downloads paused" }, after.message)
                }
                if (after?.state == JobState.FAILED) Notifications.notice(this, after.title.ifEmpty { after.url }, after.message)
            }
        } finally {
            graph.queue.current = null
            watcher.cancel()
            if (awake.isHeld) awake.release()
        }
        if (finished > 0) Notifications.notice(this, if (finished == 1) "Download finished" else "$finished downloads finished", lastSaved)
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    /** Keep the notification on the running download, once a second. */
    private suspend fun watchProgress() {
        val queue = app.queue
        while (true) {
            val control = queue.current
            val snapshot = control?.let { queue.live.value[it.jobId] }
            if (control != null) {
                val name = snapshot?.title?.takeIf { it.isNotEmpty() && !nameless } ?: title
                Notifications.manager(this).notify(Notifications.PROGRESS_ID, Notifications.progress(this, name, snapshot.describe(), snapshot))
            }
            delay(1000)
        }
    }

    override fun onTimeout(startId: Int, fgsType: Int) {
        app.queue.current?.stop(StopReason.REQUEUE)
        Notifications.notice(this, "Downloads paused",
            "Open the app to continue")
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun foreground(notification: Notification) {
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC else 0
        ServiceCompat.startForeground(this, Notifications.PROGRESS_ID, notification, type)
    }

    companion object {
        const val ACTION_PAUSE = "com.gfgroyal.mediadownloader.PAUSE"
        const val ACTION_CANCEL = "com.gfgroyal.mediadownloader.CANCEL"
        private const val MAX_AWAKE_MILLIS = 6L * 60 * 60 * 1000
        private const val SAVED_TO_VAULT = "Saved to gfgLock"
    }
}

/** The app's notifications: the running download (quiet, with a progress bar) and notices. */
object Notifications {
    const val PROGRESS_ID = 1
    private const val CHANNEL_PROGRESS = "downloads"
    private const val CHANNEL_NOTICES = "notices"
    private var nextNotice = 100

    fun manager(context: Context): NotificationManager = context.getSystemService(NotificationManager::class.java)

    fun createChannels(context: Context) {
        manager(context).createNotificationChannels(listOf(
            NotificationChannel(CHANNEL_PROGRESS, "Downloads in progress", NotificationManager.IMPORTANCE_LOW).apply {
                description = "The download running now, with Pause and Cancel."
            },
            NotificationChannel(CHANNEL_NOTICES, "Finished and failed downloads", NotificationManager.IMPORTANCE_DEFAULT),
        ))
    }

    private fun openApp(context: Context): PendingIntent = PendingIntent.getActivity(context, 0,
        Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    private fun serviceAction(context: Context, action: String, code: Int): PendingIntent = PendingIntent.getService(context, code,
        Intent(context, DownloadService::class.java).setAction(action), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    fun progress(context: Context, title: String, text: String, snapshot: Snapshot?): Notification {
        // One file's bar shows the same share as its words; a list's shows the whole list.
        val percent = snapshot?.let { percentOf(if (it.itemCount > 1) it.overall else it.shownFraction() ?: it.overall) }
        return NotificationCompat.Builder(context, CHANNEL_PROGRESS)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(title)
            .setContentText(text)
            .setOnlyAlertOnce(true)
            .setOngoing(true)
            .setSilent(true)
            .setContentIntent(openApp(context))
            .setProgress(100, percent ?: 0, percent == null || percent == 0 && snapshot?.downloaded == 0L)
            .addAction(0, "Pause", serviceAction(context, DownloadService.ACTION_PAUSE, 1))
            .addAction(0, "Cancel", serviceAction(context, DownloadService.ACTION_CANCEL, 2))
            .build()
    }

    fun notice(context: Context, title: String, text: String) {
        val notification = NotificationCompat.Builder(context, CHANNEL_NOTICES)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setAutoCancel(true)
            .setContentIntent(openApp(context))
            .build()
        runCatching { manager(context).notify(nextNotice++, notification) } // refused without notification permission
    }
}
