package com.gfgroyal.mediadownloader.ui

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.GfgSnackbarHost
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.ui.theme.MediaDownloaderTheme
import kotlinx.coroutines.delay
import kotlinx.coroutines.withTimeoutOrNull

/**
 * The "Download" entry in other apps' share sheets: the link's qualities in the link sheet, over the app
 * that shared it. Choosing one (or closing the sheet) goes back to that app. A link shared while an earlier
 * one's sheet is still open takes its place; without singleTop, Android only brings the old sheet back.
 */
class ShareActivity : ComponentActivity() {
    private val model: MainViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) read(intent)
        setContent { MediaDownloaderTheme { ShareScreen(model, ::browse, ::signIn, ::finish) } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        read(intent)
    }

    private fun read(intent: Intent) = model.readShared(
        listOfNotNull(intent.getStringExtra(Intent.EXTRA_TEXT), intent.getStringExtra(Intent.EXTRA_SUBJECT)).joinToString("\n"))

    /** The link's page opens in the app itself, whose Browser tab it is. */
    private fun browse(url: String) {
        startActivity(Intent(this, MainActivity::class.java).putExtra(MainActivity.EXTRA_BROWSE, url).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        finish()
    }

    /** The site's sign-in opens in the app, which gives way to the link sheet again once that is done. */
    private fun signIn(site: Site) {
        startActivity(Intent(this, MainActivity::class.java).putExtra(MainActivity.EXTRA_SIGN_IN, site.key).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}

// How long a message stays before the sharing app has the screen again, and how long to wait for one.
private const val MESSAGE_MILLIS = 1_600L
private const val SETTLE_MILLIS = 600L

/** The shared link's sheet on a see-through screen; [onDone] once it is closed and its message shown. */
@Composable
private fun ShareScreen(model: MainViewModel, onBrowse: (String) -> Unit, onSignIn: (Site) -> Unit, onDone: () -> Unit) {
    val link by model.linkState.collectAsStateWithLifecycle()
    val asking by model.storageNeeded.collectAsStateWithLifecycle()
    val adding by model.adding.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(Unit) {
        model.messages.collect { message ->
            withTimeoutOrNull(MESSAGE_MILLIS) { snackbar.showSnackbar(message) }
            if (model.linkState.value is LinkState.Idle) onDone()
        }
    }
    LaunchedEffect(link, asking, adding) {
        if (link !is LinkState.Idle || asking || adding) return@LaunchedEffect
        delay(SETTLE_MILLIS)
        // Asked of the model, not the screen: while the screen is slow to draw, it still shows how things were.
        val idle = model.linkState.value is LinkState.Idle && !model.storageNeeded.value && !model.adding.value
        if (idle && snackbar.currentSnackbarData == null) onDone()
    }
    Box(Modifier.fillMaxSize().clickable(remember { MutableInteractionSource() }, indication = null, onClick = onDone)) {
        GfgSnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }
    if (link !is LinkState.Idle) LinkSheet(model, link, onBrowse, onSignIn, overApp = true)
    StoragePermission(model)
}
