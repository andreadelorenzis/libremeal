import java.net.URI
import java.security.MessageDigest
import java.util.zip.GZIPInputStream

plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// the Base food database, an asset of the APK (same release and checksum as TIERS in server/app/food/tiers.py)
val foodDbUrl = "https://github.com/andreadelorenzis/libremeal/releases/download/data-2026.11.25/foods-base.db.gz"
val foodDbSha256 = "bae5992436a60d2af0b2f6207c3fe94520fc8187a5e6b9f0496dd91e65a0f49e"

// From the release tag in the workflow (v0.4.0 → LIBREMEAL_VERSION=0.4.0). Android installs an update only if its code is
// not lower: 0.4.0-dev → 40000, 0.4.0-rc2 → 40002, 0.4.0 → 40099, 0.4.1 → 40199.
val appVersion = System.getenv("LIBREMEAL_VERSION")?.takeIf { it.isNotBlank() } ?: "0.4.0-dev"
val appVersionCode = Regex("""(\d+)\.(\d{1,2})\.(\d{1,2})(?:-([A-Za-z]*)\.?(\d{0,2}))?""").matchEntire(appVersion).let { m ->
    checkNotNull(m) { "LIBREMEAL_VERSION: \"$appVersion\" is not like 0.4.0 or 0.4.0-rc1" }
    val (major, minor, patch) = m.groupValues.drop(1).take(3).map { it.toInt() }
    val pre = if (m.groups[4] == null) 99 else (m.groupValues[5].toIntOrNull() ?: 0)
    check(m.groups[4] == null || pre < 99) { "pre-release number too high: $appVersion" }
    major * 1_000_000 + minor * 10_000 + patch * 100 + pre
}

// The release key is never in the repository: without these variables the release APK comes out unsigned.
val keystorePath: String? = System.getenv("ANDROID_KEYSTORE")?.takeIf { it.isNotBlank() }

android {
    namespace = "app.libremeal"
    compileSdk = 35

    defaultConfig {
        applicationId = "org.libremeal.app"
        minSdk = 24
        targetSdk = 35
        versionCode = appVersionCode
        versionName = appVersion
        buildConfigField("String", "FOOD_DB_SHA256", "\"$foodDbSha256\"")
    }
    if (keystorePath != null) {
        signingConfigs.create("release") {
            storeFile = file(keystorePath)
            storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
            keyAlias = "libremeal"
            keyPassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")     // PKCS12: the same as the store
        }
        buildTypes.getByName("release") { signingConfig = signingConfigs.getByName("release") }
    }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    // one APK per ABI, as product flavors: Chaquopy keeps each ABI's Python packages in assets, which ABI splits
    // would not filter. arm64 = phones; x86_64 = emulators and Chromebooks.
    flavorDimensions += "abi"
    productFlavors {
        create("arm64") {
            dimension = "abi"
            ndk { abiFilters += "arm64-v8a" }
        }
        create("x86_64") {
            dimension = "abi"
            ndk { abiFilters += "x86_64" }
        }
    }
}

dependencies {
    implementation("androidx.core:core:1.13.1")          // FileProvider, for the camera
}

// Not named .gz: the Android packager would unpack and rename it. The APK compresses the .db by itself.
val foodDbAssets = layout.buildDirectory.dir("food-db")
val fetchFoodDb by tasks.registering {
    inputs.property("sha256", foodDbSha256)
    outputs.dir(foodDbAssets)
    doLast {
        val pack = URI(foodDbUrl).toURL().openStream().use { it.readBytes() }
        val digest = MessageDigest.getInstance("SHA-256").digest(pack).joinToString("") { "%02x".format(it) }
        check(digest == foodDbSha256) { "foods-base.db.gz: checksum mismatch ($digest)" }
        GZIPInputStream(pack.inputStream()).use { src ->
            foodDbAssets.get().file("foods-base.db").asFile.outputStream().use { src.copyTo(it) }
        }
    }
}
android.sourceSets.getByName("main").assets.srcDir(foodDbAssets)

// The server code and the web app come from ../../server, copied into a generated Python source folder.
// "web" gets an __init__.py so Chaquopy can extract it to the filesystem (StaticFiles needs real files).
val pySrc = layout.buildDirectory.dir("python-src")
val syncServer by tasks.registering(Sync::class) {
    from("../../../server") {
        include("app/**", "web/**")
        exclude("**/__pycache__/**", "**/*.pyc")
    }
    into(pySrc)
    doLast { pySrc.get().file("web/__init__.py").asFile.writeText("") }
}
tasks.named("preBuild") { dependsOn(syncServer, fetchFoodDb) }
tasks.matching { it.name.contains("Python", ignoreCase = true) }.configureEach { dependsOn(syncServer) }

chaquopy {
    defaultConfig {
        version = "3.13"
        // wheels/ holds pydantic-core built for Android (.github/workflows/android.yml): not on PyPI
        pip {
            options("--find-links", file("wheels").absolutePath)
            install("-r", "requirements-android.txt")
        }
        pyc { src = true }                  // compiled at build time: faster first start
        extractPackages("app", "web")
    }
    sourceSets {
        getByName("main") { srcDir(pySrc) }
    }
}
