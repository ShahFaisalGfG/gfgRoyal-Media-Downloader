package com.gfgroyal.mediadownloader.core

import java.security.SecureRandom

/*
 * yt-dlp command lines (`gfgmd/core/command.py`). Pure functions: no I/O, so every flag is unit tested.
 *
 * Every command loads no yt-dlp configuration, plugin, or remote component, names FFmpeg and QuickJS by
 * absolute path, and passes links after "--", so a link that begins with "-" is never read as an option.
 * The lists start after the program: the runner starts Python with yt-dlp (see engine/YtDlp.kt).
 */

/** The start of the lines the app asks yt-dlp to print; each run uses its own (see [runMarker]). */
const val MARKER = "@@gfgr:"
/** The folder --split-chapters writes a video's chapters to, followed by its ID. */
const val CHAPTERS_FOLDER = ".chapters-"
const val SESSION_ARCHIVE = "session-archive.txt"
/** More links than this go through a batch file, which keeps the command line short. */
const val MAX_INLINE_URLS = 50
/** --match-filters entries beyond this are dropped; the skipped items then fail fast and are skipped again. */
const val MAX_SKIP_FILTERS = 200
/**
 * The app's own step before each download (assets/ytdlp-plugin/gfgmd_streams.py): YouTube's plain files
 * come from the server that answers first, in pieces, several at once.
 */
const val STREAMS_STEP = "GfgmdStreams:when=before_dl"
/** yt-dlp's exit status when --break-on-existing stopped at an archived item. */
const val EXIT_BREAK_ON_EXISTING = 101

// The sizes are those of a stream with picture and sound in one, which yt-dlp doesn't list among the "parts".
private const val ITEM_FIELDS = "id,extractor_key,title,uploader,channel,duration,live_status,playlist_title," +
    "playlist_index,n_entries,format_id,webpage_url,filename,thumbnail,release_timestamp," +
    "filesize,filesize_approx,tbr,section_start,section_end"
private const val FILE_FIELDS = "id,extractor_key,title,filepath,height,width,vcodec,acodec,webpage_url,duration,uploader," +
    "channel,playlist_title,playlist_index,thumbnail,artist,creator,track,album,chapters,requested_subtitles"
private const val ENTRY_FIELDS = "id,url,title,duration,live_status,availability,release_timestamp,timestamp," +
    "playlist_index,ie_key,channel,uploader"
private const val DOWNLOAD_PROGRESS = "dl {\"p\":%(progress.{status,downloaded_bytes,total_bytes,total_bytes_estimate," +
    "speed,eta,fragment_index,fragment_count,tmpfilename,filename,elapsed})j," +
    "\"i\":%(info.{id,format_id,vcodec,acodec,playlist_index,is_live})j}"
private const val POSTPROCESS_PROGRESS = "pp {\"p\":%(progress.{status,postprocessor})j,\"i\":%(info.{id,filepath})j}"
private val UNSAFE_NAME = Regex("[<>:\"/\\\\|?*\\x00-\\x1f]")
private val STAGES = setOf("video", "after_move", "playlist", "before_dl", "pre_process", "after_filter", "post_process")

