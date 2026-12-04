#!/usr/bin/env python3
"""Verify the release signer and package only the expected Gradle artifacts."""

import argparse
import hashlib
import json
import re
import shutil
import ssl
import subprocess
from pathlib import Path


def certificate_digest(value):
    digest = re.sub(r"[\s:]", "", value).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Signing certificate SHA-256 must contain exactly 64 hexadecimal digits.")
    return digest


def run_checked(command, acceptable_exit_codes=(0,)):
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    if result.returncode not in acceptable_exit_codes:
        raise subprocess.CalledProcessError(result.returncode, command)
    return result.stdout


def prepare_release(metadata_path, bundle_path, output_dir, expected_certificate, tag="", apksigner="apksigner"):
    expected_certificate = certificate_digest(expected_certificate)
    metadata = json.loads(metadata_path.read_text())
    if not isinstance(metadata, dict) or metadata.get("applicationId") != "com.tavi.assistant" or metadata.get("variantName") != "release":
        raise ValueError("Expected the com.tavi.assistant release variant.")
    elements = metadata.get("elements", [])
    if not isinstance(elements, list) or len(elements) != 1 or not isinstance(elements[0], dict) or elements[0].get("outputFile") != "app-release.apk":
        raise ValueError("Expected exactly one signed app-release.apk; unsigned or split outputs cannot be published.")
    version = elements[0].get("versionName", "")
    if not re.fullmatch(r"[0-9][0-9A-Za-z.+-]*", version):
        raise ValueError("The APK versionName is missing or cannot be used in a release filename.")
    version_code = elements[0].get("versionCode")
    if type(version_code) is not int or version_code <= 0:
        raise ValueError("The APK must have a positive versionCode.")
    if tag and tag != f"v{version}":
        raise ValueError(f"Release tag {tag!r} does not match APK versionName {version!r}.")

    apk = metadata_path.parent / "app-release.apk"
    signature = run_checked([apksigner, "verify", "--verbose", "--print-certs", str(apk)])
    signers = re.findall(
        r"^(?:Signer #\d+ certificate SHA-256 digest|V\d+(?:\.\d+)? Signer: certificate SHA-256 digest): ([0-9a-fA-F]+)$",
        signature,
        re.MULTILINE,
    )
    signer_count = re.search(r"^Number of signers: (\d+)$", signature, re.MULTILINE)
    one_reported_signer = signer_count is not None and signer_count.group(1) == "1"
    one_legacy_signer = signer_count is None and len(signers) == 1
    if (
        not signers
        or not (one_reported_signer or one_legacy_signer)
        or len({digest.lower() for digest in signers}) != 1
        or certificate_digest(signers[0]) != expected_certificate
    ):
        raise ValueError("APK signing certificate does not match the pinned release certificate.")
    if "Verified using v2 scheme (APK Signature Scheme v2): true" not in signature:
        raise ValueError("APK must have a verified v2 signature for Android 7.0 and later.")

    # Strict verification rejects unsigned entries (exit-code bit 16). Permit
    # only bit 4 for a self-signed/untrusted chain; Android developer certificates
    # are pinned independently below instead of requiring a public CA.
    bundle_signature = run_checked(
        ["jarsigner", "-J-Duser.language=en", "-J-Duser.country=US", "-verify", "-strict", str(bundle_path)],
        acceptable_exit_codes=(0, 4),
    )
    if not re.search(r"^jar verified(?:\.|, with signer errors\.)$", bundle_signature, re.MULTILINE):
        raise ValueError("The release app bundle is not signed.")
    bundle_certs = run_checked(["keytool", "-J-Duser.language=en", "-J-Duser.country=US", "-printcert", "-rfc", "-jarfile", str(bundle_path)])
    # Official Android releases use one self-signed developer certificate.
    # Checking only the first certificate would accept disjoint entry sets signed
    # by an additional key even when jarsigner's strict verification succeeds.
    certs = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", bundle_certs, re.DOTALL)
    if len(certs) != 1:
        raise ValueError("App bundle must contain exactly one self-signed developer certificate.")
    if hashlib.sha256(ssl.PEM_cert_to_DER_cert(certs[0])).hexdigest() != expected_certificate:
        raise ValueError("App bundle signing certificate does not match the pinned release certificate.")

    # Never combine a new release with leftovers from another build.
    output_dir.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(apk, output_dir / f"Tavi-v{version}.apk")
    shutil.copyfile(bundle_path, output_dir / f"Tavi-v{version}.aab")
    (output_dir / "SIGNING-CERTIFICATE.txt").write_text(
        f"Package: com.tavi.assistant\nVersion: {version}\nVersion code: {version_code}\n"
        f"Signing certificate SHA-256: {expected_certificate}\n\n{signature}"
    )
    checksums = []
    for artifact in sorted(output_dir.iterdir()):
        with artifact.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        checksums.append(f"{digest}  {artifact.name}\n")
    (output_dir / "SHA256SUMS.txt").write_text("".join(checksums))
    print(f"Verified release v{version} ({version_code}) with signing certificate SHA-256 {expected_certificate}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, default=Path("app/build/outputs/apk/release/output-metadata.json"))
    parser.add_argument("--bundle", type=Path, default=Path("app/build/outputs/bundle/release/app-release.aab"))
    parser.add_argument("--output", type=Path, default=Path("release-output"))
    parser.add_argument("--expected-certificate", required=True)
    parser.add_argument("--tag", default="")
    parser.add_argument("--apksigner", default="apksigner")
    args = parser.parse_args()
    try:
        prepare_release(args.metadata, args.bundle, args.output, args.expected_certificate, args.tag, args.apksigner)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Release verification failed: {error}\n")


if __name__ == "__main__":
    main()
