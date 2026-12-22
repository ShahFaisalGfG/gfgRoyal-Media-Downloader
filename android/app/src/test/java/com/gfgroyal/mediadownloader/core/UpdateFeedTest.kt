package com.gfgroyal.mediadownloader.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Base64

/** The signed Android update feed, ported from test_update_feed.py and test_signature.py (no network). */
class UpdateFeedTest {
    // test_signature.py's vectors: a throwaway key whose private half was discarded, signing MESSAGE.
    private val key = """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEvH5xKAcDTn8Ok+I042bAvGWG7WJC
AJoUluXXegzRXuSwovM63dShXLoBIOEpeYzYx9USP377kg56w0g1CvmJmg==
-----END PUBLIC KEY-----
"""
    private val otherKey = """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAERBPneBHpq91VoTtVHZXsUMXkljeK
gCDW68ltOfSLinl6OOJrAMQkX53LMpygNVhOwSH9iepUDaRo92QeDpQgxQ==
-----END PUBLIC KEY-----
"""
    private val message = "gfgRoyal update signature test vector\n".toByteArray()
    private val signature = "Q1O0ptfNhoWNMHkhH+5gST30pANcopuC5Y1Wr+v5Yw6k8z+y/cp+dPsZaB0ycxLtsah9Iv7/JXoU0BJi2SUung==\n"

    private val sha = "ab".repeat(32)
    private val source = UpdateSource("1.0.0", "https://github.com/owner/repo", "https://api.github.com/repos/owner/repo/releases", listOf("test key"))

    // Signatures are good when the .sig body is "good" (the ECDSA check has tests of its own).
    private val trusted: Verifier = { _, sig, _ -> sig.trim() == "good" }

    private fun manifest(version: String = "1.1.0", tag: String = "android-v$version", app: String = ANDROID_APP, packages: String? = null) = """
        {"schema":1,"app":"$app","version":"$version","tag":"$tag",
         "notes_url":"https://github.com/owner/repo/releases/tag/$tag",
         "packages":${packages ?: """[{"kind":"apk","edition":"arm64-v8a","files":[{"name":"gfgmd-$version-arm64-v8a.apk","size":10,"sha256":"$sha"}]},
                     {"kind":"apk","edition":"universal","files":[{"name":"gfgmd-$version-universal.apk","size":11,"sha256":"$sha"}]}]"""}}
    """.trimIndent().toByteArray()

    private fun failure(block: () -> Unit): String = (runCatching(block).exceptionOrNull() as FeedError).message.orEmpty()

    @Test
    fun thePublishersSignatureVerifies() {
        assertTrue(verifySignature(message, signature, listOf(key)))
        assertFalse(verifySignature(message + ' '.code.toByte(), signature, listOf(key)))
        assertFalse(verifySignature(message, signature, listOf(otherKey)))
        assertTrue(verifySignature(message, signature, listOf(otherKey, key)))
        assertFalse(verifySignature(message, signature, emptyList()))
        val changed = Base64.getDecoder().decode(signature.trim()).also { it[10] = (it[10].toInt() xor 1).toByte() }
        assertFalse(verifySignature(message, Base64.getEncoder().encodeToString(changed), listOf(key)))
    }

    @Test
    fun malformedSignaturesAndKeysAreRefused() {
        val raw = Base64.getDecoder().decode(signature.trim())
        for (bad in listOf(Base64.getEncoder().encodeToString(raw.copyOf(63)), "not base64!")) {
            assertTrue(runCatching { verifySignature(message, bad, listOf(key)) }.exceptionOrNull() is SignatureError)
        }
        assertTrue(runCatching { publicKey("-----BEGIN PUBLIC KEY-----\nMCowBQYDK2VwAyEA\n-----END PUBLIC KEY-----") }.exceptionOrNull() is SignatureError)
    }

    @Test
    fun versionsCompareAsNumbers() {
        assertEquals(Triple(10, 0, 12), parseVersion("10.0.12"))
        for (bad in listOf("3.4", "3.4.0.1", "v3.4.0", "03.4.0", "3.4.0-beta", "")) {
            assertTrue(bad, runCatching { parseVersion(bad) }.isFailure)
        }
        assertTrue(isNewer("3.10.0", "3.9.9"))
        assertFalse(isNewer("3.3.0", "3.3.0"))
        assertFalse(isNewer("3.2.9", "3.3.0"))
    }

