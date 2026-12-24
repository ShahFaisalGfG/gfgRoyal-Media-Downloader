import com.android.build.api.variant.FilterConfiguration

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

android {
    namespace = "com.gfgroyal.mediadownloader"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.gfgroyal.mediadownloader"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "1.0.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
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
        jniLibs { useLegacyPackaging = true }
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
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

androidComponents {
    onVariants { variant ->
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
    implementation(libs.androidx.javascriptengine)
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
}
