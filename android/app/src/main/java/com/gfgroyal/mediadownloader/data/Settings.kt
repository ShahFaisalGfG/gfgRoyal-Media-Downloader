package com.gfgroyal.mediadownloader.data

import android.content.Context
import android.content.SharedPreferences
import com.gfgroyal.mediadownloader.BuildConfig
import com.gfgroyal.mediadownloader.core.DEFAULT_SEARCH
import com.gfgroyal.mediadownloader.core.DNS_AUTO
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.FormatDefaults
import com.gfgroyal.mediadownloader.core.LANGUAGE_ORIGINAL
import com.gfgroyal.mediadownloader.core.LANGUAGE_PHONE
import com.gfgroyal.mediadownloader.core.ThemeDefaults
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONException
import org.json.JSONObject

/** The choices Settings shows, and the app's own records (when yt-dlp was last checked, its version). */
data class Preferences(
    /** "auto" (from the link: music sites save audio), "video", or "audio". */
    val saveAs: String = "auto",
    val maxHeight: Int = 1080,
    val container: String = "mp4",
    val audioFormat: String = "mp3",
    val audioQuality: Int = FormatDefaults.DEFAULT_AUDIO_QUALITY,
    val subtitles: String = "none",
    val subtitleLangs: String = "en.*",
    val embedThumbnail: Boolean = true,
    val embedMetadata: Boolean = true,
    /** Songs get timed lyrics: the site's captions, else an LRCLIB lookup ([lyricsOnline]). */
    val lyrics: Boolean = true,
    val lyricsOnline: Boolean = true,
    /** The gfgLock vault this app is paired with ("" for none), and whether new downloads go into it. */
    val vaultId: String = "",
    val vaultName: String = "",
    val vaultFingerprint: String = "",
    /** The name of every vault this app was paired with, by its id: its downloads stay in the list after unpairing. */
    val vaultNames: Map<String, String> = emptyMap(),
    val saveToVault: Boolean = false,
    /** F-Droid's build updates yt-dlp only after a yes, and asks once by itself ([toolsAsked]). */
    val toolsAutoUpdate: Boolean = !BuildConfig.FDROID,
    val toolsAsked: Boolean = !BuildConfig.FDROID,
    val toolsChannel: String = "stable",
    val toolsTag: String = "",
    val toolsCheckedAt: Long = 0,
    /** Whether the app looks for a new version of itself once a day (F-Droid's build never does). */
    val appAutoCheck: Boolean = true,
    val appCheckedAt: Long = 0,
    /** "system" (follow the phone's light or dark mode), "light", or "dark". */
    val theme: String = ThemeDefaults.DEFAULT_THEME,
    /** Debug builds only: every fallback the kit has (no blur, no motion), to test them on any phone. */
    val forceSimpleEffects: Boolean = false,
    /** The save folder picked in Settings (a document-tree address, "" for Download/gfgRoyal), and its name. */
    val saveTreeUri: String = "",
    val saveTreeName: String = "",
    /** The video player's subtitles ("on" shows them when a video has some, "off"), and the languages it prefers (core/Playback.kt). */
    val playerSubtitles: String = "on",
    val playerSubtitleLanguage: String = LANGUAGE_PHONE,
    val playerAudioLanguage: String = LANGUAGE_ORIGINAL,
    /** Whether the queue's next video starts when one ends. */
    val playerNext: Boolean = true,
    /** The Browser's search engine, and a custom one's address (core/Sources.kt). */
    val search: String = DEFAULT_SEARCH,
    val searchCustom: String = "",
    /** The DNS server for the Browser and every download, and a custom one's address (core/SecureDns.kt). */
    val dns: String = DNS_AUTO,
    val dnsCustom: String = "",
    /** Whether the Browser blocks ads and trackers, but for the sites where they are allowed, and when it last looked for newer lists. */
    val blockAds: Boolean = true,
    val allowedSites: List<String> = emptyList(),
    val blockerCheckedAt: Long = 0,
    /** Whether pages that forbid zooming can be zoomed too. */
    val zoomAnyPage: Boolean = false,
    /** The Library shows its files as rows instead of a grid. */
    val libraryAsList: Boolean = false,
    /** Whether open Incognito tabs ask for the phone's screen lock after the app was left. */
    val lockIncognito: Boolean = false,
) {
    /** The download options for one kind, from these choices. */
    fun options(kind: String): DownloadOptions = DownloadOptions(
        kind = kind,
        maxHeight = maxHeight,
        container = container,
        audioFormat = audioFormat,
        audioQuality = audioQuality,
        subtitles = if (kind == "video") subtitles else "none",
        subtitleLangs = subtitleLangs,
        embedThumbnail = embedThumbnail,
        embedMetadata = embedMetadata,
        lyrics = lyrics,
        lyricsOnline = lyricsOnline,
        vault = if (saveToVault) vaultId else "",
        vaultPin = if (saveToVault) vaultFingerprint else "",
    ).validate()
}

