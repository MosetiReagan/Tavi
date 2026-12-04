# Signed Android releases

Official APKs must be signed with the same developer certificate on every release.
Keep the existing private keystore and its recovery backup outside the repository;
never generate a fresh key in CI. Changing the signing key prevents existing users
from installing an update over their installed app.

## GitHub configuration

The `release` environment is restricted to `main` and `v*` refs. A repository
ruleset protects creation, updates, and deletion of `v*` tags; only repository
administrators can bypass it. Keep those protections in place. Configure the
persistent signing key as `release` **environment secrets**, not repository
secrets:

| Secret | Value |
| --- | --- |
| `KEYSTORE_BASE64` | Base64 encoding of the binary release keystore |
| `KEYSTORE_PASSWORD` | Keystore password |
| `KEY_ALIAS` | Alias of the release private key |
| `KEY_PASSWORD` | Private key password |

Also set the environment **variable** `SIGNING_CERTIFICATE_SHA256` to the release
certificate's SHA-256 fingerprint (64 hexadecimal digits; colons are accepted).
This fingerprint is public and independently pins the intended developer identity.
Official releases use exactly one self-signed Android developer certificate;
additional signers and certificate chains are rejected. This also prevents an app
bundle from mixing entries signed by the developer with entries signed by another
key. A certificate-chain signing policy would require a separate reviewed change.
Inspect it locally with `keytool -list -v -keystore /secure/path/release.jks -alias RELEASE_ALIAS`;
allow keytool to prompt for the password. Do not paste passwords into commands,
logs, issues, or pull requests.

As of the issue #1 investigation, the repository has no configured signing secrets
or certificate variable. The maintainer must supply the persistent release key
before a corrected official APK can be published. The faulty v1.0.0 asset is
unsigned and supplies no signing certificate to recover. If no developer release
key already exists, the maintainer must establish and back up one before the first
signed release; this workflow never creates a production key.

## Build and publish

1. Set `versionName` and a strictly increasing `versionCode` in `app/build.gradle.kts`.
2. Run `python3 -m unittest discover -s scripts -p 'test_prepare_release.py' -v`
   and `./gradlew testDebugUnitTest lintRelease assembleDebug assembleDebugAndroidTest`.
3. Push a tag matching the app version exactly, for example `v1.0.1` for
   `versionName = "1.0.1"`. The tag workflow builds and publishes verified artifacts.

Running **Tavi Release** manually from `main` builds and uploads verified workflow
artifacts without creating a GitHub release. Manual runs selected from another ref
are skipped so that an unreviewed branch cannot use the release signing secrets.
Use a manual run from `main` first to validate signing configuration.
The workflow fails if signing data is missing, the tag differs from the built app
version, the APK or app bundle is unsigned, or either certificate differs from
`SIGNING_CERTIFICATE_SHA256`. It publishes the APK, app bundle, signature report,
and SHA-256 checksums only after all verification passes.

To build locally, provide `KEYSTORE_FILE`, `KEYSTORE_PASSWORD`, `KEY_ALIAS`, and
`KEY_PASSWORD` through the environment or your private Gradle user properties.
`KEYSTORE_FILE` should be an absolute path outside the checkout. Then run:

```bash
./gradlew assembleRelease bundleRelease -PrequireReleaseSigning=true --no-configuration-cache
python3 scripts/prepare_release.py \
  --expected-certificate "$SIGNING_CERTIFICATE_SHA256" \
  --tag v1.0.1 \
  --apksigner "$ANDROID_HOME/build-tools/37.0.0/apksigner"
```

Change the example tag to match `versionName`. `release-output/` must not already
exist; verification refuses to mix artifacts from separate builds.

## Unsigned downstream builds

`./gradlew assembleRelease` without signing variables intentionally continues to
produce `app-release-unsigned.apk` for downstream distributors such as F-Droid,
which manage their own signing. This output is never accepted by the official
release preparation script. Providing only some signing settings is an error.

## Verify an installed update

Download `SHA256SUMS.txt`, `SIGNING-CERTIFICATE.txt`, and the APK from the release.
Check the APK hash and inspect its signing certificate independently:

```bash
sha256sum --check --ignore-missing SHA256SUMS.txt
apksigner verify --verbose --print-certs Tavi-v1.0.1.apk
```

Compare the printed certificate SHA-256 digest with the previously trusted
developer fingerprint. APK verification checks Android signature validity;
installation and inference still require testing on a compatible Android device.
