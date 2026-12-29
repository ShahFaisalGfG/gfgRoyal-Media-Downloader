package com.gfgroyal.mediadownloader.engine

import android.util.Log
import com.gfgroyal.mediadownloader.core.text
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.io.File
import java.io.IOException
import java.util.concurrent.locks.ReentrantReadWriteLock
import kotlin.concurrent.read
import kotlin.concurrent.write

/** What a page needs besides having its requests checked. */
class PageRules(
    /** Selectors of what is hidden on it. */
    val hide: List<String>,
    /** A script that runs before the page's own. */
    val script: String,
    /** Whether the rules for all sites count here too, and the selectors they leave alone. */
    val general: Boolean,
    val except: List<String>,
)

/** The blocking engine, adblock-rust in `android/blocker`, with the rules it was opened with. For any thread. */
class BlockEngine private constructor(private var engine: Long) : AutoCloseable {
    private val use = ReentrantReadWriteLock()

    /** "" when a page may ask for [url], [BLOCKED] when not, or the data: address of what it gets instead. */
    fun check(url: String, page: String, kind: String, method: String = "GET"): String =
        use.read { if (engine == 0L) "" else check(engine, url.bytes(), page.bytes(), kind.bytes(), method.bytes()).decodeToString() }

    fun page(url: String): PageRules? {
        val told = use.read { if (engine == 0L) "" else page(engine, url.bytes()).decodeToString() }
        if (told.isEmpty()) return null
        val rules = Json.parseToJsonElement(told) as? JsonObject ?: return null
        fun list(name: String) = (rules[name] as? JsonArray).orEmpty().map { it.text() }
        return PageRules(list("hide"), rules["script"].text(), (rules["general"] as? JsonPrimitive)?.content == "true", list("except"))
    }

    /** The selectors among the rules for all sites that hide something with one of these [classes] or [ids]. */
    fun hide(classes: List<String>, ids: List<String>, except: List<String>): List<String> = use.read {
        if (engine == 0L) emptyList() else hide(engine, classes.lines(), ids.lines(), except.lines()).decodeToString().split('\n').filter { it.isNotEmpty() }
    }

    override fun close() = use.write {
        close(engine)
        engine = 0
    }

    companion object {
        const val BLOCKED = "-"

        private val loaded by lazy { runCatching { System.loadLibrary("blocker") }.onFailure { Log.e("BlockEngine", "the engine doesn't load", it) }.isSuccess }

        /** Read the filter lists in [lists] and write them to [into], for [open]. */
        fun build(lists: File, into: File) {
            if (!loaded || !build(lists.path.bytes(), into.path.bytes())) throw IOException("the filter lists couldn't be read")
        }

        /** An engine with the rules [build] wrote and the scripts in [resources]; null when they can't be used. */
        fun open(rules: File, resources: File): BlockEngine? =
            if (loaded) open(rules.path.bytes(), resources.path.bytes()).takeIf { it != 0L }?.let(::BlockEngine) else null

        private fun String.bytes(): ByteArray = (this + '\u0000').encodeToByteArray()
        private fun List<String>.lines(): ByteArray = joinToString("\n").replace("\u0000", "").bytes()

        @JvmStatic private external fun build(lists: ByteArray, into: ByteArray): Boolean
        @JvmStatic private external fun open(rules: ByteArray, resources: ByteArray): Long
        @JvmStatic private external fun check(engine: Long, url: ByteArray, page: ByteArray, kind: ByteArray, method: ByteArray): ByteArray
        @JvmStatic private external fun page(engine: Long, url: ByteArray): ByteArray
        @JvmStatic private external fun hide(engine: Long, classes: ByteArray, ids: ByteArray, except: ByteArray): ByteArray
        @JvmStatic private external fun close(engine: Long)
    }
}
