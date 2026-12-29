package com.gfgroyal.mediadownloader.engine

import android.content.Context
import android.util.Log
import com.gfgroyal.mediadownloader.core.ToolSet
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.util.concurrent.Executors
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import java.util.zip.ZipInputStream

/**
 * yt-dlp on the phone. youtubedl-android ships Python, FFmpeg, and QuickJS as programs in the app's
 * native library folder and unpacks Python's library and the bundled yt-dlp on first use ([prepare]).
 * The app starts yt-dlp itself rather than through the library's execute(): that call takes options as
 * a map (which can't hold yt-dlp's three-value options in order), reads only stdout line by line, and
 * can't stop FFmpeg when a download is stopped. The folder layout below is youtubedl-android 0.18.1's.
 *
 * yt-dlp comes as a Python zip app, and Python can't keep compiled modules inside a zip, so every run
 * would compile its hundreds of modules again (seconds on a phone). The zip is unpacked once into a
 * folder of its own ([program]); Python then keeps the compiled modules there and starts much sooner.
 *
 * Starting Python and loading yt-dlp still takes seconds, so while the app is on screen ([keepWarm]) one
 * copy waits already loaded (assets/ytdlp-warm.py) and the next run is handed to it.
 */
class YtDlp(private val context: Context, private val solver: JsSolver, private val proxy: () -> String) {
    private val prepared = Mutex()
    // Python reads yt-dlp's files as it runs, so they are never swapped under a running copy: each run
    // holds one permit until it exits, and a swap ([replacing]) takes them all.
    private val inUse = Semaphore(MAX_RUNS, true)
    @Volatile private var ready = false
    /** What Python runs: the unpacked yt-dlp folder, or the zip itself when it couldn't be unpacked. */
    @Volatile private var program: File? = null

    private val warmLock = Any()
    private val warmer = Executors.newSingleThreadScheduledExecutor { Thread(it, "yt-dlp-warm").apply { isDaemon = true } }
    private var warm: Process? = null
    @Volatile private var warming = false

    private val nativeDir get() = File(context.applicationInfo.nativeLibraryDir)
    private val baseDir get() = File(context.noBackupFilesDir, YoutubeDL.baseName)
    private val packages get() = File(baseDir, "packages")
    private val unpackedRoot get() = File(context.noBackupFilesDir, "yt-dlp-unpacked")
    private val pluginRoot get() = File(context.noBackupFilesDir, "yt-dlp-plugins")
    private val warmScript get() = File(context.noBackupFilesDir, WARM_SCRIPT)

    /** The yt-dlp file Python runs (the bundled one until an update replaces it). */
    val ytdlpFile: File get() = File(File(baseDir, YoutubeDL.ytdlpDirName), YoutubeDL.ytdlpBin)

    /** FFmpeg and QuickJS by absolute path, as every command names them. */
    val tools: ToolSet get() = ToolSet(File(nativeDir, "libffmpeg.so").path, File(nativeDir, "libqjs.so").path,
        pluginRoot.takeIf { it.isDirectory }?.path.orEmpty())

    /** Where yt-dlp keeps its cache (player code, signatures) between runs. */
    val cacheDir: File get() = File(context.cacheDir, "yt-dlp").apply { mkdirs() }

    /** Unpack Python, FFmpeg's libraries, and yt-dlp once; throws ToolsMissing when the APK lacks them. */
    suspend fun prepare() {
        if (ready) return
        prepared.withLock {
            if (ready) return
            withContext(Dispatchers.IO) {
                try {
                    YoutubeDL.getInstance().init(context)
                    FFmpeg.getInstance().init(context)
                } catch (error: YoutubeDLException) {
                    throw ToolsMissing("The download tools couldn't be unpacked: ${error.message}")
                }
            }
            val missing = listOf(File(nativeDir, PYTHON), File(tools.ffmpeg), File(tools.quickjs), ytdlpFile).filterNot { it.isFile }
            if (missing.isNotEmpty()) throw ToolsMissing("Missing download tools: ${missing.joinToString { it.name }}")
            withContext(Dispatchers.IO) {
                unpack() // no run has started yet, so old copies can go
                installPlugins()
                installWarmScript()
            }
            ready = true
            warmUp()
        }
    }

