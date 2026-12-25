package com.gfgroyal.mediadownloader.data

import android.content.Context
import android.webkit.CookieManager
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Log
import com.gfgroyal.mediadownloader.core.Auth
import com.gfgroyal.mediadownloader.core.Cookie
import com.gfgroyal.mediadownloader.core.SITES
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.core.WebSession
import com.gfgroyal.mediadownloader.core.compareSession
import com.gfgroyal.mediadownloader.core.cookiesFromHeader
import com.gfgroyal.mediadownloader.core.dropExpired
import com.gfgroyal.mediadownloader.core.forSite
import com.gfgroyal.mediadownloader.core.formatNetscape
import com.gfgroyal.mediadownloader.core.mergeCookies
import com.gfgroyal.mediadownloader.core.parseNetscape
import com.gfgroyal.mediadownloader.core.resolveSite
import com.gfgroyal.mediadownloader.core.sessionExpiry
import com.gfgroyal.mediadownloader.core.signedIn
import com.gfgroyal.mediadownloader.core.urlSplit
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import java.io.File
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.KeyStore
import java.util.concurrent.ConcurrentHashMap
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** A cookies file handed to one run, and what it held, so the run's changes can be merged back. */
class Checkout(val site: Site, val file: File, val base: List<Cookie>) {
    val auth: Auth get() = Auth(file.path)
}

/**
 * Website sign-ins (the desktop's SignInVault): one cookie jar per site, encrypted with a key that never
 * leaves Android's keystore, in a folder that isn't backed up. A run gets a plain cookies file with only
 * the site's own cookies in its private scratch folder ([checkout]); afterwards the cookies yt-dlp
 * rotated are merged back and the plain file is wiped ([checkin]).
 *
 * Signing in happens in the Browser's Normal tabs, and a site's jar follows their session ([browser]): what
 * a page renews there, the next download uses.
 */
class SignIns(context: Context) {
    private val folder = File(context.noBackupFilesDir, "signins").apply { mkdirs() }
    private val lock = Any()
    private val state = MutableStateFlow(signedInSites())
    /** The sites signed in to, by key, with when each sign-in ends (0 = unknown). */
    val flow: StateFlow<Map<String, Long>> = state.asStateFlow()

    private val saves = MutableSharedFlow<String>(extraBufferCapacity = 4)
    /** The key of each site as its sign-in is saved, a new one or one renewed: what waited for it can go on. */
    val saved: SharedFlow<String> = saves.asSharedFlow()

    /** The cookies of the Browser's Normal tabs, once it has opened in this run. */
    @Volatile var browser: CookieManager? = null
    // What the Browser held for a site when its jar last followed it.
    private val seen = ConcurrentHashMap<String, List<Cookie>>()

    private fun file(site: Site) = File(folder, "${site.key}.bin")

    // Kept while the user wants the Browser's sign-in at the site left to the Browser.
    private fun refusal(site: Site) = File(folder, "${site.key}.no")

    private fun signedInSites(): Map<String, Long> = SITES.filter { file(it).isFile }.associate { site ->
        site.key to (runCatching { sessionExpiry(load(site), site) }.getOrDefault(0L))
    }

    fun isSignedIn(siteKey: String): Boolean = siteKey in state.value

    /** Keep [cookies] (already checked to be a sign-in) as the site's jar. */
    fun save(site: Site, cookies: List<Cookie>) {
        synchronized(lock) { write(site, cookies) }
        state.value = signedInSites()
        saves.tryEmit(site.key)
    }

    /** Forget the site's sign-in, in the Browser too. */
    fun signOut(site: Site) {
        drop(site)
        val manager = browser ?: return
        for ((address, domain) in addresses(site)) {
            for (cookie in cookiesFromHeader(manager.getCookie(address).orEmpty(), domain, 0)) {
                // Whether a cookie is the server's alone or its whole domain's isn't told, so both go.
                val ended = "${cookie.name}=; Max-Age=0; Path=/; Secure"
                manager.setCookie(address, ended)
                if (cookie.includeSubdomains) manager.setCookie(address, "$ended; Domain=$domain")
            }
        }
        manager.flush()
    }

    private fun drop(site: Site) {
        synchronized(lock) { file(site).delete() }
        seen.remove(site.key)
        state.value = signedInSites()
    }

    // ── The Browser's session ────────────────────────────────────────────────

    /** Where to ask WebView for the site's cookies, and the domain those belong to. */
    private fun addresses(site: Site): List<Pair<String, String>> = site.cookieDomains.map { domain ->
        if (domain.startsWith(".")) "https://www$domain" to domain else "https://$domain" to domain
    }

    private fun inBrowser(site: Site): List<Cookie> = browser?.let { manager ->
        addresses(site).flatMap { (address, domain) -> cookiesFromHeader(manager.getCookie(address).orEmpty(), domain, 0) }.distinctBy { it.key }
    }.orEmpty()

