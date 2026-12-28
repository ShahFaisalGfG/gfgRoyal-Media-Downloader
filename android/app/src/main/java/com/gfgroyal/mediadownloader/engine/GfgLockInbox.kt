package com.gfgroyal.mediadownloader.engine

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.os.ParcelFileDescriptor
import android.util.Log
import java.io.File

/** gfgLock refused a file (or isn't there); [message] is gfgLock's own sentence for the user. */
class VaultRefused(message: String) : Exception(message)

/** A vault this app is paired with: its id, name, and key fingerprint, as gfgLock's pairing screen returns them. */
data class PairedVault(val id: String, val name: String, val fingerprint: String)

/**
 * Saving into a gfgLock vault on the phone, through gfgLock's inbox (gfgLock/android/docs/inbox-api.md):
 * the user pairs a vault in gfgLock, typing its password there, and this app only ever gets the vault's
 * id; each file is handed over as a file descriptor, sealed to the vault's key, and joins the vault at
 * its next unlock. Media Downloader never sees the password or the vault's contents.
 */
class GfgLockInbox(private val context: Context) {
    /** True when gfgLock is installed (the manifest's <queries> lets this app see it). */
    val installed: Boolean
        get() = try {
            context.packageManager.getPackageInfo(PACKAGE, 0)
            true
        } catch (error: PackageManager.NameNotFoundException) {
            false
        }

    /** gfgLock's pairing screen, to start for a result (see [paired]). */
    fun pairIntent(): Intent = Intent(ACTION_PAIR).setPackage(PACKAGE)

    /** The vault the pairing screen returned, or null when the user backed out. */
    fun paired(data: Intent?): PairedVault? {
        val id = data?.getStringExtra("vault_id") ?: return null
        return PairedVault(id, data.getStringExtra("name").orEmpty(), data.getStringExtra("fingerprint").orEmpty())
    }

    /** gfgLock's app, to open a vault in. */
    fun openIntent(): Intent? = context.packageManager.getLaunchIntentForPackage(PACKAGE)

    /** The vault [id] in gfgLock, which asks for its password, or with null all vaults; Back comes back to this app. */
    fun vaultIntent(id: String?): Intent = Intent(ACTION_OPEN_VAULT).setPackage(PACKAGE).apply { if (id != null) putExtra("vault_id", id) }

    /** gfgLock asks for the password of the vault [id], or the fingerprint or face that opens it, to start for a result (see [refusal]). */
    fun confirmIntent(id: String): Intent = Intent(ACTION_CONFIRM).setPackage(PACKAGE).putExtra("vault_id", id)

    /** Why gfgLock didn't ask; "" when the user backed out. */
    fun refusal(data: Intent?): String = data?.getStringExtra("message").orEmpty()

    /**
     * Hand the file that [open] opens to the vault as [name] in its folder [into] ("Videos/Road Trip"); returns where
     * it will appear in the vault. Throws VaultRefused with gfgLock's reason. Call from a background thread.
     */
    fun add(vault: PairedVault, name: String, into: String, open: () -> ParcelFileDescriptor): String {
        repeat(TRIES) { attempt ->
            if (attempt > 0) Thread.sleep(WAKING_MILLIS * attempt)
            val reply = hand(vault, name, into, open)
            // gfgLock answers every call with "ok". No reply, or an empty one, comes from a gfgLock that Android
            // is only just starting for this call: versions up to 0.1.0 weren't ready for one that early.
            if (reply == null || !reply.containsKey("ok")) return@repeat
            if (!reply.getBoolean("ok")) throw VaultRefused(reply.getString("message") ?: "gfgLock didn't take the file.")
            return reply.getString("path").orEmpty()
        }
        throw VaultRefused("gfgLock didn't answer. Open gfgLock once, then try again.")
    }

    fun add(vault: PairedVault, file: File, name: String, into: String): String =
        add(vault, name, into) { ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY) }

    private fun hand(vault: PairedVault, name: String, into: String, open: () -> ParcelFileDescriptor): Bundle? =
        try {
            open().use { descriptor ->
                context.contentResolver.call(INBOX_URI, "add", null, Bundle().apply {
                    putString("vault_id", vault.id)
                    putString("name", name)
                    putString("into", into)
                    putLong("mtime_ms", System.currentTimeMillis())
                    putParcelable("file", descriptor)
                })
            }
        } catch (error: IllegalArgumentException) {
            throw VaultRefused("gfgLock isn't installed, or this version can't take files from other apps.")
        } catch (error: SecurityException) {
            throw VaultRefused("gfgLock didn't let this app add files. Pair the vault again in Settings.")
        }

    /** Forget the pairing in gfgLock too; a vault already gone is fine. */
    fun unpair(vault: PairedVault) {
        try {
            context.contentResolver.call(INBOX_URI, "unpair", null, Bundle().apply { putString("vault_id", vault.id) })
        } catch (error: Exception) {
            Log.i(TAG, "gfgLock couldn't be told about the unpairing: ${error.message}")
        }
    }

    private companion object {
        const val TAG = "GfgLockInbox"
        const val PACKAGE = "io.github.shahfaisalgfg.gfglock"
        const val AUTHORITY = "io.github.shahfaisalgfg.gfglock.inbox"
        const val TRIES = 4
        const val WAKING_MILLIS = 700L

        /** ContentResolver.call with an authority string needs Android 10; the Uri form works on every version. */
        val INBOX_URI: Uri = Uri.parse("content://$AUTHORITY")
        const val ACTION_PAIR = "io.github.shahfaisalgfg.gfglock.action.PAIR_INBOX"
        const val ACTION_CONFIRM = "io.github.shahfaisalgfg.gfglock.action.CONFIRM_VAULT"
        const val ACTION_OPEN_VAULT = "io.github.shahfaisalgfg.gfglock.action.OPEN_VAULT"
    }
}