    /**
     * Start yt-dlp with [command] (from core/Command.kt, without the program), and give it [input]
     * where it reads its input. It goes through the app's [proxy] when a DNS server is chosen. Each output line goes to [onLine] with its stream ("out" or "err"), from one
     * thread at a time, in arrival order.
     */
    fun start(command: List<String>, input: String = "", onLine: (stream: String, line: String) -> Unit): YtDlpProcess {
        check(ready) { "yt-dlp isn't prepared" }
        val args = proxy().let { if (it.isEmpty()) command else listOf("--proxy", it) + command }
        inUse.acquireUninterruptibly()
        handToWarm(args, input)?.let { return YtDlpProcess(it, onLine, inUse::release) }
        val process = try {
            spawn(listOf(File(nativeDir, PYTHON).path, (program ?: ytdlpFile).path) + args)
        } catch (error: ToolsMissing) {
            inUse.release()
            throw error
        }
        if (input.isNotEmpty()) feed(process, input)
        return YtDlpProcess(process, onLine, inUse::release)
    }

    /** Write [input] to [process] from a thread of its own: it can be longer than the pipe to a process that is still loading. */
    private fun feed(process: Process, input: String) {
        Thread({
            try {
                process.outputStream.use { it.write(input.toByteArray()) }
            } catch (error: IOException) {
                Log.i(TAG, "yt-dlp ended before it had read its input")
            }
        }, "yt-dlp-in").apply { isDaemon = true; start() }
    }

    /**
     * Run FFmpeg or ffprobe ([tool] "ffmpeg" or "ffprobe": youtubedl-android's builds) to the end, with the
     * same libraries yt-dlp uses; returns the exit status. Cancelling the coroutine stops it.
     */
    suspend fun runTool(tool: String, args: List<String>, onLine: (stream: String, line: String) -> Unit = { _, _ -> }): Int =
        withContext(Dispatchers.IO) {
            prepare()
            val process = launch(listOf(File(nativeDir, "lib$tool.so").path) + args, onLine, onExit = {})
            try {
                while (process.alive) {
                    if (!isActive) process.stop(graceMillis = 500)
                    Thread.sleep(50)
                }
                process.waitFor().also { ensureActive() }
            } catch (error: InterruptedException) {
                process.stop(graceMillis = 500)
                throw error
            }
        }

    /**
     * Keep one yt-dlp loaded and waiting ([on], while the app is on screen), or let it go, which frees its
     * memory. Runs work either way; a waiting copy only starts sooner.
     */
    fun keepWarm(on: Boolean) {
        warming = on
        // Never on the caller's thread (the main one), which an update being unpacked would hold up.
        if (on) warmUp() else warmer.execute { synchronized(warmLock) { if (!warming) cool() } }
    }

    /** Start the waiting copy after [delayMillis], unless there is one or the app is off screen. */
    private fun warmUp(delayMillis: Long = 0) {
        warmer.schedule({
            synchronized(warmLock) {
                if (!ready || !warming || warm?.isAlive == true || !warmScript.isFile) return@synchronized
                warm = try {
                    spawn(listOf(File(nativeDir, PYTHON).path, warmScript.path, (program ?: ytdlpFile).path))
                } catch (error: ToolsMissing) {
                    Log.w(TAG, "no yt-dlp could be kept ready: ${error.message}")
                    null
                }
            }
        }, delayMillis, TimeUnit.MILLISECONDS)
    }

    /** Stop the waiting copy; call with [warmLock] held. */
    private fun cool() {
        warm?.destroy()
        warm = null
    }

