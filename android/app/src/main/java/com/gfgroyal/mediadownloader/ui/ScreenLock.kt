package com.gfgroyal.mediadownloader.ui

import android.app.Activity
import android.app.KeyguardManager
import android.hardware.biometrics.BiometricManager.Authenticators.BIOMETRIC_WEAK
import android.hardware.biometrics.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import android.hardware.biometrics.BiometricPrompt
import android.os.Build
import android.os.CancellationSignal
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.RequiresApi
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import com.gfgroyal.kit.EmptyState
import com.gfgroyal.kit.Illustration
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind

/** Whether the phone has a screen lock to ask for. */
fun hasScreenLock(activity: Activity): Boolean = activity.getSystemService(KeyguardManager::class.java).isDeviceSecure

/**
 * Asks for the phone's fingerprint, face, or screen lock with [title], then runs [onUnlocked]. A phone whose screen
 * lock was taken off since has nothing to ask for, and nothing it would keep out.
 */
@Composable
fun rememberScreenLock(title: String, onUnlocked: () -> Unit): () -> Unit {
    val activity = LocalActivity.current
    val unlocked by rememberUpdatedState(onUnlocked)
    val screen = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { if (it.resultCode == Activity.RESULT_OK) unlocked() }
    return remember(activity, title) {
        {
            when {
                activity == null -> Unit
                !hasScreenLock(activity) -> unlocked()
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q -> ask(activity, title) { unlocked() }
                else -> {
                    @Suppress("DEPRECATION") // the way of these Android versions, which offers the fingerprint too
                    val intent = activity.getSystemService(KeyguardManager::class.java).createConfirmDeviceCredentialIntent(title, null)
                    if (intent == null) unlocked() else screen.launch(intent)
                }
            }
        }
    }
}

@RequiresApi(Build.VERSION_CODES.Q)
private fun ask(activity: Activity, title: String, onUnlocked: () -> Unit) {
    val prompt = BiometricPrompt.Builder(activity).setTitle(title)
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) prompt.setAllowedAuthenticators(BIOMETRIC_WEAK or DEVICE_CREDENTIAL)
    else @Suppress("DEPRECATION") prompt.setDeviceCredentialAllowed(true)
    prompt.build().authenticate(CancellationSignal(), activity.mainExecutor, object : BiometricPrompt.AuthenticationCallback() {
        override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) = onUnlocked()
    })
}

/** In the place of Incognito's pages and tabs while they are locked, with a way to Normal's where there is no other. */
@Composable
fun LockedIncognito(onUnlock: () -> Unit, modifier: Modifier = Modifier, onOthers: (() -> Unit)? = null) {
    val ask = rememberScreenLock("Unlock Incognito", onUnlock)
    Column(modifier.fillMaxSize(), Arrangement.Center, Alignment.CenterHorizontally) {
        EmptyState(Illustration.Vault, "Incognito is locked", "Your tabs are still open.", actionLabel = "Unlock", onAction = ask)
        if (onOthers != null) PillButton("Other tabs", onOthers, kind = PillKind.Ghost)
    }
}