/** Preferences kept in SharedPreferences, published as a StateFlow for the screens. */
class Settings(context: Context) {
    private val prefs: SharedPreferences = context.getSharedPreferences("settings", Context.MODE_PRIVATE)
    private val state = MutableStateFlow(read())
    val flow: StateFlow<Preferences> = state.asStateFlow()
    val current: Preferences get() = state.value

    private fun read(): Preferences {
        val defaults = Preferences()
        return Preferences(
            saveAs = prefs.getString("save_as", defaults.saveAs) ?: defaults.saveAs,
            maxHeight = prefs.getInt("max_height", defaults.maxHeight),
            container = prefs.getString("container", defaults.container) ?: defaults.container,
            audioFormat = prefs.getString("audio_format", defaults.audioFormat) ?: defaults.audioFormat,
            audioQuality = prefs.getInt("audio_quality", defaults.audioQuality),
            subtitles = prefs.getString("subtitles", defaults.subtitles) ?: defaults.subtitles,
            subtitleLangs = prefs.getString("subtitle_langs", defaults.subtitleLangs) ?: defaults.subtitleLangs,
            embedThumbnail = prefs.getBoolean("embed_thumbnail", defaults.embedThumbnail),
            embedMetadata = prefs.getBoolean("embed_metadata", defaults.embedMetadata),
            lyrics = prefs.getBoolean("lyrics", defaults.lyrics),
            lyricsOnline = prefs.getBoolean("lyrics_online", defaults.lyricsOnline),
            vaultId = prefs.getString("vault_id", "").orEmpty(),
            vaultName = prefs.getString("vault_name", "").orEmpty(),
            vaultFingerprint = prefs.getString("vault_fingerprint", "").orEmpty(),
            vaultNames = readNames(prefs.getString("vault_names", "").orEmpty()) + currentVault(),
            saveToVault = prefs.getBoolean("save_to_vault", false),
            toolsAutoUpdate = prefs.getBoolean("tools_auto_update", defaults.toolsAutoUpdate),
            toolsAsked = prefs.getBoolean("tools_asked", defaults.toolsAsked),
            toolsChannel = prefs.getString("tools_channel", defaults.toolsChannel) ?: defaults.toolsChannel,
            toolsTag = prefs.getString("tools_tag", defaults.toolsTag) ?: defaults.toolsTag,
            toolsCheckedAt = prefs.getLong("tools_checked_at", 0),
            appAutoCheck = prefs.getBoolean("app_auto_check", defaults.appAutoCheck),
            appCheckedAt = prefs.getLong("app_checked_at", 0),
            theme = prefs.getString("theme", null)?.takeIf { it in ThemeDefaults.SUPPORTED_THEMES } ?: defaults.theme,
            forceSimpleEffects = prefs.getBoolean("force_simple_effects", false),
            saveTreeUri = prefs.getString("save_tree_uri", "").orEmpty(),
            saveTreeName = prefs.getString("save_tree_name", "").orEmpty(),
            playerSubtitles = prefs.getString("player_subtitles", defaults.playerSubtitles) ?: defaults.playerSubtitles,
            playerSubtitleLanguage = prefs.getString("player_subtitle_language", defaults.playerSubtitleLanguage) ?: defaults.playerSubtitleLanguage,
            playerAudioLanguage = prefs.getString("player_audio_language", defaults.playerAudioLanguage) ?: defaults.playerAudioLanguage,
            playerNext = prefs.getBoolean("player_next", defaults.playerNext),
            search = prefs.getString("search", defaults.search) ?: defaults.search,
            searchCustom = prefs.getString("search_custom", "").orEmpty(),
            dns = prefs.getString("dns", defaults.dns) ?: defaults.dns,
            dnsCustom = prefs.getString("dns_custom", "").orEmpty(),
            blockAds = prefs.getBoolean("block_ads", defaults.blockAds),
            allowedSites = prefs.getString("allowed_sites", "").orEmpty().split('\n').filter { it.isNotEmpty() },
            blockerCheckedAt = prefs.getLong("blocker_checked_at", 0),
            zoomAnyPage = prefs.getBoolean("zoom_any_page", defaults.zoomAnyPage),
            libraryAsList = prefs.getBoolean("library_as_list", defaults.libraryAsList),
            lockIncognito = prefs.getBoolean("lock_incognito", false),
        ).let { saved -> if (runCatching { saved.options("video"); saved.options("audio") }.isSuccess) saved else defaults }
    }