    /** Give [args] and [input] to the waiting copy, which becomes that run, and start another; null when there is none to take. */
    private fun handToWarm(args: List<String>, input: String): Process? {
        val process = synchronized(warmLock) { warm.also { warm = null } } ?: return null
        warmUp(REWARM_MILLIS) // once the run it became has had the processor to itself for a while
        return try {
            if (!process.isAlive) return null
            process.outputStream.run {
                write((JsonArray(args.map(::JsonPrimitive)).toString() + "\n").toByteArray())
                if (input.isEmpty()) close() else flush()
            }
            if (input.isNotEmpty()) feed(process, input)
            process
        } catch (error: IOException) {
            process.destroy()
            null
        }
    }

    /** Start [program] with its arguments in the tools' environment, and read what it prints. */
    private fun launch(program: List<String>, onLine: (String, String) -> Unit, onExit: () -> Unit): YtDlpProcess =
        YtDlpProcess(spawn(program), onLine, onExit)

    private fun spawn(program: List<String>): Process {
        // The shell prints its own process ID, then becomes the program: the ID lets a stop reach FFmpeg too.
        val builder = ProcessBuilder(listOf("/system/bin/sh", "-c", "echo $PID_MARKER$$; exec \"$@\"", "sh") + program)
        builder.environment().apply {
            put("LD_LIBRARY_PATH", listOf("python", "ffmpeg", "aria2c").joinToString(":") { File(packages, "$it/usr/lib").path })
            put("SSL_CERT_FILE", File(packages, "python/usr/etc/tls/cert.pem").path)
            put("PYTHONHOME", File(packages, "python/usr").path)
            put("HOME", File(packages, "python/usr").path)
            put("TMPDIR", context.cacheDir.path)
            put("PATH", "${System.getenv("PATH")}:${nativeDir.path}")
            put("PYTHONIOENCODING", "utf-8")
            putAll(solver.environment())
        }
        return try {
            builder.start()
        } catch (error: IOException) {
            throw ToolsMissing("${File(program.first()).name} couldn't start: ${error.message}")
        }
    }

    /**
     * Run yt-dlp to the end on an IO thread and return its exit status; cancelling the coroutine stops
     * yt-dlp (and FFmpeg under it) and throws CancellationException.
     */
    suspend fun run(args: List<String>, onLine: (stream: String, line: String) -> Unit): Int = withContext(Dispatchers.IO) {
        prepare()
        val process = start(args, onLine = onLine)
        try {
            while (process.alive) {
                if (!isActive) process.stop(graceMillis = 500)
                Thread.sleep(100)
            }
            process.waitFor().also { ensureActive() }
        } catch (error: InterruptedException) {
            process.stop(graceMillis = 500)
            throw error
        }
    }

    /**
     * Run [swap] (replacing the yt-dlp file) once no yt-dlp is running, then unpack the new file; new
     * runs wait until both are done.
     */
    suspend fun <T> replacing(swap: () -> T): T = withContext(Dispatchers.IO) {
        inUse.acquireUninterruptibly(MAX_RUNS)
        try {
            // The waiting copy holds the old files; none starts until the new ones are in place.
            synchronized(warmLock) {
                cool()
                swap().also { unpack() }
            }
        } finally {
            inUse.release(MAX_RUNS)
            warmUp()
        }
    }

    /**
     * Unpack the yt-dlp zip into a folder named after its size and date (kept when it is already there),
     * and remove copies of older versions. Called only while no yt-dlp runs. A zip that can't be unpacked
     * is run as it is.
     */
    private fun unpack() {
        val zip = ytdlpFile
        val target = File(unpackedRoot, "${zip.length()}-${zip.lastModified()}")
        unpackedRoot.listFiles().orEmpty().filter { it != target }.forEach { it.deleteRecursively() }
        program = try {
            if (!File(target, COMPLETE).isFile) {
                val staging = File(unpackedRoot, "${target.name}.partial").apply { deleteRecursively() }
                unzip(zip, staging)
                if (!File(staging, "__main__.py").isFile || !File(staging, "yt_dlp/__init__.py").isFile) {
                    throw IOException("the yt-dlp file holds no yt_dlp package")
                }
                File(staging, COMPLETE).writeText(zip.name)
                target.deleteRecursively()
                if (!staging.renameTo(target)) throw IOException("the unpacked yt-dlp couldn't be put in place")
            }
            target
        } catch (error: IOException) {
            Log.w(TAG, "yt-dlp runs from its zip: ${error.message}")
            null
        }
    }

