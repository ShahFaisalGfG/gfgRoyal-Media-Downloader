package com.gfgroyal.mediadownloader.ui

import android.app.Application
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.util.Log
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.gfgroyal.mediadownloader.BuildConfig
import com.gfgroyal.mediadownloader.MediaDownloaderApp
import com.gfgroyal.mediadownloader.app
import com.gfgroyal.mediadownloader.browser.Offer
import com.gfgroyal.mediadownloader.core.Analysis
import com.gfgroyal.mediadownloader.core.DownloadOptions
import com.gfgroyal.mediadownloader.core.FIRST_RESULTS
import com.gfgroyal.mediadownloader.core.FeedError
import com.gfgroyal.mediadownloader.core.MIX_LIMIT
import com.gfgroyal.mediadownloader.core.MORE_RESULTS
import com.gfgroyal.mediadownloader.core.QuickInfo
import com.gfgroyal.mediadownloader.core.SearchResult
import com.gfgroyal.mediadownloader.core.Site
import com.gfgroyal.mediadownloader.core.Snapshot
import com.gfgroyal.mediadownloader.core.Source
import com.gfgroyal.mediadownloader.core.array
import com.gfgroyal.mediadownloader.core.autoKind
import com.gfgroyal.mediadownloader.core.browserMayHelp
import com.gfgroyal.mediadownloader.core.chosenDns
import com.gfgroyal.mediadownloader.core.cleanQuery
import com.gfgroyal.mediadownloader.core.findLink
import com.gfgroyal.mediadownloader.core.isMix
import com.gfgroyal.mediadownloader.core.isSearch
import com.gfgroyal.mediadownloader.core.obj
import com.gfgroyal.mediadownloader.core.pageSource
import com.gfgroyal.mediadownloader.core.parseInfo
import com.gfgroyal.mediadownloader.core.parseLrc
import com.gfgroyal.mediadownloader.core.readFirst
import com.gfgroyal.mediadownloader.core.resolveSite
import com.gfgroyal.mediadownloader.core.siteByKey
import com.gfgroyal.mediadownloader.core.sourceFromUrl
import com.gfgroyal.mediadownloader.core.text
import com.gfgroyal.mediadownloader.core.urlSplit
import com.gfgroyal.mediadownloader.core.videoLink
import com.gfgroyal.mediadownloader.data.Job
import com.gfgroyal.mediadownloader.data.JobState
import com.gfgroyal.mediadownloader.data.LibraryItem
import com.gfgroyal.mediadownloader.data.Preferences
import com.gfgroyal.mediadownloader.data.sidecarFiles
import com.gfgroyal.mediadownloader.download.DownloadQueue
import com.gfgroyal.mediadownloader.engine.AnalyzeError
import com.gfgroyal.mediadownloader.engine.BlockerState
import com.gfgroyal.mediadownloader.engine.PairedVault
import com.gfgroyal.mediadownloader.engine.UpdateCheck
import com.gfgroyal.mediadownloader.player.AudioPlayer
import com.gfgroyal.mediadownloader.player.AudioState
import java.io.IOException
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job as CoroutineJob
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.mapLatest
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject

/** A song's lyrics: lines with times (from an .lrc), or plain text without them. */
sealed interface SongLyrics {
    data class Timed(val cues: List<com.gfgroyal.mediadownloader.core.Cue>) : SongLyrics
    data class Plain(val text: String) : SongLyrics
}

/** A download in the list: its stored state, its live progress while it runs, the files it saved that are there, and [gone], how many are in the Trash. */
data class JobRow(val job: Job, val live: Snapshot?, val files: List<LibraryItem> = emptyList(), val gone: Int = 0) : DownloadItem {
    /** It finished, and nothing it saved is there any more: the Library's Trash has it. */
    val deleted: Boolean get() = job.state == JobState.DONE && files.isEmpty() && gone > 0

    val options: DownloadOptions? by lazy { runCatching { DownloadOptions.fromJson(job.optionsJson) }.getOrNull() }

    /** The id of the vault it goes into, "" for none. */
    val vault: String get() = options?.vault.orEmpty()

    /** What it saves: "video", "audio", or "image". */
    val kind: String get() = files.firstOrNull()?.kind ?: options?.kind ?: "video"

    /** The link it can be downloaded from again: a song saved from a video has the video's. "" for a private download. */
    val link: String get() = job.url.takeIf(::isWebLink) ?: files.singleOrNull()?.sourceUrl.orEmpty()
}

private fun isWebLink(url: String): Boolean = url.startsWith("https://") || url.startsWith("http://")

/** The link in the sheet. */
sealed interface LinkState {
    data object Idle : LinkState

