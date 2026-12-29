package com.gfgroyal.mediadownloader.core

import kotlin.math.max
import kotlin.math.min

/** What a failure means for the job (`gfgmd/core/errors.py`). */
enum class Policy {
    /** Temporary: wait and try again. */
    RETRY,
    /** This item can never download as things stand; record it and move on. */
    SKIP,
    /** The whole job needs the user (sign in, free space, repair tools). */
    STOP,
    /** Nothing else can succeed either (the storage is full). */
    PAUSE_QUEUE,
    /** yt-dlp is probably out of date: update it, then retry once. */
    UPDATE,
}

/**
 * One kind of failure and what the app does about it. [message] is what the user reads while the app
 * handles it; [finalMessage], when given, replaces it once the app has given up. [action] is the button
 * offered: signin, update_tools, choose_folder, repair_tools, or open_browser.
 */
data class Category(val key: String, val policy: Policy, val message: String, val action: String = "", val finalMessage: String = "") {
    /** What the user reads once nothing more will be tried. */
    val final: String get() = finalMessage.ifEmpty { message }

    /** What went wrong, without what the app does about it: "The connection dropped". */
    val cause: String get() = message.substringBefore(';').trimEnd('.')
}

/** One classified error line. */
data class Failure(val category: Category, val text: String, val itemId: String = "") {
    /** True when an account on the site is what this link needs, so the app offers to sign in. */
    val needsSignIn: Boolean get() = category.action == "signin"

    /** True for an answer that is often gone a moment later, so a read is worth one more try by itself. */
    val passes: Boolean get() = category.key in setOf("unknown", "reload", "refused")

    /** True for a stream's server that failed: other streams of the same video, from other servers, can get past it. */
    val otherStreamsMayWork: Boolean get() = category.key in setOf("refused", "stalled", "network")

    /**
     * True when one video that failed so with the site's sign-in may download without it (YouTube's signed-in
     * streams can break off); what often passes by itself is first tried again.
     */
    fun signInMayCause(attempt: Int): Boolean = category.key in SIGN_IN_MAY_CAUSE &&
        (attempt > 1 || category.policy != Policy.RETRY && category.key != "refused")

    /** What the user reads when a link can't be read: nothing has been downloaded yet, so nothing about a download. */
    val whileReading: String get() = when (category.key) {
        "unknown" -> "The site gave an answer the app couldn't use. Try again in a moment."
        "stalled", "network" -> "The site couldn't be reached. Check your internet connection and try again."
        "rate_limited" -> "The site is turning away requests for now. Try again later."
        else -> category.final
    }
}

/*
 * The desktop's categories, with the words for a phone: "storage" for the drive, the folder actions
 * kept for when a download folder can be chosen. gallery-dl and spotDL categories are left out: the
 * phone app ships neither. "text_only" is the phone's own, for a post it read itself.
 */
