// LibreMeal for Android (#2): the server (Python, FastAPI) runs inside the app, the web app is shown in a WebView.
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
rootProject.name = "LibreMeal"
include(":app")
