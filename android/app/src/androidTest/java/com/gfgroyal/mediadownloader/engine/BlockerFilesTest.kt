package com.gfgroyal.mediadownloader.engine

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.gfgroyal.mediadownloader.core.FILTER_LISTS
import com.gfgroyal.mediadownloader.core.NEWEST_LISTS
import com.gfgroyal.mediadownloader.core.TRACKERS
import com.gfgroyal.mediadownloader.core.UBLOCK
import com.gfgroyal.mediadownloader.core.gitChecksum
import com.gfgroyal.mediadownloader.core.listAddress
import com.gfgroyal.mediadownloader.core.listsAt
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/** The ad blocker's updates and its engine, with a made-up GitHub. */
@RunWith(AndroidJUnit4::class)
class BlockerFilesTest {
    private val folder = File(InstrumentationRegistry.getInstrumentation().targetContext.cacheDir, "blocker-test").apply { deleteRecursively() }
    private val server = mutableMapOf<String, ByteArray>()
    private val refused = mutableSetOf<String>()
    private val asked = mutableListOf<String>()
    private val files = BlockerFiles(File(folder, "files"), File(folder, "work"), "", convert = { SCRIPTS }, fetch = ::fetch)

    @After
    fun clean() {
        folder.deleteRecursively()
    }

    private fun fetch(address: String): Http.Response {
        asked += address
        if (address in refused) throw HttpRefused(address, 403)
        val content = server[address]
        val final = if (address.endsWith("/releases/latest")) content?.decodeToString() ?: address else address
        return Http.Response(final, if (content == null) 404 else 200, object : HttpURLConnection(URL(address)) {
            override fun getInputStream(): InputStream = (content ?: ByteArray(0)).inputStream()
            override fun connect() = Unit
            override fun disconnect() = Unit
            override fun usingProxy() = false
        })
    }

    private fun sha256(content: ByteArray) = MessageDigest.getInstance("SHA-256").digest(content).joinToString("") { "%02x".format(it) }

    /** Put a release on the server, for the API and as a page. */
    private fun release(repository: String, tag: String, file: String, content: ByteArray) {
        val api = "https://api.github.com/repos/$repository/releases/latest"
        server[api] = """{"tag_name":"$tag","assets":[{"name":"$file","digest":"sha256:${sha256(content)}"}]}""".toByteArray()
        server["https://github.com/$repository/releases/latest"] = "https://github.com/$repository/releases/tag/$tag".toByteArray()
        server["https://github.com/$repository/releases/expanded_assets/$tag"] =
            """<a href="/$repository/releases/download/$tag/$file">$file</a> sha256:${sha256(content)}""".toByteArray()
        server["https://github.com/$repository/releases/download/$tag/$file"] = content
    }

    private fun ublock(tag: String, rule: String, besides: String = "uBlock0.chromium/popup.html") = release("gorhill/uBlock", tag, "uBlock0_$tag.chromium.zip", ByteArrayOutputStream().also { out ->
        ZipOutputStream(out).use { zip ->
            FILTER_LISTS.forEach { zip.putNextEntry(ZipEntry("uBlock0.chromium/${it.released}")); zip.write(rule.toByteArray()) }
            zip.putNextEntry(ZipEntry(besides)); zip.write(1)
        }
    }.toByteArray())

    private fun lists(commit: String, content: String) {
        server[NEWEST_LISTS] = """{"commit":{"sha":"$commit"}}""".toByteArray()
        server[listsAt(commit)] = FILTER_LISTS.joinToString(",", """{"tree":[""", "]}") { """{"path":"${it.path}","sha":"${gitChecksum(content.toByteArray())}"}""" }.toByteArray()
        FILTER_LISTS.forEach { server[listAddress(commit, it.path)] = content.toByteArray() }
    }

    private fun trackers(tag: String) = release("ghostery/trackerdb", tag, "trackerdb.txt",
        "! trackerdb_category:advertising trackerdb_filter\n||tracker.example^\n! trackerdb_category:hosting trackerdb_filter\n||hosting.example^\n".toByteArray())

