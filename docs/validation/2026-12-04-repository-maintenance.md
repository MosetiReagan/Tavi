# Issue and dependency review — 4 December 2026

## Scope and findings

Reviewed issue [#1](https://github.com/MosetiReagan/Tavi/issues/1) and Dependabot pull requests #2–11 against `main` at `7521338`.

The published `Tavi-v1.0.0.apk` has SHA-256 `930bb4b06db9bb2b0a00ea576c3756954bca4a3dc0b4b0bc2ac0743db46d728a`. Independent inspection found no JAR manifest or APK signing block. Android Build Tools 37.0.0 `apksigner verify --verbose --print-certs` returned `DOES NOT VERIFY` / `Missing META-INF/MANIFEST.MF`. An Android 15/API 35 x86_64 emulator rejected installation with `INSTALL_PARSE_FAILED_NO_CERTIFICATES`.

The release workflow allowed an absent keystore and selected any APK, including the unsigned output. The replacement workflow requires complete persistent signing credentials and an independently pinned public certificate fingerprint, verifies the exact APK and bundle, and checks the release tag against Gradle output metadata before publication. Version 1.0.1/code 11 is prepared. See [release setup](../RELEASING.md).

## Dependency decisions

| PR | Dependency | Integrated version |
| --- | --- | --- |
| #2 | org.json (host tests) | 20260814 |
| #3 | MediaPipe Tasks GenAI | 0.10.35 |
| #4 | Compose BOM | 2026.11.01 |
| #5 | Android Gradle Plugin | 9.5.3 |
| #6 | Gson | 2.15.0 |
| #7 | ONNX Runtime Android | 1.32.0 |
| #8 | Kotlin plugins | 2.4.21 |
| #9 | Coroutines test | 1.11.0 |
| #10 | LiteRT-LM | 0.20.0 |
| #11 | Gradle wrapper | 9.9.3 |

The Android plugin requires Gradle 9.6 or later. Compose requires compile SDK 37.1, including its minor API level; the older plugin's original failure log only displayed major API 37. The target SDK remains 36 and minimum SDK remains 24. Coupled toolchain updates are grouped in Dependabot.

ONNX 1.32.0 introduces an automatic telemetry `ContentProvider` that constructs an HTTP transport at app startup. Tavi removes that provider during manifest merging and calls `setTelemetry(false)` before creating an embedding session. Inspection of the published source confirmed the provider is the sole Java HTTP-client constructor call. This finding required a privacy fix before accepting the update.

The new LiteRT-LM AAR contains Java 25 bytecode (class version 69). Host JDK 17 tests avoid loading its JNI classes; Android packaging relies on D8/R8. Existing inference measurements from older dependencies do not validate the updated native runtimes.

## Review and publication limits

Separate signing, dependency, QA/security, and independent review agents contributed to this change. Independent review reproduced a mixed-signer bundle edge case and prompted an additional certificate-identity check.

No production signing secrets or certificate variable were configured when inspected. No new production key was generated, and no corrected public APK was published. Issue #1 must remain open until a release signed with the maintainer's persistent key is published and verified. Local signing validation uses an ephemeral test identity only.
