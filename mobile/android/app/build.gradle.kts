plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

android {
    namespace = "app.libremeal"
    compileSdk = 35

    defaultConfig {
        applicationId = "org.libremeal.app"
        minSdk = 24
        targetSdk = 35
        versionCode = 1
        versionName = "0.4.0-dev"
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
tasks.named("preBuild") { dependsOn(syncServer) }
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