    /**
     * A link being read or read: the sheet can save it from the start, and fills in as details arrive.
     * [quick] is its title and thumbnail, and [analysis] its qualities (or, for a list, its videos). For a
     * video opened inside a playlist both are the video's, and [list] is the playlist once it is asked for.
     */
    data class Open(
        val url: String,
        val source: Source,
        val kind: String,
        val quick: QuickInfo? = null,
        val analysis: Analysis? = null,
        val list: Analysis? = null,
        val listError: String = "",
        /** The next videos of a mix are being read. */
        val loadingMore: Boolean = false,
        /** From an open page of the Browser: the video's details, which it downloads from; [url] is that page. */
        val info: JsonObject? = null,
        /** From an Incognito page: [url] is "", and nothing of it is kept. */
        val private: Boolean = false,
        /** How many more videos that page has. */
        val others: Int = 0,
        /** Asked for by Download again, so what was downloaded before is downloaded all the same. */
        val again: Boolean = false,
    ) : LinkState {
        /** The link is a video opened inside a playlist, so either may be meant. */
        val inList: Boolean get() = source.videoId.isNotEmpty()
    }

    /** [signIn] is the site to sign in to, when an account there is what the link needs; [browse] when its page may still play. */
    data class Failed(val url: String, val message: String, val signIn: Site? = null, val browse: Boolean = false) : LinkState
}

/** A search and the results found so far; [music] searches YouTube Music's songs. */
data class SearchState(
    val query: String,
    val music: Boolean,
    val limit: Int = FIRST_RESULTS,
    val loading: Boolean = true,
    val results: List<SearchResult> = emptyList(),
    val error: String = "",
)

/** What the user picked in the link sheet: [urls] are the ticked videos' own links; [vault] saves into the paired gfgLock vault; [again] when its file is here already. */
data class Choice(val kind: String, val maxHeight: Int, val audioFormat: String, val items: String, val videoOnly: Boolean,
                  val vault: Boolean, val urls: List<String> = emptyList(), val again: Boolean = false)

class MainViewModel(application: Application) : AndroidViewModel(application) {
    private val graph = application.app
    /** Short messages for the snackbar. */
    val messages: SharedFlow<String> = graph.messages

    val prefs: StateFlow<Preferences> = graph.settings.flow
    private val openVaults = MutableStateFlow<Set<String>>(emptySet())
    /** The vaults whose downloads are shown, since gfgLock had their password or fingerprint. */
    val shownVaults: StateFlow<Set<String>> = openVaults.asStateFlow()
    private val vaultTotals = VaultTotals()
    private val rows = combine(graph.db.jobs().all(), graph.queue.live, graph.db.library().all(),
        graph.queue.hiddenNames, openVaults) { saved, live, files, names, open ->
        val byJob = files.groupBy { it.jobId }
        saved.map { job ->
            // A private download's title is only here, and only until it is done; one for a vault has its name while the vault is shown.
            val name = names[job.id]
            val named = when {
                name == null -> job
                job.intoVault -> if (job.vault in open) job.copy(title = name.title.ifEmpty { job.title }, thumbnail = name.thumbnail) else job
                job.isPrivate -> job.copy(title = name.title)
                else -> job
            }
            val (gone, there) = byJob[job.id].orEmpty().sortedBy { file -> file.id }.partition { file -> file.missing }
            JobRow(named, live[job.id], there, gone.size)
        }.filterNot { it.deleted }
    }
    val jobs: StateFlow<List<DownloadItem>> = combine(rows, graph.queue.savedToVaults, openVaults, prefs) { rows, saved, open, prefs ->
        vaultTotals.group(rows, prefs.vaultNames, saved, open)
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())
    val library: StateFlow<List<LibraryItem>> = graph.db.library().all().map { files -> files.filter { !it.missing } }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    /** The files that were deleted or moved away and can be downloaded again. */
    val trash: StateFlow<List<LibraryItem>> = graph.db.library().all().map { files -> files.filter { it.missing && it.sourceUrl.isNotEmpty() } }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    private val link = MutableStateFlow<LinkState>(LinkState.Idle)
    val linkState: StateFlow<LinkState> = link.asStateFlow()
    private var reading: CoroutineJob? = null
    private var listing: CoroutineJob? = null

    private val searching = MutableStateFlow<SearchState?>(null)
    val searchState: StateFlow<SearchState?> = searching.asStateFlow()
    private var searchJob: CoroutineJob? = null

    private val tools = MutableStateFlow(ToolsState())
    val toolsState: StateFlow<ToolsState> = tools.asStateFlow()
    private val appUpdate = MutableStateFlow<AppUpdateState>(AppUpdateState.Idle)
    val appUpdateState: StateFlow<AppUpdateState> = appUpdate.asStateFlow()

    // Links read or being read, so opening one again is instant.
    private val reads = LinkedHashMap<String, Deferred<Analysis>>()

    // The failed downloads whose Sign in was tapped, by the site they wait for, and the link that does.
    private val awaitingSignIn = mutableMapOf<Long, String>()
    private var awaitingLink: LinkState.Failed? = null

    init {
        viewModelScope.launch { graph.queue.recover() }
        viewModelScope.launch { graph.signIns.saved.collect(::goOnAfterSignIn) }
        graph.updateToolsIfDue()
        // The app's own update check, once a day, as the desktop's: Settings shows what it found.
        if (!BuildConfig.FDROID && prefs.value.appAutoCheck && System.currentTimeMillis() - prefs.value.appCheckedAt > MediaDownloaderApp.DAY_MILLIS) checkAppUpdate(quiet = true)
    }

    /** A download's Sign in was tapped: it is tried again once its site is signed in. */
    fun awaitSignIn(id: Long, site: Site) {
        awaitingSignIn[id] = site.key
    }