val CATEGORIES: Map<String, Category> = listOf(
    Category("auth_required", Policy.STOP, "Sign in to this site to download this.", "signin"),
    Category("cookies_stale", Policy.STOP, "Your sign-in to this site has expired. Sign in again.", "signin"),
    Category("bot_check", Policy.UPDATE, "The site wants to check that you aren't a bot. Signing in to the site " +
        "usually fixes this.", "signin"),
    Category("refused", Policy.UPDATE, "The site refused this request. Try again later."),
    Category("limited_or_private", Policy.STOP, "The site won't show this without an account right now. Try again " +
        "later, or sign in.", "signin"),
    Category("reload", Policy.RETRY, "The site didn't answer properly; trying again.",
        finalMessage = "The site didn't answer properly. Try again in a moment."),
    Category("text_only", Policy.SKIP, "This post has no video, picture, or sound."),
    Category("rate_limited", Policy.RETRY, "The site is getting too many downloads from you, so the app is waiting " +
        "before trying again.", finalMessage = "The site turned away too many downloads. Try again later."),
    Category("private", Policy.SKIP, "This is private."),
    Category("private_signin", Policy.STOP, "This is private. Sign in with an account that can see it.", "signin"),
    Category("no_video", Policy.SKIP, "This post has only pictures, no video."),
    Category("removed", Policy.SKIP, "This was removed or isn't available."),
    Category("geo", Policy.SKIP, "This isn't available in your country."),
    Category("drm", Policy.SKIP, "The site copy-protects this, so it can't be downloaded."),
    Category("format", Policy.SKIP, "This isn't offered in the quality or type you chose. Pick another and try again."),
    Category("no_formats", Policy.SKIP, "The site offered nothing to download here. It may be protected or blocked " +
        "in your country.", "open_browser"),
    Category("empty_tab", Policy.SKIP, "This channel has nothing in that tab."),
    Category("unsupported", Policy.STOP, "The app can't download from this link. Check that it opens a video, song, " +
        "or playlist.", "open_browser"),
    Category("extractor_broken", Policy.UPDATE, "The site changed and the app couldn't read it. Update the download " +
        "tools, then try again.", "update_tools"),
    Category("disk_full", Policy.PAUSE_QUEUE, "The phone's storage is full. Free up some space, then resume.", "choose_folder"),
    Category("access_denied", Policy.STOP, "The app isn't allowed to save there. Check the app's storage permission.",
        "choose_folder"),
    Category("folder_missing", Policy.STOP, "The download folder can't be reached. Check the storage and try again.",
        "choose_folder"),
    Category("file_locked", Policy.RETRY, "Another app is using the file; trying again.",
        finalMessage = "Another app kept the file open. Close it and try again."),
    Category("tools", Policy.STOP, "The download tools are missing or damaged. Update them, then try again.", "repair_tools"),
    Category("upcoming", Policy.STOP, "This stream hasn't started yet. Try again once it starts, or choose to wait " +
        "for it."),
    Category("postprocess", Policy.RETRY, "The file couldn't be finished after downloading; trying again.",
        finalMessage = "The file couldn't be finished after downloading. Try again."),
    Category("no_audio", Policy.STOP, "The video has no audio to extract."),
    Category("source_missing", Policy.STOP, "The video file is no longer there."),
    Category("bad_video", Policy.STOP, "The video file couldn't be read. It may be damaged or open in another app."),
    Category("extract_failed", Policy.STOP, "The audio couldn't be extracted. Try again; if it fails again, the video " +
        "file may be damaged."),
    // A video found in the Browser: its addresses work for a while, and only for that visit.
    Category("page_expired", Policy.STOP, "The video's link has expired. Open its page again to continue.", "open_browser"),
    Category("stalled", Policy.RETRY, "The download server didn't answer; trying again soon.",
        finalMessage = "The download server didn't answer. Try again later."),
    Category("dns", Policy.RETRY, "The DNS server didn't answer; trying again.",
        finalMessage = "The DNS server chosen in Settings > Browser didn't answer. Test it, or choose another."),
    Category("network", Policy.RETRY, "The connection dropped; trying again.",
        finalMessage = "The connection kept dropping. Check your internet connection and try again."),
    Category("unknown", Policy.RETRY, "Something went wrong; trying again.", "update_tools",
        finalMessage = "Something went wrong with this download. Try again; if it keeps happening, update the " +
            "download tools."),
).associateBy { it.key }

private val SIGN_IN_MAY_CAUSE = setOf("network", "unknown", "bot_check", "refused", "reload", "extractor_broken", "format", "no_formats",
    "cookies_stale")

/** What a server says to addresses from the Browser once they have run out. */
private val PAGE_EXPIRED = setOf("refused", "removed", "auth_required", "cookies_stale", "bot_check", "limited_or_private",
    "private", "private_signin")

/** The same failure for a video found in the Browser: a refusal means that its addresses have run out. */
fun forPageVideo(failure: Failure): Failure =
    if (failure.category.key in PAGE_EXPIRED) failure.copy(category = CATEGORIES.getValue("page_expired")) else failure

