import java.security.MessageDigest

plugins {
  alias(libs.plugins.android.application)
  alias(libs.plugins.compose.compiler)
  alias(libs.plugins.kotlin.serialization)
}

// Unsigned builds remain available for downstream distributors. Official releases
// pass -PrequireReleaseSigning=true so missing credentials can never fall back.
fun releaseSigningValue(name: String): String? =
    providers.environmentVariable(name).orNull?.takeIf { it.isNotBlank() }
        ?: providers.gradleProperty(name).orNull?.takeIf { it.isNotBlank() }

val releaseSigningValues = listOf("KEYSTORE_FILE", "KEYSTORE_PASSWORD", "KEY_ALIAS", "KEY_PASSWORD")
    .associateWith(::releaseSigningValue)
val requireReleaseSigning = providers.gradleProperty("requireReleaseSigning")
    .orElse("false").get().toBooleanStrict()
val hasReleaseSigning = releaseSigningValues.values.all { it != null }
if (requireReleaseSigning || releaseSigningValues.values.any { it != null }) {
    check(hasReleaseSigning) {
        "Release signing requires KEYSTORE_FILE, KEYSTORE_PASSWORD, KEY_ALIAS, and KEY_PASSWORD."
    }
    check(file(releaseSigningValues.getValue("KEYSTORE_FILE")!!).let { it.isFile && it.canRead() }) {
        "The release keystore must be a readable file."
    }
}

android {
    namespace = "com.example.tavi"
    compileSdk {
        version = release(37) {
            minorApiLevel = 1
        }
    }
    defaultConfig {
        applicationId = "com.tavi.assistant"
        minSdk = 24
        targetSdk = 36
        versionCode = 11
        versionName = "1.0.1"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        providers.gradleProperty("taviTargetAbi").orNull?.let { targetAbi ->
            require(targetAbi in setOf("arm64-v8a", "x86_64")) { "Local neural runtimes require arm64-v8a or x86_64: $targetAbi" }
            ndk.abiFilters.add(targetAbi)
        } ?: ndk.abiFilters.addAll(listOf("arm64-v8a", "x86_64"))
    }

    signingConfigs {
        create("release") {
            if (hasReleaseSigning) {
                storeFile = file(releaseSigningValues.getValue("KEYSTORE_FILE")!!)
                storePassword = releaseSigningValues.getValue("KEYSTORE_PASSWORD")
                keyAlias = releaseSigningValues.getValue("KEY_ALIAS")
                keyPassword = releaseSigningValues.getValue("KEY_PASSWORD")
                enableV1Signing = true
                enableV2Signing = true
                enableV3Signing = true
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            val releaseSigning = signingConfigs.getByName("release")
            if (releaseSigning.storeFile != null) {
                signingConfig = releaseSigning
            }
        }
    }
    compileOptions {
        isCoreLibraryDesugaringEnabled = true
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
      compose = true
      aidl = false
      buildConfig = false
      shaders = false
    }

    packaging {
      jniLibs.excludes += setOf("**/x86/**", "**/armeabi-v7a/**")
      resources {
        excludes += "/META-INF/{AL2.0,LGPL2.1}"
      }
    }

    lint {
        checkReleaseBuilds = true
        abortOnError = true
        checkDependencies = false
        ignoreTestSources = true
        disable += setOf("TypographyFractions", "TypographyQuotes", "GradleDependency")
    }

    testOptions {
      unitTests.isReturnDefaultValues = true
    }
}

kotlin {
    jvmToolchain(17)
}

val speechRuntimeVerification by configurations.creating {
    isCanBeConsumed = false
    isCanBeResolved = true
}
val localSpeechAar = providers.gradleProperty("taviSpeechAar").orNull
val speechRuntimeDependency = "com.k2fsa.sherpa.onnx:sherpa-onnx-static-link-onnxruntime:1.12.20@aar"
val verifySpeechRuntime = tasks.register("verifySpeechRuntime") {
    val artifacts = if (localSpeechAar == null) speechRuntimeVerification else files(localSpeechAar)
    inputs.files(artifacts)
    doLast {
        val artifact = artifacts.singleFile
        val digest = MessageDigest.getInstance("SHA-256")
        artifact.inputStream().use { input ->
            val buffer = ByteArray(65536)
            while (true) { val n = input.read(buffer); if (n < 0) break; digest.update(buffer, 0, n) }
        }
        val actual = digest.digest().joinToString("") { "%02x".format(it) }
        check(actual == "c8a88a8390ea699b24c49a31c56e8b2e3515c5cd5a2a49f8555a3b3fd68d253a") {
            "Offline speech runtime failed its publisher SHA-256 verification."
        }
    }
}
tasks.named("preBuild").configure { dependsOn(verifySpeechRuntime) }

dependencies {
  if (localSpeechAar == null) {
      implementation(speechRuntimeDependency)
      add(speechRuntimeVerification.name, speechRuntimeDependency)
  } else {
      implementation(files(localSpeechAar))
  }
  coreLibraryDesugaring(libs.desugar.jdk.libs)
  implementation("cz.adaptech.tesseract4android:tesseract4android:4.9.0")
  implementation("com.microsoft.onnxruntime:onnxruntime-android:1.32.0")
  implementation("com.google.code.gson:gson:2.15.0")
  val composeBom = platform(libs.androidx.compose.bom)
  implementation(composeBom)
  androidTestImplementation(composeBom)

  // Core Android dependencies
  implementation(libs.androidx.core.ktx)
  implementation(libs.androidx.lifecycle.runtime.ktx)
  implementation(libs.androidx.activity.compose)

  // Arch Components
  implementation(libs.androidx.lifecycle.runtime.compose)
  implementation(libs.androidx.lifecycle.viewmodel.compose)

  // Compose
  implementation(libs.androidx.compose.ui)
  implementation(libs.androidx.compose.ui.tooling.preview)
  implementation(libs.androidx.compose.material3)
  implementation(libs.androidx.compose.material.icons.core)
  // Tooling
  debugImplementation(libs.androidx.compose.ui.tooling)
  // Instrumented tests
  androidTestImplementation(libs.androidx.compose.ui.test.junit4)
  debugImplementation(libs.androidx.compose.ui.test.manifest)

  // Local tests: jUnit, coroutines, Android runner
  testImplementation(libs.junit)
  testImplementation(libs.kotlinx.coroutines.test)
  testImplementation(libs.org.json)

  // MediaPipe Tasks GenAI for on-device Gemma inference (legacy fallback)
  implementation(libs.mediapipe.tasks.genai)

  // Google AI Edge LiteRT-LM for next-gen on-device LLM inference
  implementation(libs.litertlm.android)

  // Instrumented tests: jUnit rules and runners
  androidTestImplementation(libs.androidx.test.core)
  androidTestImplementation(libs.androidx.test.ext.junit)
  androidTestImplementation(libs.androidx.test.runner)
  androidTestImplementation(libs.kotlinx.coroutines.test)
  androidTestImplementation(libs.androidx.test.espresso.core)

  // Navigation
  implementation(libs.androidx.navigation3.ui)
  implementation(libs.androidx.navigation3.runtime)
  implementation(libs.androidx.lifecycle.viewmodel.navigation3)
}