    /** The link sheet's Sign in was tapped: the sheet makes room for the site, and opens again once that is signed in. */
    fun leaveForSignIn() {
        awaitingLink = link.value as? LinkState.Failed
        closeLink()
    }

    /** The site [key] was signed in to: read again the link that needed it, and run the downloads waiting for it. */
    private suspend fun goOnAfterSignIn(key: String) {
        (link.value as? LinkState.Failed ?: awaitingLink)?.takeIf { it.signIn?.key == key && it.url.isNotEmpty() }?.let {
            awaitingLink = null
            readLink(it.url)
        }
        val ready = awaitingSignIn.filterValues { it == key }.keys.toList()
        ready.forEach { id ->
            awaitingSignIn.remove(id)
            graph.queue.resume(id)
        }
    }

    fun say(message: String) = graph.say(message)

    /** The kind Save as gives a link: Auto saves music sites' links as audio. */
    fun kindFor(url: String, saveAs: String = prefs.value.saveAs): String = if (saveAs == "auto") autoKind(url) else saveAs

    /** Save as also picks what the box searches, as on the desktop: Audio searches YouTube Music, the rest YouTube. */
    fun setSaveAs(value: String) {
        graph.settings.update { it.copy(saveAs = value) }
        searching.value?.let { shown -> if (shown.music != searchesMusic()) search(shown.query) }
    }

    /** Whether the box searches YouTube Music's songs (Save as Audio) instead of YouTube's videos. */
    fun searchesMusic(saveAs: String = prefs.value.saveAs): Boolean = saveAs == "audio"

    /** Paste link: read the clipboard's link, or say there is none. */
    fun pasteLink(clipboard: String?) {
        val url = findLink(clipboard.orEmpty())
        if (url.isEmpty()) say("No link to paste") else readLink(url)
    }

    /** A link shared from another app: read it for the link sheet, or say there is none. */
    fun readShared(text: String) {
        val url = findLink(text)
        if (url.isEmpty()) say("No link found") else readLink(url)
    }

    /** The box's Go: words search, a link is read. */
    fun submit(text: String) {
        if (isSearch(text)) search(text) else readLink(text)
    }

    /** Search YouTube or YouTube Music; results show as they arrive. */
    fun search(query: String, limit: Int = FIRST_RESULTS) {
        val words = cleanQuery(query)
        if (words.isEmpty()) return
        searchJob?.cancel()
        val state = SearchState(words, searchesMusic(), limit)
        searching.value = state
        searchJob = viewModelScope.launch {
            try {
                val options = prefs.value.options(if (state.music) "audio" else "video")
                graph.analyzer.search(words, state.music, options, limit) { result ->
                    searching.update { current -> current?.takeIf { it.query == words }?.let { it.copy(results = it.results + result) } }
                }
                searching.update { it?.copy(loading = false) }
            } catch (error: AnalyzeError) {
                searching.update { it?.copy(loading = false, error = error.failure.category.final) }
            }
        }
    }

    /** Read past the first results. */
    fun moreResults() {
        searching.value?.let { search(it.query, MORE_RESULTS) }
    }

    fun closeSearch() {
        searchJob?.cancel()
        searching.value = null
    }

    /** Queue a search result straight away: a song as audio, a video as Save as decides. One that is here already opens its sheet, which says so. */
    fun downloadResult(result: SearchResult, fromMusic: Boolean) {
        val kind = if (fromMusic) "audio" else kindFor(result.url)
        val options = prefs.value.options(kind)
        viewModelScope.launch {
            val copy = savedCopy(result.url, options)
            if (copy?.same == true) readLink(result.url, kind)
            else enqueue(result.url, options, result.title, result.thumbnail, note = copy?.let { ". ${it.text}" }.orEmpty())
        }
    }

    private suspend fun savedCopy(url: String, options: DownloadOptions): DownloadQueue.SavedCopy? {
        val source = runCatching { sourceFromUrl(url) }.getOrNull() ?: return null
        return graph.queue.savedCopy(url, source, options)
    }

    /** The file the sheet's link was saved as before, for what is picked there; null for none. */
    suspend fun savedCopy(state: LinkState.Open, choice: Choice): DownloadQueue.SavedCopy? {
        if (state.private) return null
        val options = prefs.value.copy(saveToVault = choice.vault).options(choice.kind).copy(maxHeight = choice.maxHeight, audioFormat = choice.audioFormat)
        val offered = state.analysis?.heights.orEmpty()
        return when {
            state.info != null -> graph.queue.savedCopy(state.url, state.source, options, offered, fromPage = true)
            !state.inList -> graph.queue.savedCopy(state.url, state.source, options, offered)
            choice.videoOnly -> graph.queue.savedCopy(videoLink(state.source, state.url), readFirst(state.source), options, offered)
            else -> null
        }
    }

    /** Download again: the link's sheet with its file's type picked, to keep or to change. */
    fun downloadAgain(url: String, kind: String) = readLink(url, savedKind(kind), again = true)