    @Test
    fun theNewestAndroidTagIsFoundAmongDesktopReleases() {
        val list = STRICT_JSON.parseToJsonElement("""[
            {"tag_name":"v1.2.0"},{"tag_name":"android-v1.10.0","prerelease":true},{"tag_name":"android-v1.9.0"},
            {"tag_name":"android-v1.2.0"},{"tag_name":"android-v2.0.0","draft":true},{"tag_name":"android-vx"}]""")
        assertEquals("android-v1.9.0", newestAndroidTag(list))
        assertNull(newestAndroidTag(STRICT_JSON.parseToJsonElement("""[{"tag_name":"v1.2.0"}]""")))
    }

    private fun serve(bodies: Map<String, ByteArray>) = Opener { _, url, _ -> bodies[url] }

    private fun releases(tag: String = "android-v1.1.0") = """[{"tag_name":"v1.2.0"},{"tag_name":"$tag"}]""".toByteArray()

    @Test
    fun aSignedReleaseIsFetched() {
        val opener = serve(mapOf(
            source.apiUrl to releases(),
            source.fileUrl("android-v1.1.0", MANIFEST_NAME) to manifest(),
            source.fileUrl("android-v1.1.0", SIGNATURE_NAME) to "good".toByteArray(),
        ))
        val release = fetchRelease(source, opener, trusted)!!
        assertEquals("1.1.0", release.version)
        assertTrue(release.manifest.contentEquals(manifest()))
        assertEquals("gfgmd-1.1.0-arm64-v8a.apk", pickPackage(release, "apk", "arm64-v8a")!!.files[0].name)
        assertNull(pickPackage(release, "apk", "x86"))
        assertTrue("not signed" in failure { fetchRelease(source, opener) { _, _, _ -> false } })
        // With the real ECDSA check, "good" isn't even a signature.
        assertTrue("signature can't be checked" in failure { fetchRelease(source, opener) })
    }

    @Test
    fun noReleasesMeansNoUpdateInformation() {
        assertNull(fetchRelease(source, serve(emptyMap())))
        assertNull(fetchRelease(source, serve(mapOf(source.apiUrl to "[]".toByteArray()))))
        assertNull(fetchRelease(source, serve(mapOf(source.apiUrl to releases()))))
    }

    @Test
    fun aMissingSignatureOrKeyIsRefused() {
        val opener = serve(mapOf(source.apiUrl to releases(), source.fileUrl("android-v1.1.0", MANIFEST_NAME) to manifest()))
        assertTrue("HTTP 404" in failure { fetchRelease(source, opener, trusted) })
        assertTrue("no signing key" in failure { verifyRelease(source.copy(publicKeys = emptyList()), manifest(), "good".toByteArray(), trusted) })
        assertTrue("larger" in failure {
            fetchRelease(source, serve(mapOf(source.apiUrl to releases(), source.fileUrl("android-v1.1.0", MANIFEST_NAME) to ByteArray(65 * 1024))), trusted)
        })
    }