    private fun BlockEngine.blocks(address: String, kind: String = "script") = check(address, "https://page.example/", kind)

    private fun install() {
        ublock("1.0", "||old.example^")
        lists(FIRST, "||ads.example^\n||stub.example^\$script,redirect=noop.js\npage.example##.banner\n##.advert\npage.example##+js(hello)\n")
        trackers("5")
        runBlocking { assertTrue(files.update().failures.isEmpty()) }
    }

    @Test
    fun theNewestListsBlockAndHide() {
        install()
        files.open()!!.use { engine ->
            assertEquals("-", engine.blocks("https://cdn.ads.example/a.js"))
            assertEquals("-", engine.blocks("https://tracker.example/t"))
            assertEquals("", engine.blocks("https://hosting.example/t"))
            assertEquals("", engine.blocks("https://old.example/t"))
            assertTrue(engine.blocks("https://stub.example/a.js").startsWith("data:application/javascript"))
            val page = engine.page("https://page.example/")!!
            assertEquals(listOf(".banner"), page.hide)
            assertTrue(page.general && "hello there" in page.script)
            assertEquals(listOf(".advert"), engine.hide(listOf("advert", "other"), listOf("id"), page.except))
        }
    }

    @Test
    fun whatIsNewestAlreadyIsNotFetchedAgain() {
        install()
        asked.clear()
        assertFalse(runBlocking { files.update() }.changed)
        assertTrue(asked.none { "/download/" in it || "raw.githubusercontent.com" in it })
    }

    @Test
    fun aDamagedListIsRefused() {
        install()
        lists(SECOND, "||new.example^")
        server[listAddress(SECOND, FILTER_LISTS[0].path)] = "||wrong.example^".toByteArray()
        assertEquals(1, runBlocking { files.update() }.failures.size)
        files.open()!!.use {
            assertEquals("", it.blocks("https://wrong.example/a"))
            assertEquals("-", it.blocks("https://ads.example/a"))
        }
    }

    @Test
    fun whenGitHubsApiRefusesThePagesDo() {
        ublock("1.0", "||old.example^")
        trackers("5")
        refused += listOf(UBLOCK.api, TRACKERS.api, NEWEST_LISTS)
        assertEquals(1, runBlocking { files.update() }.failures.size) // the newest lists wait
        files.open()!!.use {
            assertEquals("-", it.blocks("https://old.example/a"))
            assertEquals("-", it.blocks("https://tracker.example/a"))
        }
    }

    @Test
    fun aPackageThatReachesOutOfItsFolderIsRefused() {
        ublock("1.0", "||old.example^", besides = "uBlock0.chromium/js/../../../out.txt")
        runCatching { runBlocking { files.update() } }
        assertTrue(folder.walk().none { it.name == "out.txt" })
    }

    @Test
    fun withoutUBlockThereIsNothing() {
        val failed = runCatching { runBlocking { files.update() } }.exceptionOrNull()
        assertTrue(failed is IOException)
        assertFalse(files.present)
    }

    @Test
    fun listsThatDoNotWorkGiveWayToTheOnesBefore() {
        install()
        lists(SECOND, "||new.example^")
        runBlocking { files.update() }
        File(folder, "files/current/scripts.json").writeText("damaged")
        files.open()!!.use { assertEquals("-", it.blocks("https://ads.example/a")) }
        // The fast file alone is made anew.
        File(folder, "files/current/rules.dat").writeText("damaged")
        assertNotNull(files.open()?.also { it.close() })
    }

    private companion object {
        val FIRST = "a".repeat(40)
        val SECOND = "b".repeat(40)
        // hello.js says "hello there"; noop.js does nothing.
        const val SCRIPTS = """[{"name":"hello.js","aliases":[],"kind":{"mime":"application/javascript"},"content":"ZnVuY3Rpb24gaGVsbG8oKSB7ICdoZWxsbyB0aGVyZSc7IH0=","dependencies":[],"permission":0},
            {"name":"noop.js","aliases":["noopjs"],"kind":{"mime":"application/javascript"},"content":"KCgpID0+IHt9KSgp"}]"""
    }
}