    /** Download deleted files again: one opens its link's sheet, and several are queued with the choices in Settings. */
    fun downloadAgain(files: List<LibraryItem>) {
        val links = files.distinctBy { it.sourceUrl to savedKind(it.kind) }
        links.singleOrNull()?.let { return downloadAgain(it.sourceUrl, it.kind) }
        add("Added ${links.size} to downloads") {
            links.forEach { graph.queue.enqueue(it.sourceUrl, prefs.value.options(savedKind(it.kind)).copy(ignoreArchive = true), it.title, it.thumbnail) }
            true
        }
    }

    /** The kind to download a file of [kind] as: a post's pictures come with its videos. */
    private fun savedKind(kind: String) = if (kind == "audio") "audio" else "video"

    /** Read a typed or pasted link's details for the link sheet, to be saved as [kind] unless Save as decides; [again] for a file downloaded before. */
    fun readLink(text: String, kind: String = "", again: Boolean = false) {
        val url = findLink(text).ifEmpty { text.trim() }
        val source = try {
            sourceFromUrl(url)
        } catch (error: IllegalArgumentException) {
            say(error.message.orEmpty())
            return
        }
        reading?.cancel()
        listing?.cancel()
        link.value = LinkState.Open(url, source, kind.ifEmpty { kindFor(url) }, again = again)
        val target = readTarget(source, url)
        reading = viewModelScope.launch {
            // The title shows in about a second while yt-dlp reads the rest.
            val quick = launch {
                graph.analyzer.quickInfo(readFirst(source), target)
                    ?.let { info -> updateOpen(url) { it.copy(quick = info) } }
            }
            val (analysis, problem) = read(target)
            quick.cancel()
            if (analysis != null) updateOpen(url) { it.copy(analysis = analysis) }
            else link.value = LinkState.Failed(url, problem.message, problem.signIn, problem.browse)
        }
    }

    /** What the Browser offers: a page's video, or the page's link to read. */
    fun take(offer: Offer) {
        when (offer) {
            is Offer.Video -> showPageVideo(offer)
            is Offer.Link -> if (offer.private) readPrivate(offer.url) else readLink(offer.url)
            Offer.Forget -> if ((link.value as? LinkState.Open)?.private == true) closeLink()
        }
    }

    private fun showPageVideo(offer: Offer.Video) {
        closeLink()
        val kind = kindFor(offer.page)
        val read = parseInfo(offer.info, prefs.value.options(kind))
        val url = if (offer.private) "" else offer.page
        link.value = LinkState.Open(url, pageSource(offer.info["id"].text(), offer.page, offer.private),
            // A file without a picture can only be saved as audio.
            if (read.heights.isEmpty() && onlySound(offer.info)) "audio" else kind,
            analysis = if (offer.private) read.copy(thumbnail = "") else read, info = offer.info, private = offer.private, others = offer.others)
    }

    private fun onlySound(info: JsonObject): Boolean = info["formats"].array.orEmpty().all { it.obj?.get("vcodec").text() == "none" }

    /** Read the link of a page open in Incognito, without a sign-in and without keeping anything of it. */
    private fun readPrivate(page: String) {
        closeLink()
        val source = try {
            sourceFromUrl(page)
        } catch (error: IllegalArgumentException) {
            say(error.message.orEmpty())
            return
        }
        val kind = kindFor(page)
        link.value = LinkState.Open("", readFirst(source), kind, private = true)
        reading = viewModelScope.launch {
            try {
                val info = graph.analyzer.readPrivate(readTarget(source, page), prefs.value.options(kind))
                val read = parseInfo(info, prefs.value.options(kind))
                updateOpen("") { it.copy(analysis = read.copy(thumbnail = ""), info = info) }
            } catch (error: AnalyzeError) {
                link.value = LinkState.Failed("", error.failure.whileReading)
            } catch (error: IllegalArgumentException) {
                link.value = LinkState.Failed("", error.message.orEmpty())
            } catch (error: kotlinx.coroutines.CancellationException) {
                throw error
            } catch (error: Exception) {
                Log.e(TAG, "reading a private page's link failed: ${error.javaClass.name}")
                link.value = LinkState.Failed("", UNREADABLE)
            }
        }
    }

    /** Read the playlist of a video opened inside one, when the sheet's Whole playlist is picked. */
    fun readList() {
        val state = link.value as? LinkState.Open ?: return
        if (!state.inList || state.list != null || listing?.isActive == true) return
        updateOpen(state.url) { it.copy(listError = "") }
        listing = viewModelScope.launch {
            val (list, problem) = read(state.url)
            updateOpen(state.url) { it.copy(list = list, listError = problem.message) }
        }
    }

    /** Read the next videos of the mix in the sheet; a playlist with an end is read whole to begin with. */
    fun loadMore() {
        val state = link.value as? LinkState.Open ?: return
        if (state.loadingMore) return
        updateOpen(state.url) { it.copy(loadingMore = true) }
        listing = viewModelScope.launch {
            val more = try {
                graph.analyzer.moreOfMix(state.url, prefs.value.options(kindFor(state.url)))
            } catch (error: AnalyzeError) {
                say("No more videos found")
                null
            }
            updateOpen(state.url) { open ->
                val now = open.copy(loadingMore = false)
                if (more == null) now else if (open.inList) now.copy(list = more) else now.copy(analysis = more)
            }
        }
    }

