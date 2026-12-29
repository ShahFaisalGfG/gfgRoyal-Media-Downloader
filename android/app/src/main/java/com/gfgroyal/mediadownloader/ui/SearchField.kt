// SearchField.kt - the app's search and address boxes, and the ways out of one: Back, a touch anywhere
// else, and closing the keyboard.

package com.gfgroyal.mediadownloader.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.ime
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.focusTarget
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.SearchPill
import kotlinx.coroutines.delay

/** The keyboard has to be gone this long: it also goes for a moment as the phone turns. */
private const val KEYBOARD_GONE_MS = 300L

/** The box being typed in, if any, and where the focus goes from it. */
class Typing internal constructor() {
    internal val rest = FocusRequester()
    internal var leave: (() -> Unit)? = null
    internal var touched = false

    /** Take the focus out of the box. Cleared instead, it would come straight back with a hardware keyboard. */
    fun rest() {
        rest.requestFocus()
    }
}

val LocalTyping = staticCompositionLocalOf<Typing> { error("no TypingArea around the search box") }

/** A screen whose search boxes are left by a touch anywhere else on it, which still does what it does there. */
@Composable
fun TypingArea(content: @Composable () -> Unit) {
    val typing = remember { Typing() }
    CompositionLocalProvider(LocalTyping provides typing) {
        Box(Modifier.fillMaxSize().focusRequester(typing.rest).focusTarget().pointerInput(typing) {
            awaitEachGesture {
                // This hears a touch before what lies under the finger, and again after it.
                awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
                typing.touched = false
                awaitPointerEvent(PointerEventPass.Final)
                if (!typing.touched) typing.leave?.invoke()
            }
        }) { content() }
    }
}

/** Part of the box being typed in, such as its suggestions: a touch here doesn't leave it. */
fun Modifier.partOfTyping(): Modifier = composed {
    val typing = LocalTyping.current
    pointerInput(typing) {
        awaitEachGesture {
            awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
            typing.touched = true
        }
    }
}

/**
 * A [SearchPill] with ways out of it, each of which runs [onLeave]. Closing the keyboard is one unless the box
 * [stays], as while it offers suggestions to read.
 */
@Composable
fun SearchField(
    value: String,
    onValueChange: (String) -> Unit,
    placeholder: String,
    leading: ImageVector,
    submitIcon: ImageVector,
    submitLabel: String,
    onSubmit: () -> Unit,
    modifier: Modifier = Modifier,
    whenEmpty: (@Composable () -> Unit)? = null,
    quiet: Boolean = false,
    selectOnFocus: Boolean = false,
    onFocusChange: (Boolean) -> Unit = {},
    onLeave: () -> Unit = LocalTyping.current::rest,
    stays: Boolean = false,
    onEnter: () -> Unit = onSubmit,
    height: Dp = 54.dp,
    display: VisualTransformation = VisualTransformation.None,
) {
    val typing = LocalTyping.current
    val leave by rememberUpdatedState(onLeave)
    var focused by remember { mutableStateOf(false) }
    val keyboardOpen = WindowInsets.ime.asPaddingValues().calculateBottomPadding() > 0.dp
    val inWindow = LocalWindowInfo.current.isWindowFocused
    var keyboardSeen by remember { mutableStateOf(false) }
    LaunchedEffect(focused, keyboardOpen, inWindow, stays) {
        if (!focused || keyboardOpen) keyboardSeen = focused
        else if (keyboardSeen && inWindow && !stays) {
            delay(KEYBOARD_GONE_MS)
            leave()
        }
    }
    BackHandler(focused) { leave() }
    SearchPill(value, onValueChange, placeholder, leading, submitIcon, submitLabel, onSubmit, modifier.partOfTyping(), whenEmpty, quiet, selectOnFocus,
        onFocusChange = { now ->
            if (now) typing.leave = { leave() } else if (focused) typing.leave = null
            focused = now
            onFocusChange(now)
        }, onEnter = onEnter, height = height, display = display)
}