/** "balanced" takes a video's plain files first: they start at once and their size is known. */
val SORT_PROFILES = mapOf(
    "balanced" to "res,+hasaud,lang,proto:https,vcodec:h264,acodec:aac",
    "compatible" to "vcodec:h264,lang,quality,res,+hasaud,fps,hdr:12,acodec:aac",
    "best" to "res,+hasaud,lang,fps,hdr:12",
)
/** "balanced" after plain files failed: the streams that come in pieces, from other servers. */
private const val PIECES_SORT = "res,+hasaud,lang,proto:m3u8,vcodec:h264,acodec:aac"
const val AUDIO_SORT = "lang,abr,asr"
/** The best audio that isn't YouTube's "stable volume" copy (format IDs ending "-drc"). */
const val FULL_AUDIO = "ba[format_id!*=drc]"
private val AUDIO_SELECTORS = mapOf(
    "mp3" to "ba[acodec^=mp3]/$FULL_AUDIO/ba/b",
    "m4a" to "ba[ext=m4a][format_id!*=drc]/ba[ext=m4a]/ba[acodec^=mp4a]/$FULL_AUDIO/ba/b",
    "opus" to "ba[acodec^=opus][format_id!*=drc]/ba[acodec^=opus]/$FULL_AUDIO/ba/b",
    "vorbis" to "ba[acodec^=vorbis]/$FULL_AUDIO/ba/b",
    "flac" to "$FULL_AUDIO/ba/b",
    "wav" to "$FULL_AUDIO/ba/b",
    "best" to "$FULL_AUDIO/ba/b",
)
/** A centre crop to a square, for covers; the quotes keep ffmpeg from splitting the expressions. */
const val SQUARE_CROP = "crop='if(gt(ih,iw),iw,ih)':'if(gt(iw,ih),ih,iw)'"
const val SQUARE_COVER = "ThumbnailsConvertor+ffmpeg_o:-c:v mjpeg -qmin 1 -qscale:v 1 -vf \"$SQUARE_CROP\""
/** What a music video's title says about the video, not the song ("(Official Video)", "[Lyrics]", "(HD)"). */
const val MUSIC_TITLE_NOISE = "(?i)\\s*[(\\[](?:official\\s+(?:music\\s+|lyrics?\\s+)?(?:video|audio|visuali[sz]er|m/?v)(?:\\s+hd)?|(?:lyrics?|music)\\s+video|with\\s+lyrics|lyrics|audio|visuali[sz]er|m/?v|hd|hq|[48]k|(?:[48]k\\s+|hd\\s+)?remaster(?:ed)?(?:\\s+\\d{4})?)[)\\]]"
/** Channel names that aren't the artist: YouTube Music's "<Artist> - Topic" and "<Artist>VEVO". */
const val ARTIST_SUFFIX = "( - Topic|VEVO)$"
private const val FACEBOOK_COUNTS = "^[\\d.,]+[KMB]? (?:views|plays)(?: · [\\d.,]+[KMB]? reactions)? \\| "
/**
 * On a page without its own support, yt-dlp numbers the videos' titles and IDs, even a page's only one:
 * "Harbour walk (1)", "page-1". Alone, it keeps the page's name.
 */
private const val ONLY_VIDEO = "%(playlist_index|)s%(extractor|)s@@%(id)s@@%(title)s:^html5@@.+-1@@(?P<title>.+) \\(1\\)$"
const val ARTIST_TITLE = "(?P<meta_artist>[^|]+?) - (?P<meta_title>[^|]+?)(?:\\s+\\|.*)?$"
private const val TITLE_TAGS = "%(artist|)s@@%(title)s:^@@$ARTIST_TITLE"
private val FILENAME_PREFIX = mapOf(
    "title-quality" to "",
    "title" to "",
    "date-title" to "%(upload_date>%Y-%m-%d&{} - |)s",
    "index-title" to "%(playlist_index&{:03d} - |)s",
)

/**
 * The programs yt-dlp hands work to, by absolute path: FFmpeg and the QuickJS JavaScript runtime; and
 * [pluginDir], the app's own yt-dlp plugin folder (its V8 challenge solver and [STREAMS_STEP]), "" for none.
 */
data class ToolSet(val ffmpeg: String, val quickjs: String, val pluginDir: String = "")

