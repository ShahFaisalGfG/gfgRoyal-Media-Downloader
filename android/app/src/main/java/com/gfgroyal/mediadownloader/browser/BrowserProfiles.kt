package com.gfgroyal.mediadownloader.browser

import android.annotation.SuppressLint
import android.content.Context
import android.os.Looper
import android.util.Log
import android.webkit.CookieManager
import android.webkit.ServiceWorkerController
import android.webkit.WebStorage
import android.webkit.WebView
import androidx.core.content.edit
import androidx.webkit.Profile
import androidx.webkit.ProfileStore
import androidx.webkit.WebStorageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import java.util.UUID

/**
 * Where the Browser's pages keep their data: one WebView profile for Normal, and a new one for each
 * Incognito session, whose tabs share it. WebView wants all of this on the main thread.
 */
class BrowserProfiles(context: Context) {
    /** What a profile's pages have stored. */
    class Data(val name: String, val cookies: CookieManager, val storage: WebStorage, val workers: ServiceWorkerController)

    private val prefs = context.getSharedPreferences("browser", Context.MODE_PRIVATE)
    private var checked = false

    /** Whether this phone's WebView can keep profiles apart. Without that there is no Incognito, and Normal uses the default one. */
    val separate: Boolean get() = supports(WebViewFeature.MULTI_PROFILE)

    /** Give a new [view] its profile, which has to come before anything else is done with it. */
    @SuppressLint("RequiresFeature") // separate asks for it
    fun use(view: WebView, data: Data) {
        if (separate) WebViewCompat.setProfile(view, data.name)
    }

    /** The profile of this name, made when there is none. */
    @SuppressLint("RequiresFeature")
    fun open(name: String): Data {
        if (!separate) return Data(name, CookieManager.getInstance(), WebStorage.getInstance(), ServiceWorkerController.getInstance())
        val profile: Profile = ProfileStore.getInstance().getOrCreateProfile(name)
        return Data(name, profile.cookieManager, profile.webStorage, profile.serviceWorkerController)
    }

    /** The name of a new Incognito session's profile. */
    fun newPrivate(): String {
        check(separate)
        removeLeftovers()
        // Written at once: it is what a start after a crash goes by.
        prefs.edit(commit = true) { putBoolean(USED_PRIVATE, true) }
        return PRIVATE + UUID.randomUUID()
    }

    /** Forget everything a profile's pages stored, then run [done]. */
    @SuppressLint("RequiresFeature")
    fun clear(data: Data, done: () -> Unit = {}) {
        if (supports(WebViewFeature.DELETE_BROWSING_DATA)) {
            WebStorageCompat.deleteBrowsingData(data.storage) { done() }
        } else {
            data.storage.deleteAllData()
            data.cookies.removeAllCookies { done() }
            data.cookies.flush()
        }
    }

    /** Forget Normal's sign-ins, site data, and cache, with no page of it open. */
    fun clearNormal(done: () -> Unit) = clear(open(NORMAL), done)

    /**
     * Once the main thread has nothing better to do, delete what an earlier run's Incognito sessions left.
     * WebView takes a moment to load, so this happens only after a run that had one.
     */
    fun removeLeftoversLater() {
        if (prefs.getBoolean(USED_PRIVATE, false)) Looper.getMainLooper().queue.addIdleHandler { removeLeftovers(); false }
    }

    /**
     * Delete the profiles of the Incognito sessions of earlier runs. One can't be deleted in the run that
     * used it, so [clear] empties it then and its folder goes here.
     */
    @SuppressLint("RequiresFeature")
    private fun removeLeftovers() {
        if (checked) return
        checked = true
        if (!prefs.getBoolean(USED_PRIVATE, false)) return
        try {
            if (!separate) return
            val store = ProfileStore.getInstance()
            store.allProfileNames.filter { it.startsWith(PRIVATE) }.forEach(store::deleteProfile)
            prefs.edit { remove(USED_PRIVATE) }
        } catch (error: RuntimeException) {
            // WebView is missing or being updated: the next start tries again.
            Log.w(TAG, "an Incognito profile couldn't be deleted yet: ${error.javaClass.simpleName}")
        }
    }

    companion object {
        const val NORMAL = "normal"
        private const val PRIVATE = "incognito-"
        private const val USED_PRIVATE = "used_private"
        private const val TAG = "BrowserProfiles"

        /** Whether this phone's WebView can do [feature]; false without a working WebView. */
        fun supports(feature: String): Boolean = try {
            WebViewFeature.isFeatureSupported(feature)
        } catch (error: RuntimeException) {
            false
        }
    }
}
