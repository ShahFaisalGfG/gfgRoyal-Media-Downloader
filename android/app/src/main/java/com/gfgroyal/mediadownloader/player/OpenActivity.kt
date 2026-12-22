package com.gfgroyal.mediadownloader.player

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.util.Log
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.data.OutsideFiles
import com.gfgroyal.mediadownloader.data.outsideFiles
import com.gfgroyal.mediadownloader.ui.MainActivity

/**
 * Opens a picture, video, or song from another app (gfgLock's file browser) in the built-in viewer and
 * players. It has no screen: it hands the file on and closes.
 *
 * The contract: action "com.gfgroyal.mediadownloader.action.OPEN", the file's content:// address and
 * type as data, and, to step through, the files around it as clip data with their names in "names".
 */
class OpenActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val files = outsideFilesOf(intent)
        if (files == null) {
            Log.w(TAG, "nothing that can be shown was given")
        } else {
            try {
                show(files)
            } catch (error: SecurityException) { // an address the other app may not share
                Log.w(TAG, "the file can't be read", error)
            }
        }
        finish()
    }

    private fun show(files: OutsideFiles) {
        val opened = files.items[files.start]
        when (opened.kind) {
            "audio" -> {
                app.audioPlayer.play(files.items, opened)
                startActivity(handOn(MainActivity::class.java).putExtra(MainActivity.EXTRA_OPEN_PLAYER, true).putExtra(MainActivity.EXTRA_FROM_OUTSIDE, true))
            }
            "video" -> startActivity(handOn(VideoPlayerActivity::class.java))
            else -> startActivity(handOn(PhotoViewerActivity::class.java))
        }
    }

    /** The same files for one of the app's own screens, with the permission to read them, which ends with this one. */
    private fun handOn(screen: Class<out Activity>): Intent = Intent(this, screen).setDataAndType(intent.data, intent.type)
        .putStringArrayListExtra(EXTRA_NAMES, intent.getStringArrayListExtra(EXTRA_NAMES)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        .also { it.clipData = intent.clipData }

    companion object {
        private const val TAG = "OpenActivity"
        const val EXTRA_NAMES = "names"

        /** The files an intent from [OpenActivity] holds, or null for one that opens a Library item. */
        fun outsideFilesOf(intent: Intent): OutsideFiles? {
            // Only content:// addresses: a path could name one of this app's own files.
            val opened = intent.data?.takeIf { it.scheme == "content" } ?: return null
            val clip = intent.clipData
            val uris = if (clip == null) emptyList() else (0 until clip.itemCount).mapNotNull { clip.getItemAt(it).uri?.takeIf { uri -> uri.scheme == "content" } }
            return outsideFiles(opened.toString(), intent.type.orEmpty(), uris.map { it.toString() }, intent.getStringArrayListExtra(EXTRA_NAMES).orEmpty())
        }
    }
}
