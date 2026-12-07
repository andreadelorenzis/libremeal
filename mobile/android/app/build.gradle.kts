plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

android {
    namespace = "app.libremeal.proto"
    compileSdk = 35

    defaultConfig {
        applicationId = "app.libremeal.proto"
        minSdk = 24
        targetSdk = 35
        versionCode = 1
        versionName = "0.0.1-proto"
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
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
    from("src/main/python")
    into(pySrc)
    doLast { pySrc.get().file("web/__init__.py").asFile.writeText("") }
}
tasks.named("preBuild") { dependsOn(syncServer) }
tasks.matching { it.name.contains("Python", ignoreCase = true) }.configureEach { dependsOn(syncServer) }

chaquopy {
    defaultConfig {
        version = "3.13"
        // wheels/ holds pydantic-core built for Android (.github/workflows/android-proto.yml): not on PyPI
        pip {
            options("--find-links", file("wheels").absolutePath)
            install("-r", "requirements-android.txt")
        }
        extractPackages("app", "web")
    }
    sourceSets {
        getByName("main") { srcDir(pySrc) }
    }
}
