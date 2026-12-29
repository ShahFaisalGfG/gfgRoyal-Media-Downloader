import com.android.build.api.variant.FilterConfiguration
import org.gradle.process.ExecOperations
import javax.inject.Inject

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.ksp)
}

// One APK per processor type, plus a universal one; each type's version code ends in its own digit,
// so a phone keeps getting the APK made for it. The universal APK ends in 0 and loses to them all.
val abiCodes = mapOf("armeabi-v7a" to 1, "x86" to 2, "arm64-v8a" to 3, "x86_64" to 4)

// Release signing comes from the environment (the release workflow fills it from Doppler); without it,
// release builds stay unsigned and debug builds use the local debug key.
val releaseKeystore: String? = System.getenv("GFGMD_ANDROID_KEYSTORE")

// F-Droid's build (-Pgfgmd.fdroid=true, set in its recipe): F-Droid brings the app's updates, and yt-dlp is
// updated only after the user said yes, as its inclusion policy asks.
val fdroid = providers.gradleProperty("gfgmd.fdroid").getOrElse("false").toBoolean()

android {
    namespace = "com.gfgroyal.mediadownloader"
    compileSdk = 36
    ndkVersion = "27.1.12297006"

    defaultConfig {
        applicationId = "com.gfgroyal.mediadownloader"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "1.0.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        buildConfigField("boolean", "FDROID", fdroid.toString())
    }

    signingConfigs {
        if (releaseKeystore != null) {
            create("release") {
                storeFile = file(releaseKeystore)
                storePassword = System.getenv("GFGMD_ANDROID_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("GFGMD_ANDROID_KEY_ALIAS")
                keyPassword = System.getenv("GFGMD_ANDROID_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            // yt-dlp runs as Python inside the app; shrinking would gain little and risks the library's
            // reflection-based JSON mapping.
            isMinifyEnabled = false
            if (releaseKeystore != null) signingConfig = signingConfigs.getByName("release")
        }
        debug {
            // scripts/make_screenshots.py gives its copy of the app an ID of its own.
            applicationIdSuffix = providers.gradleProperty("gfgmd.idSuffix").getOrElse(".debug")
            versionNameSuffix = "-debug"
        }
    }

    splits {
        abi {
            isEnable = true
            reset()
            include(*abiCodes.keys.toTypedArray())
            isUniversalApk = true
        }
    }

    packaging {
        // Python, FFmpeg, and QuickJS run as programs from the native library folder, so they must be
        // unpacked at install time rather than read from inside the APK.
        // They come stripped, and so does the ad blocker, so none is touched here.
        jniLibs {
            useLegacyPackaging = true
            keepDebugSymbols += "**/*.so"
        }
        resources { excludes += setOf("META-INF/LICENSE*", "META-INF/NOTICE*", "META-INF/DEPENDENCIES") }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    testOptions { unitTests.isReturnDefaultValues = true }

    // The engine's unit tests also run on a phone (connectedDebugAndroidTest): Android's regular
    // expressions (ICU) and runtime differ from the PC's Java in ways only a device shows.
    sourceSets["androidTest"].java.srcDir("src/test/java")
    sourceSets["androidTest"].resources.srcDir("src/test/resources")
    if (fdroid) sourceSets["release"].manifest.srcFile("src/fdroid/AndroidManifest.xml")
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

/**
 * Builds the Browser's ad blocking engine (android/blocker, in Rust) for each processor type. It needs rustup with
 * the four Android targets; android/README.md has the command.
 */
abstract class BuildBlocker @Inject constructor(private val exec: ExecOperations) : DefaultTask() {
    @get:InputFiles @get:PathSensitive(PathSensitivity.RELATIVE) abstract val sources: ConfigurableFileCollection
    @get:Internal abstract val crate: DirectoryProperty
    @get:Internal abstract val ndk: DirectoryProperty
    @get:Input abstract val ndkVersion: Property<String>
    @get:Input abstract val minSdk: Property<Int>
    /** Cargo's own folder, which keeps what it built for the next time. */
    @get:Internal abstract val work: DirectoryProperty
    @get:OutputDirectory abstract val libraries: DirectoryProperty

    @TaskAction
    fun build() {
        val windows = System.getProperty("os.name").startsWith("Windows")
        val program = if (windows) ".exe" else ""
        val home = File(System.getenv("CARGO_HOME") ?: "${System.getProperty("user.home")}/.cargo")
        val cargo = File(home, "bin/cargo$program").takeIf { it.isFile }?.path ?: "cargo"
        val host = ndk.dir("toolchains/llvm/prebuilt").get().asFile.listFiles()?.singleOrNull() ?: throw GradleException("NDK ${ndkVersion.get()} isn't installed")
        val out = libraries.get().asFile.apply { deleteRecursively() }
        for ((abi, targets) in TARGETS) {
            val (rust, clang) = targets
            try {
                exec.exec {
                    commandLine(cargo, "build", "--quiet", "--release", "--locked", "--lib", "--target", rust, "--target-dir", work.get().asFile.path)
                    workingDir = crate.get().asFile
                    // The engine's messages would name this PC's folders.
                    environment("RUSTFLAGS", "--remap-path-prefix=${home.path}=cargo --remap-path-prefix=${crate.get().asFile.path}=blocker")
                }
            } catch (error: Exception) {
                throw GradleException("The ad blocking engine didn't build for $abi. It needs Rust with this target: rustup target add $rust", error)
            }
            val folder = File(out, abi).apply { mkdirs() }
            exec.exec {
                commandLine(File(host, "bin/clang$program").path, "--target=$clang${minSdk.get()}", "-shared", "-O2", "-s",
                    "-Wl,-soname,libblocker.so", "-Wl,--gc-sections", "-Wl,--exclude-libs,ALL", "-Wl,--no-undefined", "-Wl,-z,max-page-size=16384",
                    "-o", File(folder, "libblocker.so").path, crate.file("src/jni.c").get().asFile.path, File(work.get().asFile, "$rust/release/libblocker.a").path, "-lm")
            }
        }
    }

    private companion object {
        /** Each processor type's name in Rust and in Clang. */
        val TARGETS = mapOf(
            "arm64-v8a" to ("aarch64-linux-android" to "aarch64-linux-android"),
            "armeabi-v7a" to ("armv7-linux-androideabi" to "armv7a-linux-androideabi"),
            "x86" to ("i686-linux-android" to "i686-linux-android"),
            "x86_64" to ("x86_64-linux-android" to "x86_64-linux-android"),
        )
    }
}

val buildBlocker = tasks.register<BuildBlocker>("buildBlocker") {
    val folder = rootProject.layout.projectDirectory.dir("blocker")
    crate = folder
    sources.from(folder.files("Cargo.toml", "Cargo.lock"), folder.dir("src"))
    ndk = androidComponents.sdkComponents.ndkDirectory
    ndkVersion = android.ndkVersion
    minSdk = 26
    work = layout.buildDirectory.dir("blocker")
}

androidComponents {
    onVariants { variant ->
        variant.sources.jniLibs?.addGeneratedSourceDirectory(buildBlocker, BuildBlocker::libraries)
        variant.outputs.forEach { output ->
            val abi = output.filters.find { it.filterType == FilterConfiguration.FilterType.ABI }?.identifier
            val base = output.versionCode.orNull ?: 1
            output.versionCode.set(base * 10 + (abiCodes[abi] ?: 0))
        }
    }
}

ksp {
    arg("room.schemaLocation", "$projectDir/schemas")
}

dependencies {
    implementation(project(":kit"))
    implementation(libs.youtubedl.library)
    implementation(libs.youtubedl.ffmpeg)

    implementation(libs.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.lifecycle.service)
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.ui.tooling.preview)
    implementation(libs.compose.material3)
    implementation(libs.androidx.compose.material.icons)
    debugImplementation(libs.compose.ui.tooling)

    implementation(libs.androidx.room.runtime)
    implementation(libs.androidx.room.ktx)
    ksp(libs.androidx.room.compiler)

    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.coil.compose)
    implementation(libs.okhttp)
    implementation(libs.androidx.javascriptengine)
    implementation(libs.androidx.webkit)
    implementation(libs.androidx.documentfile)
    implementation(libs.androidx.media3.exoplayer)
    implementation(libs.androidx.media3.session)
    implementation(libs.androidx.media3.ui)
    implementation(libs.androidx.core.splashscreen)

    testImplementation(libs.junit4)
    androidTestImplementation(libs.junit4)
    androidTestImplementation(libs.androidx.test.runner)
    androidTestImplementation(libs.androidx.test.junit)
    testImplementation(libs.kotlinx.coroutines.test)
    androidTestImplementation(libs.kotlinx.coroutines.test)
}