/** Where one download writes: its root folder, archive, scratch folder, and yt-dlp cache ("/" paths). */
data class RunPaths(val root: String, val archive: String, val jobDir: String, val cacheDir: String) {
    /** yt-dlp's own record of each finished file, written as it moves the file into place. */
    val journal: String get() = "$jobDir/files.jsonl"
    /** Where partial files live until yt-dlp moves them into the download folder. */
    val incomplete: String get() = "$root/.incomplete"
    /**
     * Where an attempt writes its partial files. Streams in [pieces] have a folder of their own: yt-dlp would
     * go on with a plain file's partial from another stream of the same name, and spoil it.
     */
    fun staging(pieces: Boolean): String = if (pieces) "$incomplete/pieces" else incomplete
    /** Where ffmpeg writes how far an audio conversion has got. */
    val convertProgress: String get() = "$jobDir/convert.progress"
    /** The videos a Download again saved so far, so a pause or retry doesn't fetch them again. */
    val sessionArchive: String get() = "$jobDir/$SESSION_ARCHIVE"
    /** Where yt-dlp writes each playlist's details, with its videos, before downloading them. */
    val lists: String get() = "$jobDir/lists"
}

/** How a run signs in. On Android only a cookies file (from the sign-in page) exists. */
data class Auth(val cookiesFile: String = "")

/** A literal for a yt-dlp output template ("%" is its field marker). */
fun escapeTemplate(text: String): String = text.replace("%", "%%")

/** A name every file system accepts for one folder: no separators or reserved characters, at most 100 long. */
fun folderName(text: String): String {
    val cleaned = UNSAFE_NAME.replace(text, "_").trim().trimEnd('.', ' ')
    return cleaned.take(100).trimEnd('.', ' ').ifEmpty { "Downloads" }
}

/** A --print argument for an allowed stage (yt-dlp silently prints a mistyped stage as text). */
fun printArg(stage: String, template: String): List<String> {
    require(stage in STAGES) { "Unknown --print stage: $stage" }
    return listOf("--print", "$stage:$template")
}

/**
 * The options every yt-dlp run starts with. The desktop names Deno; the phone names the QuickJS that
 * youtubedl-android ships, after --no-js-runtimes clears any other. Plugins load only from the app's
 * own folder, which holds its V8 challenge solver and the step that picks YouTube's video server.
 */
fun baseArgs(tools: ToolSet, cacheDir: String): List<String> = listOf(
    "--ignore-config",
    "--no-plugin-dirs",
) + (if (tools.pluginDir.isNotEmpty()) listOf("--plugin-dirs", tools.pluginDir) else emptyList()) + listOf(
    "--no-remote-components",
    "--no-js-runtimes",
    "--js-runtimes", "quickjs:${tools.quickjs}",
    "--ffmpeg-location", tools.ffmpeg,
    "--cache-dir", cacheDir,
    "--color", "never",
    "--encoding", "utf-8",
    "--windows-filenames",
    "--socket-timeout", "30",
    "--no-quiet",
    "--newline",
)

/** yt-dlp's own retries inside one attempt. */
fun retryArgs(): List<String> = listOf(
    "--retries", "10",
    "--fragment-retries", "10",
    "--extractor-retries", "5",
    "--file-access-retries", "5",
    "--retry-sleep", "http:exp=1:30",
    "--retry-sleep", "fragment:exp=1:30",
    "--retry-sleep", "extractor:exp=1:30",
    "--retry-sleep", "file_access:exp=1:30",
)

/** --cookies when the run signs in. */
fun authArgs(auth: Auth?): List<String> =
    if (auth != null && auth.cookiesFile.isNotEmpty()) listOf("--cookies", auth.cookiesFile) else emptyList()

/** Proxy, IPv4, and speed limit options. */
fun networkArgs(options: DownloadOptions): List<String> = buildList {
    if (options.proxy.isNotEmpty()) addAll(listOf("--proxy", options.proxy))
    if (options.forceIpv4) add("--force-ipv4")
    if (options.limitRate > 0) addAll(listOf("--limit-rate", options.limitRate.toString()))
}

/** The links after "--", or a batch file for many links; returns (args, batch file text or ""). */
fun urlArgs(urls: List<String>, jobDir: String): Pair<List<String>, String> =
    if (urls.size > MAX_INLINE_URLS) listOf("--batch-file", "$jobDir/urls.txt") to urls.joinToString("") { "$it\n" }
    else listOf("--") + urls to ""