    @Test
    fun unexpectedManifestsAreRefused() {
        assertTrue("not ${ANDROID_APP}" in failure { parseManifest(manifest(app = "gfgLock"), ANDROID_APP) })
        assertTrue("not a version" in failure { parseManifest(manifest(version = "1.1", tag = "android-v1.1"), ANDROID_APP) })
        assertTrue("doesn't match" in failure { parseManifest(manifest(tag = "v1.1.0"), ANDROID_APP) })
        assertTrue("no packages" in failure { parseManifest(manifest(packages = "{}"), ANDROID_APP) })
        assertTrue("unknown package kind" in failure {
            parseManifest(manifest(packages = """[{"kind":"user","files":[{"name":"a.exe","size":1,"sha256":"$sha"}]}]"""), ANDROID_APP)
        })
        for (name in listOf("../evil.apk", "sub/evil.apk", ".hidden", "a..apk")) {
            assertTrue(name, "unsafe file name" in failure {
                parseManifest(manifest(packages = """[{"kind":"apk","files":[{"name":"$name","size":1,"sha256":"$sha"}]}]"""), ANDROID_APP)
            })
        }
        for (entry in listOf("""{"name":"a.apk","size":0,"sha256":"$sha"}""", """{"name":"a.apk","size":true,"sha256":"$sha"}""",
            """{"name":"a.apk","size":1,"sha256":"${sha.uppercase()}"}""")) {
            assertTrue(entry, runCatching { parseManifest(manifest(packages = """[{"kind":"apk","files":[$entry]}]"""), ANDROID_APP) }.isFailure)
        }
        assertTrue("JSON" in failure { parseManifest(byteArrayOf(0xff.toByte(), '{'.code.toByte()), ANDROID_APP) })
        // The release list said android-v1.1.0, but the signed manifest describes another release.
        val elsewhere = serve(mapOf(source.apiUrl to releases("android-v1.0.5"),
            source.fileUrl("android-v1.0.5", MANIFEST_NAME) to manifest(), source.fileUrl("android-v1.0.5", SIGNATURE_NAME) to "good".toByteArray()))
        assertTrue("describes android-v1.1.0" in failure { fetchRelease(source, elsewhere, trusted) })
    }

    @Test
    fun onlyHttpsIsOpened() {
        for (url in listOf("http://github.com/a", "ftp://github.com/a", "file:///a", "http://127.0.0.1:8765/a")) {
            assertTrue(url, runCatching { checkFeedUrl(source, url) }.exceptionOrNull() is FeedUnreachable)
        }
        val staging = source.copy(baseUrl = "http://127.0.0.1:8765", allowLocalHttp = true)
        checkFeedUrl(staging, "http://127.0.0.1:8765/releases/download/android-v1.1.0/update-android.json")
        assertTrue(runCatching { checkFeedUrl(staging, "http://example.com/a") }.isFailure)
        assertEquals("https://github.com/owner/repo/releases/download/android-v1.1.0/a.apk", source.fileUrl("android-v1.1.0", "a.apk"))
    }

    /**
     * The release side and the app agree: android/scripts/make_android_manifest.py wrote this manifest for
     * five dummy APKs and scripts/sign_update.py signed it with a throwaway key (its private half discarded).
     */
    @Test
    fun aManifestTheReleaseWorkflowSignsIsTrusted() {
        fun resource(name: String) = javaClass.getResourceAsStream("/vectors/android-release/$name")!!.readBytes()
        val signed = source.copy(publicKeys = listOf(resource("public-key.pem").toString(Charsets.US_ASCII)))
        val release = verifyRelease(signed, resource("update-android.json"), resource("update-android.json.sig"))
        assertEquals("android-v1.2.3", release.tag)
        assertEquals(setOf("arm64-v8a", "armeabi-v7a", "x86_64", "x86", "universal"), release.packages.map { it.edition }.toSet())
        assertEquals("gfgRoyal-Media-Downloader-Android_1.2.3_universal.apk", pickPackage(release, "apk", "universal")!!.files[0].name)
        assertTrue("not signed" in failure { verifyRelease(source.copy(publicKeys = listOf(key)), resource("update-android.json"), resource("update-android.json.sig")) })
    }

    @Test
    fun ytDlpChecksumsAndTagsAreRead() {
        val sums = parseChecksums("${"AB".repeat(32)}  yt-dlp\n${"cd".repeat(32)} *yt-dlp.exe\nnot a line\n")
        assertEquals(mapOf("yt-dlp" to "ab".repeat(32), "yt-dlp.exe" to "cd".repeat(32)), sums)
        assertEquals("2026.11.20", releaseTag("https://github.com/yt-dlp/yt-dlp/releases/download/2026.11.20/SHA2-256SUMS"))
        assertEquals("", releaseTag("https://github.com/yt-dlp/yt-dlp/releases/latest"))
        assertTrue(allowedToolUrl("https://release-assets.githubusercontent.com/x"))
        assertFalse(allowedToolUrl("http://github.com/x") || allowedToolUrl("https://evil.example/x"))
    }
}