    /**
     * Copy the app's yt-dlp plugins (its V8 challenge solver, and the step that picks YouTube's video
     * server) into the folder --plugin-dirs names, laid out as yt-dlp looks for plugins:
     * <folder>/<package>/yt_dlp_plugins/<kind>/<module>.py.
     */
    private fun installPlugins() {
        try {
            for ((kind, module) in PLUGINS) {
                val target = File(pluginRoot, "gfgmd/yt_dlp_plugins/$kind/$module").apply { parentFile?.mkdirs() }
                context.assets.open("ytdlp-plugin/$module").use { input -> target.outputStream().use { input.copyTo(it) } }
            }
        } catch (error: IOException) {
            Log.w(TAG, "the yt-dlp plugins couldn't be installed; downloads run without them", error)
            pluginRoot.deleteRecursively()
        }
    }

    private fun installWarmScript() {
        try {
            context.assets.open(WARM_SCRIPT).use { input -> warmScript.outputStream().use { input.copyTo(it) } }
        } catch (error: IOException) {
            Log.w(TAG, "yt-dlp can't be kept ready; each run starts it", error)
            warmScript.delete()
        }
    }

    /**
     * Unpack a Python zip app. It starts with a "#!" line before the zip data, which Android's ZipFile
     * refuses, so the entries are read in order from the first one.
     */
    private fun unzip(zip: File, folder: File) {
        val root = folder.canonicalFile
        val bytes = zip.readBytes()
        val start = firstEntry(bytes)
        if (start < 0) throw IOException("the yt-dlp file holds no zip data")
        ZipInputStream(bytes.inputStream(start, bytes.size - start)).use { archive ->
            while (true) {
                val entry = archive.nextEntry ?: break
                val out = File(root, entry.name).canonicalFile
                // Every entry stays inside the folder ("../" names are refused).
                if (!out.path.startsWith(root.path + File.separator)) throw IOException("unsafe entry ${entry.name}")
                if (entry.isDirectory) {
                    out.mkdirs()
                } else {
                    out.parentFile?.mkdirs()
                    out.outputStream().use { archive.copyTo(it) }
                }
            }
        }
    }

    /** Where the first zip entry ("PK\u0003\u0004") starts, or -1. */
    private fun firstEntry(bytes: ByteArray): Int {
        for (index in 0..bytes.size - 4) {
            if (bytes[index] == 'P'.code.toByte() && bytes[index + 1] == 'K'.code.toByte() &&
                bytes[index + 2] == 3.toByte() && bytes[index + 3] == 4.toByte()
            ) return index
        }
        return -1
    }

    /** yt-dlp's version ("2026.11.20"), or "" when it can't run. */
    suspend fun version(): String {
        val lines = mutableListOf<String>()
        val code = try {
            run(listOf("--ignore-config", "--version")) { stream, line -> if (stream == "out") lines.add(line) }
        } catch (error: ToolsMissing) {
            Log.w(TAG, "yt-dlp --version failed", error)
            return ""
        }
        return if (code == 0) lines.lastOrNull { it.isNotBlank() }?.trim().orEmpty() else ""
    }

    companion object {
        const val PYTHON = "libpython.so"
        const val PID_MARKER = "@@gfgr-pid:"
        // More yt-dlp runs than this at once (downloads, link reads, version checks) wait for one to end.
        private const val MAX_RUNS = 64
        private const val COMPLETE = ".complete"
        private val PLUGINS = mapOf("extractor" to "gfgmd_v8.py", "postprocessor" to "gfgmd_streams.py")
        private const val WARM_SCRIPT = "ytdlp-warm.py"
        private const val REWARM_MILLIS = 5_000L
        private const val TAG = "YtDlp"
    }
}

/** The download tools aren't there or won't start. */
class ToolsMissing(message: String) : Exception(message)

/**
 * One running yt-dlp. Its output is read on two threads, one per stream, and handed to the caller one
 * line at a time; a carriage return ends a line as a newline does, as on the desktop.
 */