    /** How the Browser's session at the site stands to its downloads' sign-in. */
    fun session(site: Site): WebSession {
        val kept = if (file(site).isFile) runCatching { synchronized(lock) { load(site) } }.getOrDefault(emptyList()) else null
        return compareSession(inBrowser(site), kept, site)
    }

    /** Use the Browser's session at the site for its downloads; false when there is none. */
    fun use(site: Site): Boolean {
        val web = inBrowser(site)
        if (!signedIn(web, site)) return false
        save(site, web.map(::lasting))
        seen[site.key] = web
        refusal(site).delete()
        return true
    }

    /** Leave the Browser's sign-in at the site to the Browser. */
    fun refuse(site: Site) {
        runCatching { refusal(site).createNewFile() }.onFailure { Log.w(TAG, "an answer couldn't be kept", it) }
    }

    fun refused(site: Site): Boolean = refusal(site).isFile

    /** Bring the site's jar up to what the Browser's pages have changed since. */
    private fun follow(site: Site) {
        when (session(site)) {
            WebSession.CHANGED -> use(site)
            WebSession.SAME -> {
                val web = inBrowser(site)
                val before = seen.put(site.key, web)
                if (before != null && before != web) {
                    synchronized(lock) { write(site, mergeCookies(before, web, load(site)).map(::lasting)) }
                }
            }
            else -> Unit
        }
    }

    // WebView reports no expiry; a sign-in is kept this long, or until the site ends it.
    private fun lasting(cookie: Cookie): Cookie =
        if (cookie.expires != 0L) cookie else cookie.copy(expires = System.currentTimeMillis() / 1000 + KEEP_SECONDS)

    /** The sign-in a link's downloads use, as a plain cookies file in [runDir]; null when not signed in. */
    fun checkout(url: String, runDir: File): Checkout? {
        val site = resolveSite(urlSplit(url).hostname)
        if (!file(site).isFile) return null
        val cookies = try {
            follow(site)
            synchronized(lock) { dropExpired(forSite(load(site), site)) }
        } catch (error: GeneralSecurityException) {
            Log.w(TAG, "the ${site.label} sign-in can't be read; signing out", error)
            drop(site)
            return null
        }
        runDir.mkdirs()
        val plain = File(runDir, "cookies-${site.key}.txt")
        plain.writeText(formatNetscape(cookies))
        return Checkout(site, plain, cookies)
    }

    /** Merge the run's cookie changes into the stored jar, then wipe the plain file. */
    fun checkin(checkout: Checkout) {
        try {
            if (!checkout.file.isFile) return
            val theirs = parseNetscape(checkout.file.readText())
            synchronized(lock) {
                if (!file(checkout.site).isFile) return // signed out meanwhile: the cookies stay gone
                write(checkout.site, mergeCookies(checkout.base, theirs, load(checkout.site)))
            }
        } catch (error: Exception) {
            Log.w(TAG, "the ${checkout.site.label} sign-in couldn't be updated", error)
        } finally {
            wipe(checkout.file)
        }
    }

    private fun load(site: Site): List<Cookie> {
        val data = file(site).readBytes()
        if (data.size < IV_BYTES) throw GeneralSecurityException("the sign-in file is damaged")
        val cipher = Cipher.getInstance(CIPHER).apply {
            init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, data, 0, IV_BYTES))
            updateAAD(site.key.toByteArray())
        }
        return parseNetscape(cipher.doFinal(data, IV_BYTES, data.size - IV_BYTES).toString(Charsets.UTF_8))
    }

    private fun write(site: Site, cookies: List<Cookie>) {
        val cipher = Cipher.getInstance(CIPHER).apply {
            init(Cipher.ENCRYPT_MODE, key())
            updateAAD(site.key.toByteArray())
        }
        val sealed = cipher.iv + cipher.doFinal(formatNetscape(cookies).toByteArray())
        val temporary = File(folder, "${site.key}.tmp")
        temporary.writeBytes(sealed)
        if (!temporary.renameTo(file(site))) throw IOException("the ${site.label} sign-in couldn't be saved")
    }

    /** The app's sign-in key, made in the keystore on first use. */
    private fun key(): SecretKey {
        val store = KeyStore.getInstance(KEYSTORE).apply { load(null) }
        (store.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE).run {
            init(KeyGenParameterSpec.Builder(KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build())
            generateKey()
        }
    }

    private companion object {
        const val TAG = "SignIns"
        const val KEYSTORE = "AndroidKeyStore"
        const val KEY_ALIAS = "gfgmd-signins"
        const val CIPHER = "AES/GCM/NoPadding"
        const val IV_BYTES = 12
        const val KEEP_SECONDS = 180L * 24 * 60 * 60

        /** Overwrite a plain cookies file before deleting it. */
        fun wipe(file: File) {
            runCatching { if (file.isFile) file.writeBytes(ByteArray(file.length().toInt())) }
            file.delete()
        }
    }
}