    private fun updateOpen(url: String, change: (LinkState.Open) -> LinkState.Open) =
        link.update { state -> if (state is LinkState.Open && state.url == url) change(state) else state }

    /** What the sheet reads first: the link, or for a video opened inside a playlist, that video alone. */
    private fun readTarget(source: Source, url: String): String = if (source.videoId.isEmpty()) url else videoLink(source, url)

    /** Why a link couldn't be read, and the site to sign in to when that is what it needs. */
    private class Problem(val message: String = "", val signIn: Site? = null, val browse: Boolean = false)

    /** A link's details, or null and why it can't be read. */
    private suspend fun read(url: String): Pair<Analysis?, Problem> = try {
        readAsync(url).await() to Problem()
    } catch (error: AnalyzeError) {
        reads.remove(url)
        val site = resolveSite(urlSplit(url).hostname)
        null to Problem(error.failure.whileReading, site.takeIf { error.failure.needsSignIn && site.signsIn && siteByKey(site.key) != null },
            browserMayHelp(site.key, error.failure.category.key))
    } catch (error: kotlinx.coroutines.CancellationException) {
        throw error
    } catch (error: Exception) {
        reads.remove(url)
        Log.e(TAG, "reading $url failed", error)
        null to Problem(UNREADABLE)
    }

    /** The read of [url]: one already started, or a new one; the last few reads are kept. */
    private fun readAsync(url: String): Deferred<Analysis> {
        reads[url]?.takeIf { !it.isCancelled }?.let { return it }
        val read = viewModelScope.async {
            graph.analyzer.analyze(url, prefs.value.options(kindFor(url)))
        }
        reads[url] = read
        while (reads.size > KEPT_READS) reads.remove(reads.keys.first())?.cancel()
        return read
    }

    fun closeLink() {
        reading?.cancel()
        listing?.cancel()
        link.value = LinkState.Idle
    }

    /** Queue the link in the sheet with what the user picked; it may still be being read. */
    fun download(state: LinkState.Open, choice: Choice) {
        if (state.info != null) {
            val options = prefs.value.copy(saveToVault = choice.vault).options(choice.kind)
                .copy(maxHeight = choice.maxHeight, audioFormat = choice.audioFormat, ignoreArchive = choice.again)
            add { graph.queue.addPageVideo(state.info, state.url, options, state.private) }
            closeLink()
            if (choice.vault) forgetPictures(state)
            return
        }
        val video = state.inList && choice.videoOnly
        val url = if (video) videoLink(state.source, state.url) else state.url
        val mix = !video && isMix(state.source)
        // A mix is another one by the time it downloads, so its videos are named; unread, its first ones are taken.
        val named = if (mix) choice.urls else emptyList()
        val items = if (named.isNotEmpty()) "" else choice.items.ifEmpty { if (mix) "1:$MIX_LIMIT" else "" }
        val options = prefs.value.copy(saveToVault = choice.vault).options(choice.kind)
            .copy(maxHeight = choice.maxHeight, audioFormat = choice.audioFormat, items = items, listUrls = named, ignoreArchive = state.again || choice.again)
        val read = if (state.inList && !video) state.list else state.analysis
        val title = read?.title ?: if (state.inList && !video) "" else state.quick?.title.orEmpty()
        enqueue(url, options, title, read?.thumbnail?.ifEmpty { null } ?: state.quick?.thumbnail.orEmpty())
        closeLink()
        if (choice.vault) forgetPictures(state)
    }

    /** The sheet's pictures were kept on disk like any other; those of a download for a vault aren't. */
    private fun forgetPictures(state: LinkState.Open) {
        val shown = listOfNotNull(state.analysis, state.list)
        val pictures = shown.flatMap { read -> read.entries.map { it.thumbnail } + read.thumbnail } +
            state.quick?.thumbnail.orEmpty() + state.info?.get("thumbnail").text()
        viewModelScope.launch(Dispatchers.IO) { pictures.filter { it.isNotEmpty() }.toSet().forEach(graph::forgetPicture) }
    }

    private fun enqueue(url: String, options: DownloadOptions, title: String = "", thumbnail: String = "", note: String = "") =
        add(ADDED + note) {
            graph.queue.enqueue(url, options, title, thumbnail)
            true
        }

    /** Run [queue], which adds a download, and say [done]; false from it means that the download is listed already. */
    private fun add(done: String = ADDED, queue: suspend () -> Boolean) =
        withStorage {
            adds.value = true
            // The app's own scope: the share sheet's screen may close before this is done.
            graph.scope.launch {
                try {
                    say(if (queue()) done else "Already in downloads")
                } catch (error: IllegalArgumentException) {
                    say(error.message.orEmpty())
                } finally {
                    adds.value = false
                }
            }
        }

    private val adds = MutableStateFlow(false)
    /** True while a chosen download is being added to the queue. */
    val adding: StateFlow<Boolean> = adds.asStateFlow()

    private val needsStorage = MutableStateFlow(false)
    /** True while a download waits for Android 8 or 9's storage permission. */
    val storageNeeded: StateFlow<Boolean> = needsStorage.asStateFlow()
    private var waiting: (() -> Unit)? = null