class YtDlpProcess internal constructor(
    private val process: Process,
    private val onLine: (String, String) -> Unit,
    onExit: () -> Unit,
) {
    private val lock = Any()
    @Volatile var pid: Int = 0
        private set
    @Volatile var stopped = false
        private set
    private val readers = listOf("out" to process.inputStream, "err" to process.errorStream).map { (stream, input) ->
        Thread({ read(stream, input) }, "yt-dlp-$stream").apply { isDaemon = true; start() }
    }

    init {
        Thread({
            try {
                process.waitFor()
            } finally {
                onExit()
            }
        }, "yt-dlp-exit").apply { isDaemon = true; start() }
    }

    private fun read(stream: String, input: InputStream) {
        val reader = input.bufferedReader(Charsets.UTF_8)
        val line = StringBuilder()
        try {
            while (true) {
                val char = reader.read()
                if (char == -1 || char == '\n'.code || char == '\r'.code) {
                    if (line.isNotEmpty()) deliver(stream, line.toString())
                    line.setLength(0)
                    if (char == -1) break
                } else if (line.length < MAX_LINE_CHARS) {
                    line.append(char.toChar())
                }
            }
        } catch (error: IOException) {
            // The stream closed under a stopped process; what was read has been delivered.
        }
    }

    private fun deliver(stream: String, line: String) {
        if (pid == 0 && stream == "out" && line.startsWith(YtDlp.PID_MARKER)) {
            pid = line.removePrefix(YtDlp.PID_MARKER).trim().toIntOrNull() ?: 0
            return
        }
        // This thread is no caller's: what a line sets off there may not end the app.
        try {
            synchronized(lock) { onLine(stream, line) }
        } catch (error: RuntimeException) {
            Log.e("YtDlp", "a line of yt-dlp's couldn't be read: ${error.javaClass.name}")
        }
    }

    /** Wait for yt-dlp to end and every line to be delivered; returns its exit status. */
    fun waitFor(): Int {
        val code = process.waitFor()
        readers.forEach { it.join() }
        return code
    }

    val alive: Boolean get() = process.isAlive

    /**
     * Stop yt-dlp and the programs it started (FFmpeg): a polite SIGTERM first, so partial files stay
     * resumable, then SIGKILL for anything still running after [graceMillis].
     */
    fun stop(graceMillis: Long = 3000) {
        stopped = true
        val root = pid
        val family = if (root > 0) descendants(root) + root else emptyList()
        family.forEach { android.os.Process.sendSignal(it, SIGTERM) }
        if (root <= 0) process.destroy()
        val deadline = System.currentTimeMillis() + graceMillis
        while (process.isAlive && System.currentTimeMillis() < deadline) Thread.sleep(100)
        family.forEach { if (File("/proc/$it").exists()) android.os.Process.sendSignal(it, SIGKILL) }
        process.destroyForcibly()
    }

    private companion object {
        const val SIGTERM = 15
        const val SIGKILL = 9
        // A whole playlist's details arrive as one line; past this a line is cut (it isn't the app's).
        const val MAX_LINE_CHARS = 64 * 1024 * 1024

        /** Every process below [root], from /proc's parent IDs (the app may read its own processes). */
        fun descendants(root: Int): List<Int> {
            val parents = File("/proc").listFiles().orEmpty().mapNotNull { entry ->
                val id = entry.name.toIntOrNull() ?: return@mapNotNull null
                val stat = runCatching { File(entry, "stat").readText() }.getOrNull() ?: return@mapNotNull null
                // "pid (name) state ppid ...": the name may hold spaces and brackets, so read after the last ")".
                val parent = stat.substringAfterLast(')').trim().split(' ').getOrNull(1)?.toIntOrNull() ?: return@mapNotNull null
                id to parent
            }
            val found = mutableListOf<Int>()
            var level = listOf(root)
            while (level.isNotEmpty()) {
                level = parents.filter { it.second in level }.map { it.first }.filterNot { it in found }
                found += level
            }
            return found
        }
    }
}