    /** The paired vault's name by its id, for a pairing made before the names were kept. */
    private fun currentVault(): Map<String, String> {
        val id = prefs.getString("vault_id", "").orEmpty()
        return if (id.isEmpty()) emptyMap() else mapOf(id to prefs.getString("vault_name", "").orEmpty())
    }

    private fun readNames(saved: String): Map<String, String> = try {
        val names = JSONObject(saved.ifEmpty { "{}" })
        names.keys().asSequence().associateWith { names.optString(it) }
    } catch (_: JSONException) {
        emptyMap()
    }

    /** Save a change; a choice the options would refuse is not kept. */
    @Synchronized
    fun update(change: (Preferences) -> Preferences) {
        val next = change(state.value)
        next.options("video")
        next.options("audio")
        prefs.edit()
            .putString("save_as", next.saveAs)
            .putInt("max_height", next.maxHeight)
            .putString("container", next.container)
            .putString("audio_format", next.audioFormat)
            .putInt("audio_quality", next.audioQuality)
            .putString("subtitles", next.subtitles)
            .putString("subtitle_langs", next.subtitleLangs)
            .putBoolean("embed_thumbnail", next.embedThumbnail)
            .putBoolean("embed_metadata", next.embedMetadata)
            .putBoolean("lyrics", next.lyrics)
            .putBoolean("lyrics_online", next.lyricsOnline)
            .putString("vault_id", next.vaultId)
            .putString("vault_name", next.vaultName)
            .putString("vault_fingerprint", next.vaultFingerprint)
            .putString("vault_names", JSONObject(next.vaultNames).toString())
            .putBoolean("save_to_vault", next.saveToVault && next.vaultId.isNotEmpty())
            .putBoolean("tools_auto_update", next.toolsAutoUpdate)
            .putBoolean("tools_asked", next.toolsAsked)
            .putString("tools_channel", next.toolsChannel)
            .putString("theme", next.theme.takeIf { it in ThemeDefaults.SUPPORTED_THEMES } ?: ThemeDefaults.DEFAULT_THEME)
            .putBoolean("force_simple_effects", next.forceSimpleEffects)
            .putString("save_tree_uri", next.saveTreeUri)
            .putString("save_tree_name", next.saveTreeName)
            .putString("player_subtitles", next.playerSubtitles)
            .putString("player_subtitle_language", next.playerSubtitleLanguage)
            .putString("player_audio_language", next.playerAudioLanguage)
            .putBoolean("player_next", next.playerNext)
            .putString("search", next.search)
            .putString("search_custom", next.searchCustom)
            .putString("dns", next.dns)
            .putString("dns_custom", next.dnsCustom)
            .putBoolean("block_ads", next.blockAds)
            .putString("allowed_sites", next.allowedSites.joinToString("\n"))
            .putLong("blocker_checked_at", next.blockerCheckedAt)
            .putBoolean("zoom_any_page", next.zoomAnyPage)
            .putBoolean("library_as_list", next.libraryAsList)
            .putBoolean("lock_incognito", next.lockIncognito)
            .putString("tools_tag", next.toolsTag)
            .putLong("tools_checked_at", next.toolsCheckedAt)
            .putBoolean("app_auto_check", next.appAutoCheck)
            .putLong("app_checked_at", next.appCheckedAt)
            .apply()
        state.value = next
    }
}