    /** Run [action] (a download), asking for the storage permission first on the phones that need it. */
    private fun withStorage(action: () -> Unit) {
        if (graph.saver.needsPermission()) {
            waiting = action
            needsStorage.value = true
        } else {
            action()
        }
    }

    /** The storage permission's answer on Android 8 and 9. */
    fun storageAnswered(granted: Boolean) {
        needsStorage.value = false
        val next = waiting
        waiting = null
        if (granted) next?.invoke() else say("Allow storage access to download")
    }

    /** The save folder picked in Settings ([tree] null when the owner backed out). */
    fun folderPicked(tree: Uri?) {
        if (tree == null) return
        try {
            say("Saving to ${graph.saver.adoptTree(tree)}")
        } catch (error: SecurityException) {
            Log.w(TAG, "the folder grant was refused", error)
            say("That folder can't be used")
        } catch (error: java.io.IOException) {
            Log.w(TAG, "the picked folder can't be used", error)
            say("That folder can't be used")
        }
    }

    /** Save to Download/gfgRoyal again. */
    fun useDownloadFolder() = graph.saver.useDownloadFolder()

    /** The folder downloads go to now: "Download/gfgRoyal" or the picked folder's name. */
    fun saveFolderLabel(): String = graph.saver.currentRootLabel()

    fun pause(id: Long) = viewModelScope.launch { graph.queue.pause(id) }
    fun resume(id: Long) = viewModelScope.launch { graph.queue.resume(id) }
    fun cancel(id: Long) = viewModelScope.launch { graph.queue.cancel(id) }
    fun remove(id: Long) = viewModelScope.launch { graph.queue.remove(id) }
    fun remove(ids: Collection<Long>) = viewModelScope.launch { ids.forEach { graph.queue.remove(it) } }
    fun clearFinished() = viewModelScope.launch { graph.queue.clearFinished() }

    // What a vault's card does to all of its downloads, also while the app is left.
    fun pauseVault(id: String) = graph.scope.launch { graph.queue.pauseVault(id) }
    fun resumeVault(id: String) = graph.scope.launch { graph.queue.resumeVault(id) }
    fun removeVault(id: String) = graph.scope.launch { graph.queue.removeVault(id) }

    /** gfgLock's check of who asks for the vault [id]'s downloads; its answer goes to [vaultConfirmed]. */
    fun confirmIntent(id: String): Intent = graph.inbox.confirmIntent(id)

    /** Show the vault [id]'s downloads if gfgLock was given its password or fingerprint. */
    fun vaultConfirmed(id: String, confirmed: Boolean, data: Intent?) {
        if (confirmed && id.isNotEmpty()) openVaults.update { it + id }
        else graph.inbox.refusal(data).let { if (it.isNotEmpty()) say(it) }
    }

    fun hideVault(id: String) {
        openVaults.update { it - id }
        // Their pictures were kept in memory only.
        jobs.value.filterIsInstance<VaultRow>().filter { it.id == id }.flatMap { it.rows }.forEach { graph.dropPicture(it.job.thumbnail) }
    }

    /** The app was left: every vault's downloads are hidden until gfgLock is asked again. */
    fun hideVaults() = openVaults.value.forEach(::hideVault)

    /** Delete saved files and their subtitles and lyrics. */
    fun deleteFiles(files: List<LibraryItem>) = viewModelScope.launch {
        val kept = files.count { !graph.savedPlaces.delete(it) }
        say(when {
            kept > 0 -> "Couldn't delete ${if (files.size == 1) "it" else "$kept"}. Use the Files app."
            files.size == 1 -> "Deleted"
            else -> "Deleted ${files.size} files"
        })
    }

    /** Those of [files] that can be read; the others need the user's permission first. */
    suspend fun reach(files: List<LibraryItem>): List<LibraryItem> = files.mapNotNull { graph.savedPlaces.reach(it) }

    /** The saved files with these [ids]. */
    suspend fun files(ids: LongArray): List<LibraryItem> = graph.db.library().known().filter { it.id in ids }

    /** Watch over the saved files, while the app shows. */
    suspend fun watchFiles() = graph.savedPlaces.watch()

    /** The audio player's state: what plays, where, and the queue. */
    val audioState: StateFlow<AudioState> = graph.audioPlayer.state
    val audio: AudioPlayer get() = graph.audioPlayer

    /** Play the songs among [items] from [start] (the Library's Play all, or a tapped song). */
    fun playSongs(items: List<LibraryItem>, start: LibraryItem) = graph.audioPlayer.play(items, start)

