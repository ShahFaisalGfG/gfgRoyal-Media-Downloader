package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The yt-dlp command lines, checked against the desktop engine's own commands (commands.json). */
class CommandTest {
    private val vectors = Vectors.load("commands.json")
    private val paths = vectors.field("paths").let {
        RunPaths(it.field("root").string, it.field("archive").string, it.field("job_dir").string, it.field("cache_dir").string)
    }
    private val marker = vectors.field("marker").string
    private val tools = ToolSet("/app/lib/libffmpeg.so", "/app/lib/libqjs.so")

    private fun List<String>.value(flag: String) = this[indexOf(flag) + 1]

    @Test
    fun everyDownloadMatchesTheDesktopAfterTheBaseOptions() {
        val cases = vectors.field("downloads").jsonArrayList()
        assertTrue(cases.size >= 25)
        for (case in cases) {
            val url = case.field("url").string
            val options = DownloadOptions.fromJson(case.field("options").toString())
            val cookies = case.field("cookies").string
            val built = downloadCommand(
                url, sourceFromUrl(url), options, tools, paths,
                auth = if (cookies.isNotEmpty()) Auth(cookies) else null,
                skipIds = case.field("skip").strings, urls = case.field("urls").strings,
                folder = case.field("folder").string, marker = marker, pieces = case.field("pieces").jsonPrimitive.boolean,
            )
            val base = baseArgs(tools, paths.cacheDir)
            assertEquals(case.field("name").string, base, built.take(base.size))
            assertEquals(case.field("name").string, case.field("command").strings, built.drop(base.size))
        }
    }

    @Test
    fun readsMatchTheDesktop() {
        val reads = vectors.field("reads")
        val url = reads.field("url").string
        val base = baseArgs(tools, paths.cacheDir).size
        val analyze = analyzeCommand(url, tools, paths.cacheDir, Auth("/data/cookies.txt"), DownloadOptions(proxy = "http://p:8080"), single = true)
        assertEquals(reads.field("analyze").strings, analyze.drop(base))
        val list = listCommand(url, tools, paths.cacheDir, null, DownloadOptions(forceIpv4 = true), marker)
        assertEquals(reads.field("list").strings, list.drop(base))
    }

    @Test
    fun everyCommandIsHardenedAndNamesThePhonesTools() {
        val url = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
        val commands = listOf(
            downloadCommand(url, sourceFromUrl(url), DownloadOptions(), tools, paths),
            analyzeCommand(url, tools, paths.cacheDir),
            listCommand(url, tools, paths.cacheDir),
        )
        for (command in commands) {
            for (flag in listOf("--ignore-config", "--no-plugin-dirs", "--no-remote-components", "--windows-filenames")) {
                assertTrue(flag, flag in command)
            }
            // QuickJS only, after any runtime added before these options is cleared.
            assertTrue(command.indexOf("--no-js-runtimes") < command.indexOf("--js-runtimes"))
            assertEquals("quickjs:/app/lib/libqjs.so", command.value("--js-runtimes"))
            assertEquals("/app/lib/libffmpeg.so", command.value("--ffmpeg-location"))
            assertFalse("-U" in command || "--update" in command || "--exec" in command)
            assertEquals(url, command[command.indexOf("--") + 1])
        }
    }

    @Test
    fun pluginsLoadOnlyFromTheAppsOwnFolder() {
        val withSolver = baseArgs(tools.copy(pluginDir = "/app/no_backup/yt-dlp-plugins"), "/cache")
        assertEquals(listOf("--no-plugin-dirs", "--plugin-dirs", "/app/no_backup/yt-dlp-plugins"),
            withSolver.subList(withSolver.indexOf("--no-plugin-dirs"), withSolver.indexOf("--no-plugin-dirs") + 3))
        assertFalse("--plugin-dirs" in baseArgs(tools, "/cache"))
    }