/**
 * The -f selector: the best format whose shorter side fits the limit. Portrait formats are capped by
 * width and landscape ones by height; the last group accepts formats a site reports without a height.
 * Each group ranks combined and video-only streams together before adding audio.
 */
fun formatSelector(options: DownloadOptions): String {
    if (options.kind == "audio") return AUDIO_SELECTORS.getValue(options.audioFormat)
    val height = options.maxHeight
    if (height == 0) return withAudio("bv*", "b", options)
    val portrait = withAudio("bv*[width<=$height][aspect_ratio<1]", "b[width<=$height][aspect_ratio<1]", options)
    val landscape = withAudio("bv*[height<=$height]", "b[height<=$height]", options)
    val unknown = withAudio("bv*[height<=?$height]", "b[height<=?$height]", options)
    return "$portrait/$landscape/$unknown"
}

private fun withAudio(video: String, combined: String, options: DownloadOptions): String {
    val plain = "$video+$FULL_AUDIO/$video+ba/$combined"
    if (!options.multiAudio) return plain
    val extra = options.audioLangs.joinToString("") { "+ba[language^=$it][format_id!*=drc]" }
    return "$video+$FULL_AUDIO$extra/$plain"
}

/**
 * The -S order that breaks ties between formats the selector allows. [pieces] puts streams that come in
 * pieces ahead of plain files in the balanced order (for a try after those failed).
 */
fun formatSort(options: DownloadOptions, pieces: Boolean = false): String = when {
    options.kind == "audio" -> AUDIO_SORT
    options.container == "webm" -> "res,+hasaud,lang,vcodec:vp9,acodec:opus"
    pieces && options.codecProfile == "balanced" -> PIECES_SORT
    else -> SORT_PROFILES.getValue(options.codecProfile)
}

/** The folder under the download root: the root itself for one video, a folder of its own for several. */
fun folderTemplate(source: Source): String = when {
    source.kind == "video" || source.kind == "short" -> "."
    source.kind == "channel" -> {
        val tab = CHANNEL_TABS[source.tab].orEmpty()
        val sub = if (tab.isNotEmpty()) escapeTemplate(tab) else "%(playlist_title|Videos).100B"
        "%(channel,uploader,playlist_uploader|Channel).100B/$sub"
    }
    source.kind == "playlist" && source.site == "youtube" -> "%(playlist|.).100B"
    source.kind == "profile" -> "%(uploader,channel,playlist_uploader,playlist_title|Profile).100B"
    else -> "%(playlist_title,playlist|.).100B"
}

/** The staged file name: title, ID, and requested profile, renamed to a clean name when it is saved. */
fun outputTemplate(source: Source, options: DownloadOptions, folder: String = ""): String {
    val prefix = FILENAME_PREFIX.getValue(options.filenameStyle)
    val part = if (options.hasSection) " (${options.sectionLabel})" else ""
    return "${outputFolder(source, folder)}/$prefix%(title).100B$part [%(id).64B] (requested-${options.profile}).%(ext)s"
}

/** Where --split-chapters writes each chapter: a folder named by the video's ID beside the whole file. */
fun chapterTemplate(source: Source, options: DownloadOptions, folder: String = ""): String =
    "${outputFolder(source, folder)}/$CHAPTERS_FOLDER%(id).64B/%(section_number)03d " +
        "%(section_title).100B [%(id).64B] (requested-${options.profile}).%(ext)s"

private fun outputFolder(source: Source, folder: String): String =
    if (folder.isNotEmpty()) folder.split("/").joinToString("/") { escapeTemplate(folderName(it)) } else folderTemplate(source)