// Ordered: the first matching rule wins, so specific messages come before general ones.
private val RULES: List<Pair<String, Regex>> = listOf(
    "dns" to "tunnel connection failed: 597|connect tunnel failed, response 597|code for connect: 597|HTTP Error 597|DNS server failed",
    "rate_limited" to "session has been rate-limited|content isn.?t available, try again later",
    "limited_or_private" to "rate-limit reached or login required",
    "reload" to "page needs to be reloaded|failed to extract any player response|attempting impersonation",
    "cookies_stale" to "cookies are no longer valid|cookies? (?:have|has) (?:been )?rotated",
    "bot_check" to "not a bot|captcha",
    "auth_required" to "sign in to confirm your age|age.restricted|members.only|join this channel|" +
        "available to this channel.s members|" +
        "login required|log in to|requires? (?:a )?(?:login|authentication|subscription)|" +
        "use --cookies|--cookies-from-browser|private account|nsfw tweet|" +
        "this video is only available for registered users|logged.in",
    "private" to "private video|video is private|this playlist is private",
    "no_video" to "there(?:.?s| is) no video in this|no video could be found|(?:post|tweet|pin) (?:has|contains) no video|" +
        "(?:photo|image|slideshow) posts? (?:are|is) not supported",
    "empty_tab" to "this channel does not have an? \\w+ tab",
    "removed" to "has been removed|video unavailable|this video is unavailable|account .* terminated|" +
        "live stream recording is not available|this live event has ended|" +
        "does not exist|no longer available|has been deleted|copyright claim|" +
        "this channel does not have|HTTP Error 404",
    "geo" to "not available in your country|geo.?restrict|blocked it in your country|" +
        "not made this video available in your country",
    "drm" to "\\bDRM\\b",
    "upcoming" to "will begin in|premieres? in|this live event will begin|scheduled to start|" +
        "live stream (?:has )?not (?:yet )?started",
    "format" to "requested format is not available",
    "no_formats" to "no video formats found|no formats? (?:found|available)",
    "unsupported" to "unsupported url|is not a valid url|no suitable (?:extractor|infoextractor)",
    "rate_limited" to "HTTP Error 429|too many requests|rate.?limit",
    "disk_full" to "no space left|not enough space|disk full|WinError 112|errno 28",
    "access_denied" to "WinError 5\\b|errno 13|permission denied|access is denied",
    "file_locked" to "WinError 32|being used by another process",
    "tools" to "ffmpeg (?:is )?not (?:found|installed)|ffprobe (?:is )?not found|" +
        "no supported javascript runtime|js runtime|challenge solver|n challenge solving failed",
    "network" to "curl: \\(\\d+\\)|ssl_connect|connection closed abruptly|read timed out|bytes read, \\d+ more expected",
    // Without the site's own words for a bot check, a refusal is only that: no sign-in is known to fix it.
    "refused" to "HTTP Error 403",
    "extractor_broken" to "unable to extract|please report this issue|unable to download (?:api )?json|" +
        "failed to parse json|signature extraction failed|nsig extraction failed",
    "postprocess" to "conversion failed|postprocessing:|error merging|ffmpeg exited with code",
    "network" to "getaddrinfo|timed out|timeout|connection (?:reset|refused|aborted)|10054|10060|10061|" +
        "temporary failure in name resolution|network is unreachable|ssl|" +
        "remote end closed|incomplete read|HTTP Error 5\\d\\d|unable to connect|" +
        "did not get any data blocks|giving up after \\d+ retries",
).map { (key, pattern) -> key to Regex(pattern, RegexOption.IGNORE_CASE) }

// What YouTube says about a private playlist, or Watch later and Liked videos, to someone signed out.
private val ACCOUNT_LIST = Regex("this playlist is private|the playlist does not exist|playlist.{0,40}private", RegexOption.IGNORE_CASE)

/**
 * The category of one error message. Signed out, a private playlist (or a private single video) may
 * well be the user's own, so it asks for a sign-in instead of being skipped.
 */
fun classify(text: String, itemId: String = "", signedIn: Boolean = true, single: Boolean = false): Failure {
    for ((key, pattern) in RULES) {
        if (pattern.containsMatchIn(text)) {
            if (!signedIn && (ACCOUNT_LIST.containsMatchIn(text) || (key == "private" && single))) {
                return Failure(CATEGORIES.getValue("private_signin"), text, itemId)
            }
            return Failure(CATEGORIES.getValue(key), text, itemId)
        }
    }
    return Failure(CATEGORIES.getValue("unknown"), text, itemId)
}

/** What one attempt's failures mean for the job as a whole. */
data class Verdict(val policy: Policy, val failures: List<Failure>, val skippedIds: List<String>) {
    /** The failure that decided the verdict. */
    val headline: Failure? get() = failures.firstOrNull { it.category.policy == policy } ?: failures.firstOrNull()
}

private val SEVERITY = listOf(Policy.PAUSE_QUEUE, Policy.STOP, Policy.UPDATE, Policy.RETRY, Policy.SKIP)

/** The same failure, now skipped: a playlist's video that failed this way attempt after attempt. */
fun givenUp(failure: Failure): Failure = failure.copy(category = failure.category.copy(policy = Policy.SKIP))

/** Combine an attempt's failures: the most severe policy wins; SKIP only when nothing else failed. */
fun judge(failures: List<Failure>): Verdict {
    val skipped = failures.filter { it.category.policy == Policy.SKIP && it.itemId.isNotEmpty() }.map { it.itemId }.distinct()
    val policies = failures.map { it.category.policy }.toSet()
    return Verdict(SEVERITY.firstOrNull { it in policies } ?: Policy.RETRY, failures, skipped)
}

/** A site that answered "too many requests" gets at least this long (seconds) to cool down. */
const val RATE_LIMIT_DELAY = 120

/** Seconds before attempt `attempt + 1`: doubling from [initial], capped at five minutes (`core/retry.py`). */
fun retryDelay(attempt: Int, initial: Int, category: String = ""): Int {
    val exponent = min(max(attempt, 1) - 1, 30)
    val delay = min(initial.toLong() shl exponent, DownloadDefaults.MAX_RETRY_DELAY.toLong()).toInt()
    return if (category == "rate_limited") max(delay, RATE_LIMIT_DELAY) else delay
}

/** True for yt-dlp's note that it couldn't rewrite a playlist file at the end; the videos are fine. */
fun harmlessError(text: String): Boolean = text.startsWith("Cannot write") && "playlist metadata" in text