    @Test
    fun theVideoServerIsPickedOnlyWhereThePluginIsInstalled() {
        val url = "https://youtu.be/dQw4w9WgXcQ"
        val withPlugins = tools.copy(pluginDir = "/app/no_backup/yt-dlp-plugins")
        for (command in listOf(
            downloadCommand(url, sourceFromUrl(url), DownloadOptions(), withPlugins, paths),
            downloadCommand(url, sourceFromUrl(url), DownloadOptions(), withPlugins, paths, details = true),
        )) {
            assertEquals("GfgmdStreams:when=before_dl", command.value("--use-postprocessor"))
            assertEquals("8", command.value("--concurrent-fragments"))
            assertEquals("the step works on plain files", "res,+hasaud,lang,proto:https,vcodec:h264,acodec:aac", command.value("--format-sort"))
        }
        // yt-dlp refuses to start with a step it can't find.
        assertFalse("--use-postprocessor" in downloadCommand(url, sourceFromUrl(url), DownloadOptions(), tools, paths))
        assertEquals("Connecting", stageOf("GfgmdStreams"))
    }

    @Test
    fun aQuickDownloadOnlyNamesTheClientThatNeedsNoChallenge() {
        val url = "https://youtu.be/dQw4w9WgXcQ"
        val usual = downloadCommand(url, sourceFromUrl(url), DownloadOptions(), tools, paths)
        val quick = downloadCommand(url, sourceFromUrl(url), DownloadOptions(), tools, paths, quick = true)
        assertEquals("youtube:player_client=visionos", quick.value("--extractor-args"))
        assertEquals(usual, quick - setOf("--extractor-args", "youtube:player_client=visionos"))
    }

    @Test
    fun aDownloadFromReadDetailsDoesNotReadTheLinkAgain() {
        val url = "https://www.reddit.com/r/videos/comments/6rrwyj/x/"
        val usual = downloadCommand(url, sourceFromUrl(url), DownloadOptions(), tools, paths)
        val ready = downloadCommand(url, sourceFromUrl(url), DownloadOptions(), tools, paths, details = true)
        assertEquals("-", ready.value("--load-info-json"))
        assertFalse(url in ready)
        assertEquals(usual.dropLast(2), ready.dropLast(2))
    }

    @Test
    fun aPrintStageMustBeKnown() {
        val error = runCatching { printArg("aftre_move", "%(id)s") }.exceptionOrNull()
        assertTrue(error is IllegalArgumentException)
    }

    @Test
    fun songTitlesLoseWhatTheTitleSaysAboutTheVideo() {
        // MUSIC_TITLE_NOISE is a Python pattern yt-dlp runs; its syntax is also Java's.
        val noise = Regex(MUSIC_TITLE_NOISE.removePrefix("(?i)"), RegexOption.IGNORE_CASE)
        val cases = mapOf(
            "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)" to "Rick Astley - Never Gonna Give You Up",
            "Song [Official Music Video] [HD]" to "Song", "Song (Remastered 2011)" to "Song",
            "Song (Live)" to "Song (Live)", "Audio Engineering 101" to "Audio Engineering 101",
        )
        for ((title, song) in cases) assertEquals(song, noise.replace(title, ""))
    }

    @Test
    fun folderNamesAreSafeAndPythonNumbersReadAlike() {
        assertEquals("Mix_ a_b", folderName("Mix: a/b"))
        assertEquals("Downloads", folderName(" .. "))
        assertEquals("50%% off", escapeTemplate("50% off"))
        assertEquals(listOf("90", "1.5", "245.5", "0", "3.6e+06"), listOf(90.0, 1.5, 245.5, 0.0, 3_599_999.0).map(::pythonG))
        assertTrue(runMarker().matches(Regex("@@gfgr-[0-9a-f]{16}:")))
    }

    private fun kotlinx.serialization.json.JsonElement.jsonArrayList() = (this as kotlinx.serialization.json.JsonArray).toList()
}