/** Format, container, subtitle, lyrics, and embedding options. */
fun mediaArgs(source: Source, options: DownloadOptions, pieces: Boolean = false): List<String> = buildList {
    addAll(listOf("--format", formatSelector(options), "--format-sort", formatSort(options, pieces)))
    if (options.kind == "audio") {
        addAll(audioArgs(source, options))
    } else {
        if (options.container == "webm") addAll(listOf("--merge-output-format", "webm/mkv"))
        else addAll(listOf("--merge-output-format", options.container, "--remux-video", options.container))
        if (options.multiAudio) add("--audio-multistreams")
        addAll(subtitleArgs(options))
        if (options.embedThumbnail && options.container in setOf("mp4", "mkv")) {
            addAll(listOf("--embed-thumbnail", "--convert-thumbnails", "jpg"))
        }
    }
    // Embedding details also writes each audio track's language, which players show to pick a dub.
    if (options.embedMetadata || options.multiAudio) add("--embed-metadata")
    // A part or a chapter's file would carry the whole video's chapter marks, at the wrong times.
    if (options.embedChapters && !options.hasSection && !options.splitChapters) add("--embed-chapters")
    if (siteByKey(source.site) == null) addAll(listOf("--parse-metadata", ONLY_VIDEO))
    if (source.site == "facebook") addAll(listOf("--replace-in-metadata", "title", FACEBOOK_COUNTS, ""))
    if (options.sponsorblock != "off" && source.site == "youtube") {
        val cut = options.sponsorblock == "remove" && !options.hasSection
        addAll(listOf(if (cut) "--sponsorblock-remove" else "--sponsorblock-mark", options.sponsorblockCategories.joinToString(",")))
    }
}

/** True when SponsorBlock cuts parts out, which shifts every caption and lyric timing after them. */
fun cutsSegments(source: Source, options: DownloadOptions): Boolean =
    options.sponsorblock == "remove" && source.site == "youtube" && !options.hasSection

/** True when the saved file starts where the video does and keeps its length, so captions line up. */
fun keepsCaptionTimings(source: Source, options: DownloadOptions): Boolean =
    !(cutsSegments(source, options) || options.hasSection || options.splitChapters)

private fun audioArgs(source: Source, options: DownloadOptions): List<String> = buildList {
    // Before anything reads the title: the file name and the tags both take the song's own.
    addAll(listOf("--extract-audio", "--audio-format", options.audioFormat, "--replace-in-metadata", "title", MUSIC_TITLE_NOISE, ""))
    // yt-dlp counts Vorbis' levels from the best, 0, to 10.
    if (!options.losslessAudio) addAll(listOf("--audio-quality",
        if (options.audioFormat == "vorbis") "${10 - FormatDefaults.VORBIS_LEVELS.getValue(options.audioQuality)}" else "${options.audioBitrate}K"))
    if (options.embedThumbnail) {
        // WAV can't hold a cover, so it is saved beside it; the empty template leaves out the list's own cover.
        if (options.audioFormat == "wav") addAll(listOf("--write-thumbnail", "--output", "pl_thumbnail:"))
        else add("--embed-thumbnail")
        addAll(listOf("--convert-thumbnails", "jpg"))
        if (options.cover == "square") addAll(listOf("--postprocessor-args", SQUARE_COVER))
    }
    if (options.embedMetadata) addAll(listOf("--replace-in-metadata", "uploader", ARTIST_SUFFIX, "", "--parse-metadata", TITLE_TAGS))
    if (options.lyrics && keepsCaptionTimings(source, options)) {
        // Captions become timed lyrics (.lrc) beside the audio; the lyrics step names and checks them.
        add("--write-subs")
        if (options.autoSubtitles) add("--write-auto-subs")
        addAll(listOf("--sub-langs", options.subtitleLangs, "--convert-subs", "lrc"))
    }
}

private fun subtitleArgs(options: DownloadOptions): List<String> {
    if (options.subtitles == "none") return emptyList()
    return buildList {
        add("--write-subs")
        if (options.autoSubtitles) add("--write-auto-subs")
        addAll(listOf("--sub-langs", options.subtitleLangs))
        if (options.subtitles in setOf("sidecar", "both")) addAll(listOf("--convert-subs", options.subtitleFormat))
        if (options.subtitles in setOf("embed", "both")) add("--embed-subs")
        if (options.subtitles == "embed") addAll(listOf("--compat-options", "no-keep-subs"))
    }
}