    /** The playing song's lyrics, from its .lrc beside it: timed lines, plain text, or null for none. */
    @OptIn(kotlinx.coroutines.ExperimentalCoroutinesApi::class)
    val lyrics: StateFlow<SongLyrics?> = graph.audioPlayer.state.map { it.itemId }.distinctUntilChanged()
        .mapLatest { id -> id?.let { loadLyrics(it) } }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), null)

    private suspend fun loadLyrics(id: Long): SongLyrics? = withContext(Dispatchers.IO) {
        val item = graph.db.library().get(id) ?: return@withContext null
        val lrc = item.sidecarFiles.firstOrNull { it.isLyrics } ?: return@withContext null
        val text = try {
            getApplication<Application>().contentResolver.openInputStream(Uri.parse(lrc.uri))?.use { it.bufferedReader().readText() }
        } catch (error: Exception) {
            Log.i(TAG, "the lyrics couldn't be read: ${error.message}")
            null
        } ?: return@withContext null
        val cues = parseLrc(text)
        when {
            cues.isNotEmpty() -> SongLyrics.Timed(cues)
            text.isNotBlank() -> SongLyrics.Plain(text.trim())
            else -> null
        }
    }

    /** Take files off the Library; they stay on the phone. */
    fun forget(files: List<LibraryItem>) = viewModelScope.launch { graph.queue.unlist(files) }

    /** Take deleted files out of the Trash, and off Downloads. */
    fun removeFromTrash(files: List<LibraryItem>) = viewModelScope.launch { graph.queue.forgetFiles(files) }

    /** Save the sound of saved videos as songs, with the Settings audio choices. */
    fun extractAudio(videos: List<LibraryItem>) = withStorage {
        viewModelScope.launch {
            videos.forEach { graph.queue.extractAudio(it, prefs.value.options("audio")) }
            say("Saving the audio")
        }
    }

    /** The sites signed in to, by key, with when each sign-in ends (0 = unknown). */
    val signIns: StateFlow<Map<String, Long>> = graph.signIns.flow

    /** gfgLock is installed, so downloads can go into one of its vaults. */
    val gfgLockInstalled: Boolean get() = graph.inbox.installed

    /** gfgLock's pairing screen, where the user picks a vault and types its password. */
    fun pairIntent(): Intent = graph.inbox.pairIntent()

    /** Keep the vault gfgLock's pairing screen returned; with [save], new downloads then go into it. */
    fun paired(data: Intent?, save: Boolean = true) {
        val vault = graph.inbox.paired(data) ?: return
        updatePrefs { it.copy(vaultId = vault.id, vaultName = vault.name, vaultFingerprint = vault.fingerprint, vaultNames = it.vaultNames + (vault.id to vault.name),
            saveToVault = save) }
        say("Paired with ${vault.name}")
    }

    /** Move saved files into the paired vault, also while the app is left. */
    fun moveToVault(files: List<LibraryItem>) {
        if (files.isEmpty()) return
        val vault = prefs.value.let { PairedVault(it.vaultId, it.vaultName, it.vaultFingerprint) }
        say("Moving ${if (files.size == 1) "it" else "${files.size} files"} to ${vault.name}")
        graph.scope.launch {
            val done = graph.vaultMove.move(vault, files)
            say(when {
                done.problem.isNotEmpty() ->
                    (if (done.moved > 0) "${done.moved} of ${files.size} moved to ${vault.name}. " else "") + done.problem.replaceFirstChar(Char::uppercase)
                done.undeleted > 0 -> "In ${vault.name} now, but Android didn't allow taking ${if (done.undeleted == 1) "a file" else "${done.undeleted} files"} off the phone. Use the Files app."
                else -> "Moved to ${vault.name}"
            })
        }
    }

    fun unpairVault() {
        val prefs = prefs.value
        viewModelScope.launch(Dispatchers.IO) {
            graph.inbox.unpair(PairedVault(prefs.vaultId, prefs.vaultName, prefs.vaultFingerprint))
        }
        updatePrefs { it.copy(vaultId = "", vaultName = "", vaultFingerprint = "", saveToVault = false) }
    }

    /** Open gfgLock (a vault's files are there, not in the phone's folders). */
    fun openGfgLockIntent(): Intent? = graph.inbox.openIntent()

    /** Show the vault [id], or every vault with null, in gfgLock; its versions up to 0.1.0 can only be opened themselves. */
    fun openVault(context: Context, id: String?) {
        try {
            context.startActivity(graph.inbox.vaultIntent(id))
        } catch (error: ActivityNotFoundException) {
            graph.inbox.openIntent()?.let(context::startActivity) ?: say("Requires gfgLock")
        }
    }

    fun updatePrefs(change: (Preferences) -> Preferences) {
        try {
            graph.settings.update(change)
        } catch (error: IllegalArgumentException) {
            say(error.message.orEmpty())
        }
    }

    /** The yt-dlp version Settings shows; asked of yt-dlp only there, as starting it takes seconds. */
    fun refreshToolsVersion() {
        if (tools.value.version.isNotEmpty() || tools.value.updating) return
        viewModelScope.launch { tools.update { it.copy(version = graph.ytdlp.version()) } }
    }

    /** Whether the DNS server is being tested. */
    val testingDns: StateFlow<Boolean> get() = dnsTest.asStateFlow()
    private val dnsTest = MutableStateFlow(false)

    val blocker: StateFlow<BlockerState> get() = graph.blocker.flow

    fun blockAds(on: Boolean) = graph.blocker.turn(on)

    fun removeBlocker() = graph.blocker.remove()

    fun blockAgain(site: String) = graph.blocker.allow(site, on = false, private = false)

    /** Look for newer filter lists, and say how that went. */
    fun updateBlocker() {
        viewModelScope.launch {
            val done = graph.blocker.update()
            say(when {
                done == null || (!done.changed && done.failures.isNotEmpty()) -> "Couldn't check for blocker updates. Check your connection and try again."
                done.changed -> "The ad blocker is updated"
                else -> "The ad blocker is up to date"
            })
        }
    }

    /** Ask the DNS server chosen in Settings for a site, and say how that went. */
    fun testDns() {
        val server = graph.settings.current.let { chosenDns(it.dns, it.dnsCustom) } ?: return
        if (!dnsTest.compareAndSet(expect = false, update = true)) return
        viewModelScope.launch {
            try {
                val took = withContext(Dispatchers.IO) { graph.secureDns.measure(server) }
                say("The DNS server works ($took ms)")
            } catch (error: IOException) {
                Log.w(TAG, "the DNS server didn't answer", error)
                say("The DNS server didn't answer")
            } finally {
                dnsTest.value = false
            }
        }
    }

    /** The answer to keeping yt-dlp up to date (F-Droid's build asks): a yes updates it now, and every day. */
    fun answerToolUpdates(allowed: Boolean) {
        graph.settings.update { it.copy(toolsAutoUpdate = allowed, toolsAsked = true) }
        if (allowed) updateTools()
    }

    /** Update yt-dlp now (Settings > Download tools). */
    fun updateTools() {
        if (tools.value.updating) return
        tools.value = tools.value.copy(updating = true)
        viewModelScope.launch {
            val prefs = graph.settings.current
            try {
                val result = graph.toolUpdater.update(prefs.toolsChannel, prefs.toolsTag)
                graph.settings.update { it.copy(toolsTag = result.version, toolsCheckedAt = System.currentTimeMillis()) }
                say(if (result.changed) "yt-dlp updated to ${result.version}" else "yt-dlp is up to date")
            } catch (error: Exception) {
                Log.w(TAG, "yt-dlp update failed", error)
                say("yt-dlp couldn't be updated")
            }
            tools.value = ToolsState(version = graph.ytdlp.version())
        }
    }

    /** Check for a newer version of the app (Settings > About); [quiet] says nothing unless one is found. */
    fun checkAppUpdate(quiet: Boolean = false) {
        if (appUpdate.value is AppUpdateState.Checking || appUpdate.value is AppUpdateState.Downloading) return
        appUpdate.value = AppUpdateState.Checking
        viewModelScope.launch {
            appUpdate.value = try {
                when (val found = graph.appUpdates.check()) {
                    UpdateCheck.UpToDate -> if (quiet) AppUpdateState.Idle else AppUpdateState.UpToDate
                    is UpdateCheck.Available -> AppUpdateState.Available(found).also {
                        if (quiet) say("Update available: ${found.release.version}")
                    }
                }
            } catch (error: FeedError) {
                Log.w(TAG, "update check failed", error)
                if (quiet) AppUpdateState.Idle else AppUpdateState.Failed(error.message.orEmpty())
            }
            graph.settings.update { it.copy(appCheckedAt = System.currentTimeMillis()) }
        }
    }

    /** Download the update the check found, check it against the signed release, and offer to install it. */
    fun downloadUpdate() {
        val found = (appUpdate.value as? AppUpdateState.Available)?.found ?: return
        val file = found.file ?: return
        appUpdate.value = AppUpdateState.Downloading(found, 0f)
        viewModelScope.launch {
            appUpdate.value = try {
                val apk = graph.updateInstaller.download(found.downloadUrl, file) { done, total ->
                    appUpdate.value = AppUpdateState.Downloading(found, if (total > 0) done.toFloat() / total else 0f)
                }
                AppUpdateState.Ready(found, apk)
            } catch (error: java.io.IOException) {
                Log.w(TAG, "update download failed", error)
                AppUpdateState.Failed("Download failed")
            }
        }
    }

    /** Hand the checked update to Android's installer, or first to the page that allows it. */
    fun installUpdate(): Intent? {
        val ready = appUpdate.value as? AppUpdateState.Ready ?: return null
        if (!graph.updateInstaller.canInstall()) return graph.updateInstaller.allowIntent()
        viewModelScope.launch {
            try {
                graph.updateInstaller.install(ready.apk)
            } catch (error: java.io.IOException) {
                Log.w(TAG, "update install failed", error)
                appUpdate.value = AppUpdateState.Failed("Install failed")
            }
        }
        return null
    }

    private companion object {
        const val TAG = "MainViewModel"
        const val KEPT_READS = 4
        const val ADDED = "Added to downloads"
        const val UNREADABLE = "This link couldn't be read"
    }
}

data class ToolsState(val version: String = "", val updating: Boolean = false)

sealed interface AppUpdateState {
    data object Idle : AppUpdateState
    data object Checking : AppUpdateState
    data object UpToDate : AppUpdateState
    data class Available(val found: UpdateCheck.Available) : AppUpdateState
    data class Downloading(val found: UpdateCheck.Available, val fraction: Float) : AppUpdateState
    data class Ready(val found: UpdateCheck.Available, val apk: java.io.File) : AppUpdateState
    data class Failed(val reason: String) : AppUpdateState
}
