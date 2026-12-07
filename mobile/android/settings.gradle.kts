// Prototype (#1): the LibreMeal server (Python, FastAPI) running inside an Android app, shown in a WebView.
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "LibreMealProto"
include(":app")