/** Have yt-dlp write each playlist's details, with every video in it, before the first download. */
fun playlistListArgs(lists: String): List<String> {
    val template = escapeTemplate(lists) + "/%(id).40B %(title).60B.%(ext)s"
    return listOf("--write-info-json", "--no-clean-info-json", "--no-embed-info-json",
        "--output", "infojson:", "--output", "pl_infojson:$template")
}

private val RANDOM = SecureRandom()

/** A marker for one run's lines, which no site can know in advance. */
fun runMarker(): String {
    val bytes = ByteArray(8).also(RANDOM::nextBytes)
    return "@@gfgr-${bytes.joinToString("") { "%02x".format(it) }}:"
}

/** Progress, item, and finished-file lines the app parses, plus yt-dlp's own file journal. */
fun structuredOutputArgs(journal: String, marker: String = MARKER): List<String> {
    val fileLine = "%(.{$FILE_FIELDS})j"
    return listOf(
        "--progress",
        "--progress-delta", "0.5",
        "--no-simulate",
        "--progress-template", "download:$marker$DOWNLOAD_PROGRESS",
        "--progress-template", "postprocess:$marker$POSTPROCESS_PROGRESS",
    ) + printArg("video", "${marker}item %(.{$ITEM_FIELDS})j") +
        printArg("video", "${marker}parts %(requested_formats.:.{format_id,vcodec,acodec,filesize,filesize_approx,tbr})j") +
        printArg("after_move", "${marker}file $fileLine") +
        listOf("--print-to-file", "after_move:$fileLine", escapeTemplate(journal))
}

/** A --match-filters that leaves out items known to fail for good (private, removed). */
fun skipFilter(skipIds: List<String>): List<String> {
    val ids = skipIds.distinct().filter { id -> id.isNotEmpty() && id.all { it.isLetterOrDigit() || it in "-_" } }
    if (ids.isEmpty()) return emptyList()
    return listOf("--match-filters", ids.take(MAX_SKIP_FILTERS).joinToString(" & ") { "id!=$it" })
}

/**
 * One download attempt: resumable, archived, and reporting progress as JSON lines. [urls], when given,
 * are downloaded in place of [url]; [folder] names the folder outright (see [outputTemplate]).
 * [quick] reads YouTube only as the client that needs no JavaScript challenge, so the download starts
 * sooner (the phone's own; the runner falls back to yt-dlp's usual clients when that fails).
 * With [details], yt-dlp downloads from the link's details as already read, which it gets through its input:
 * they can hold a sign-in's cookies, and no file or command line may. [pieces] prefers streams that come in pieces (see [formatSort]).
 * The desktop's graphics-card encoder for an Exact cut has no counterpart here: a cut encodes on the CPU.
 */
