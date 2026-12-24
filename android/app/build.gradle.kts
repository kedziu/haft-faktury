import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Klucz podpisu leży poza repo: key.properties (file, password). Bez niego powstaje wersja z kluczem debug,
// której nie da się zainstalować jako aktualizacji wcześniejszej.
val key = Properties().apply { rootProject.file("key.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) } }

android {
    namespace = "pl.vault.app"
    compileSdk = 36
    defaultConfig {
        applicationId = "pl.vault.app"
        minSdk = 29
        targetSdk = 36
        versionCode = 1
        versionName = "0.1"
    }
    signingConfigs {
        if (key.containsKey("file")) create("own") {
            storeFile = file(key.getProperty("file")); storePassword = key.getProperty("password")
            keyAlias = "vault"; keyPassword = key.getProperty("password")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            signingConfig = signingConfigs.findByName("own") ?: signingConfigs.getByName("debug")
        }
    }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
}
kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

dependencies {
    implementation("androidx.activity:activity-ktx:1.10.1")
    testImplementation("junit:junit:4.13.2")
}
