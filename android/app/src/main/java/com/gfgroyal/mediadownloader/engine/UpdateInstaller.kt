package com.gfgroyal.mediadownloader.engine

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.util.Log
import android.widget.Toast
import com.gfgroyal.mediadownloader.core.UpdateFile
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.security.MessageDigest

/**
 * Installs an app update (the desktop's update_install.py, for an APK): the APK named in the signed
 * update-android.json is downloaded from the release, must have the size and SHA-256 the manifest
 * gives, and goes to Android's package installer, which asks the user to confirm. Android also checks
 * that it is signed with the same key as the installed app.
 */
class UpdateInstaller(private val context: Context, private val userAgent: String) {
    private val folder get() = File(context.cacheDir, "updates").apply { mkdirs() }

    /** Download [file] from [url] and check it; [progress] gets (bytes done, bytes in all). Throws IOException. */
    suspend fun download(url: String, file: UpdateFile, progress: (Long, Long) -> Unit): File = withContext(Dispatchers.IO) {
        folder.listFiles().orEmpty().forEach { it.delete() } // one update at a time
        val target = File(folder, file.name)
        val digest = MessageDigest.getInstance("SHA-256")
        Http.get(url, userAgent, ::allowedUpdateUrl).use { response ->
            if (response.code != 200) throw IOException("the update answered HTTP ${response.code}")
            var done = 0L
            target.outputStream().use { out ->
                response.body.use { input ->
                    val buffer = ByteArray(256 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read < 0) break
                        done += read
                        if (done > file.size) throw IOException("the update is larger than its signed size")
                        digest.update(buffer, 0, read)
                        out.write(buffer, 0, read)
                        progress(done, file.size)
                    }
                }
            }
        }
        val actual = digest.digest().joinToString("") { "%02x".format(it) }
        if (target.length() != file.size || actual != file.sha256) {
            target.delete()
            throw IOException("the downloaded update doesn't match the signed release information")
        }
        target
    }

    /** True when Android lets this app install updates (the user allows it once, in "Install unknown apps"). */
    fun canInstall(): Boolean = context.packageManager.canRequestPackageInstalls()

    /** The settings page where the user allows this app to install updates. */
    fun allowIntent(): Intent = Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
        android.net.Uri.parse("package:${context.packageName}"))

    /** Hand the checked APK to Android's installer; it shows its own confirmation. Throws IOException. */
    suspend fun install(apk: File) = withContext(Dispatchers.IO) {
        val installer = context.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(context.packageName)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED)
        }
        val id = installer.createSession(params)
        installer.openSession(id).use { session ->
            session.openWrite("update.apk", 0, apk.length()).use { out -> apk.inputStream().use { it.copyTo(out) }; session.fsync(out) }
            val callback = PendingIntent.getBroadcast(context, id, Intent(context, InstallResult::class.java),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE)
            session.commit(callback.intentSender)
        }
    }

    /** Android's answer to an install: its confirmation screen to show, or how it ended. */
    class InstallResult : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
                PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                    @Suppress("DEPRECATION") // the typed overload needs Android 13
                    val confirm = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT) ?: return
                    context.startActivity(confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                }
                PackageInstaller.STATUS_SUCCESS -> Unit // the app restarts as the new version
                else -> {
                    val message = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE).orEmpty()
                    Log.w("UpdateInstaller", "the update wasn't installed: $message")
                    Toast.makeText(context, "The update wasn't installed. $message".trim(), Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private companion object {
        /** GitHub's release downloads redirect to its asset servers; nothing else, and only HTTPS. */
        fun allowedUpdateUrl(url: String): Boolean = com.gfgroyal.mediadownloader.core.allowedToolUrl(url)
    }
}