fun downloadCommand(
    url: String, source: Source, options: DownloadOptions, tools: ToolSet, paths: RunPaths,
    auth: Auth? = null, skipIds: List<String> = emptyList(), urls: List<String> = emptyList(),
    folder: String = "", marker: String = MARKER, quick: Boolean = false, details: Boolean = false,
    pieces: Boolean = false,
): List<String> = buildList {
    addAll(baseArgs(tools, paths.cacheDir))
    addAll(retryArgs())
    if (quick) addAll(listOf("--extractor-args", "youtube:player_client=$PLAYER_YTDLP_CLIENT"))
    addAll(listOf(
        if (source.isCollection) "--yes-playlist" else "--no-playlist",
        "--no-abort-on-error",
        "--abort-on-unavailable-fragments",
        "--continue",
        "--part",
        "--no-overwrites",
    ))
    addAll(archiveArgs(options, paths))
    addAll(listOf(
        "--paths", paths.root,
        "--paths", "temp:${paths.staging(pieces)}",
        "--output", outputTemplate(source, options, folder),
        "--http-chunk-size", "8M",
        "--concurrent-fragments", options.fragments.toString(),
    ))
    if (tools.pluginDir.isNotEmpty()) addAll(listOf("--use-postprocessor", STREAMS_STEP))
    if (options.splitChapters) addAll(listOf("--split-chapters", "--output", "chapter:${chapterTemplate(source, options, folder)}"))
    addAll(mediaArgs(source, options, pieces))
    if (options.kind == "audio") {
        // ffmpeg's own progress, written as it converts; quoted, since yt-dlp splits these arguments like a shell.
        addAll(listOf("--postprocessor-args", "ExtractAudio+ffmpeg_o:-progress \"${paths.convertProgress}\""))
    }
    addAll(networkArgs(options))
    addAll(authArgs(auth))
    if (options.items.isNotEmpty()) addAll(listOf("--playlist-items", options.items))
    if (options.liveFromStart) add("--live-from-start")
    if (options.waitForVideo) addAll(listOf("--wait-for-video", "15-120"))
    if (options.hasSection) {
        val (start, end) = options.section
        addAll(listOf("--download-sections", "*${pythonG(start)}-${if (end == null) "inf" else pythonG(end)}"))
        if (options.exactCut) add("--force-keyframes-at-cuts")
    }
    addAll(skipFilter(skipIds))
    addAll(structuredOutputArgs(paths.journal, marker))
    addAll(playlistListArgs(paths.lists))
    addAll(when {
        details -> listOf("--load-info-json", "-")
        urls.isNotEmpty() -> urlArgs(urls, paths.jobDir).first
        else -> listOf("--", url)
    })
}

private fun archiveArgs(options: DownloadOptions, paths: RunPaths): List<String> = when {
    // A part keeps no archive: yt-dlp would record the whole video as downloaded.
    options.hasSection -> listOf("--no-download-archive")
    else -> listOf("--download-archive", if (options.ignoreArchive) paths.sessionArchive else paths.archive)
}

/** Read a link's details without downloading: one JSON document, playlists listed flat, up to [limit] videos (0 for all). */
fun analyzeCommand(
    url: String, tools: ToolSet, cacheDir: String, auth: Auth? = null,
    options: DownloadOptions? = null, single: Boolean = false, limit: Int = 0,
): List<String> = buildList {
    addAll(baseArgs(tools, cacheDir))
    addAll(listOf("--dump-single-json", "--flat-playlist", if (single) "--no-playlist" else "--yes-playlist",
        "--extractor-retries", "3"))
    if (limit > 0) addAll(listOf("--playlist-end", limit.toString()))
    if (options != null) addAll(networkArgs(options))
    addAll(authArgs(auth))
    addAll(listOf("--", url))
}

private const val LIST_ENTRY_FIELDS = "$ENTRY_FIELDS,thumbnails,_type,view_count"
private const val LIST_FIELDS = "id,title,uploader,channel,playlist_uploader,webpage_url,extractor_key,thumbnails"

/** Read a playlist's or channel's videos flat as they arrive: an "entry" line per video, then "pl". */
fun listCommand(
    url: String, tools: ToolSet, cacheDir: String, auth: Auth? = null,
    options: DownloadOptions? = null, marker: String = MARKER,
): List<String> = buildList {
    addAll(baseArgs(tools, cacheDir))
    addAll(listOf("--flat-playlist", "--lazy-playlist", "--yes-playlist", "--extractor-retries", "3"))
    addAll(printArg("video", "${marker}entry %(.{$LIST_ENTRY_FIELDS})j"))
    addAll(printArg("playlist", "${marker}pl %(.{$LIST_FIELDS})j"))
    if (options != null) addAll(networkArgs(options))
    addAll(authArgs(auth))
    addAll(listOf("--", url))
}
