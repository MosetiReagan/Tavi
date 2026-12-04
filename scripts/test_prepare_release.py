"""Publication gates; cryptographic tools are stubbed to exercise failure policy."""

import base64
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from prepare_release import certificate_digest, prepare_release


class PrepareReleaseTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.metadata_path = self.root / "output-metadata.json"
        self.metadata = {
            "applicationId": "com.tavi.assistant",
            "variantName": "release",
            "elements": [{"outputFile": "app-release.apk", "versionName": "1.0.1", "versionCode": 11}],
        }
        self.write_metadata()
        (self.root / "app-release.apk").write_bytes(b"APK fixture")
        self.bundle = self.root / "app-release.aab"
        self.bundle.write_bytes(b"bundle fixture")
        self.output = self.root / "release-output"
        certificate = b"fixture certificate DER"
        self.fingerprint = hashlib.sha256(certificate).hexdigest()
        self.apk_signature = (
            "Verified using v2 scheme (APK Signature Scheme v2): true\n"
            f"Signer #1 certificate SHA-256 digest: {self.fingerprint}\n"
        )
        self.bundle_signature = "jar verified, with signer errors.\n"
        self.bundle_exit_code = 4
        self.bundle_certificate = (
            "-----BEGIN CERTIFICATE-----\n"
            + base64.b64encode(certificate).decode()
            + "\n-----END CERTIFICATE-----\n"
        )
        self.tool_calls = []
        self.tools = patch("prepare_release.subprocess.run", side_effect=self.run_tool)
        self.tools.start()
        self.addCleanup(self.tools.stop)

    def write_metadata(self):
        self.metadata_path.write_text(json.dumps(self.metadata))

    def run_tool(self, command, **kwargs):
        self.tool_calls.append(command)
        if command[0] == "apksigner":
            return subprocess.CompletedProcess(command, 0, self.apk_signature, "")
        if command[0] == "jarsigner":
            self.assertIn("-strict", command)
            return subprocess.CompletedProcess(command, self.bundle_exit_code, self.bundle_signature, "")
        if command[0] == "keytool":
            return subprocess.CompletedProcess(command, 0, self.bundle_certificate, "")
        self.fail(f"Unexpected external tool: {command[0]}")

    def prepare(self, **overrides):
        arguments = {
            "metadata_path": self.metadata_path,
            "bundle_path": self.bundle,
            "output_dir": self.output,
            "expected_certificate": self.fingerprint,
            "tag": "v1.0.1",
        }
        arguments.update(overrides)
        return prepare_release(**arguments)

    def assert_rejected(self, message):
        with self.assertRaisesRegex(ValueError, message):
            self.prepare()
        self.assertFalse(self.output.exists())

    def test_packages_verified_artifacts_and_checksums(self):
        self.prepare()
        self.assertEqual((self.output / "Tavi-v1.0.1.apk").read_bytes(), b"APK fixture")
        self.assertEqual((self.output / "Tavi-v1.0.1.aab").read_bytes(), b"bundle fixture")
        checksums = (self.output / "SHA256SUMS.txt").read_text().splitlines()
        self.assertEqual(len(checksums), 3)
        for line in checksums:
            digest, name = line.split("  ", 1)
            self.assertEqual(digest, hashlib.sha256((self.output / name).read_bytes()).hexdigest())

    def test_accepts_colon_separated_fingerprint(self):
        formatted = ":".join(self.fingerprint[i:i + 2] for i in range(0, 64, 2)).upper()
        self.assertEqual(certificate_digest(formatted), self.fingerprint)

    def test_rejects_invalid_fingerprint_before_running_tools(self):
        with self.assertRaisesRegex(ValueError, "64 hexadecimal"):
            self.prepare(expected_certificate="not-a-fingerprint")
        self.assertEqual(self.tool_calls, [])

    def test_rejects_unsigned_or_traversing_apk_paths(self):
        for filename in ("app-release-unsigned.apk", "../app-release.apk", "/tmp/app-release.apk"):
            with self.subTest(filename=filename):
                self.metadata["elements"][0]["outputFile"] = filename
                self.write_metadata()
                self.assert_rejected("exactly one signed")
        self.assertEqual(self.tool_calls, [])

    def test_rejects_multiple_apk_outputs(self):
        self.metadata["elements"].append(self.metadata["elements"][0].copy())
        self.write_metadata()
        self.assert_rejected("exactly one signed")

    def test_rejects_wrong_application_or_variant(self):
        for field, value in (("applicationId", "org.attacker.app"), ("variantName", "debug")):
            with self.subTest(field=field):
                previous = self.metadata[field]
                self.metadata[field] = value
                self.write_metadata()
                self.assert_rejected("release variant")
                self.metadata[field] = previous

    def test_rejects_tag_version_mismatch_before_running_tools(self):
        with self.assertRaisesRegex(ValueError, "does not match APK versionName"):
            self.prepare(tag="v1.0.2")
        self.assertEqual(self.tool_calls, [])

    def test_rejects_invalid_versions(self):
        self.metadata["elements"][0]["versionName"] = "../1.0.1"
        self.write_metadata()
        self.assert_rejected("versionName")
        self.metadata["elements"][0]["versionName"] = "1.0.1"
        self.metadata["elements"][0]["versionCode"] = 0
        self.write_metadata()
        self.assert_rejected("positive versionCode")

    def test_rejects_wrong_apk_certificate(self):
        self.apk_signature = self.apk_signature.replace(self.fingerprint, "a" * 64)
        self.assert_rejected("APK signing certificate")

    def test_rejects_multiple_apk_signers(self):
        self.apk_signature += f"Signer #2 certificate SHA-256 digest: {self.fingerprint}\n"
        self.assert_rejected("APK signing certificate")

    def test_accepts_build_tools_37_signer_output(self):
        self.apk_signature = (
            "Verified using v2 scheme (APK Signature Scheme v2): true\n"
            "Verified using v3 scheme (APK Signature Scheme v3): true\n"
            "Number of signers: 1\n"
            f"V2.0 Signer: certificate SHA-256 digest: {self.fingerprint}\n"
            f"V3.0 Signer: certificate SHA-256 digest: {self.fingerprint}\n"
        )
        self.prepare()

    def test_rejects_inconsistent_certificates_across_signature_schemes(self):
        self.apk_signature = (
            "Verified using v2 scheme (APK Signature Scheme v2): true\n"
            "Verified using v3 scheme (APK Signature Scheme v3): true\n"
            "Number of signers: 1\n"
            f"V2.0 Signer: certificate SHA-256 digest: {self.fingerprint}\n"
            "V3.0 Signer: certificate SHA-256 digest: " + "a" * 64 + "\n"
        )
        self.assert_rejected("APK signing certificate")

    def test_rejects_multiple_signers_in_build_tools_37_output(self):
        self.apk_signature = (
            "Verified using v2 scheme (APK Signature Scheme v2): true\n"
            "Number of signers: 2\n"
            f"V2.0 Signer: certificate SHA-256 digest: {self.fingerprint}\n"
        )
        self.assert_rejected("APK signing certificate")

    def test_rejects_v1_only_apk(self):
        self.apk_signature = self.apk_signature.replace(": true", ": false")
        self.assert_rejected("verified v2 signature")

    def test_rejects_unsigned_bundle_even_if_jarsigner_exits_zero(self):
        self.bundle_signature = "jar is unsigned.\n"
        self.bundle_exit_code = 0
        self.assert_rejected("app bundle is not signed")

    def test_rejects_unsigned_entries_in_signed_bundle(self):
        self.bundle_exit_code = 4 | 16
        with self.assertRaises(subprocess.CalledProcessError):
            self.prepare()
        self.assertFalse(self.output.exists())

    def test_rejects_wrong_bundle_certificate(self):
        self.bundle_certificate = self.bundle_certificate.replace(
            base64.b64encode(b"fixture certificate DER").decode(),
            base64.b64encode(b"another certificate DER").decode(),
        )
        self.assert_rejected("App bundle signing certificate")

    def test_rejects_bundle_with_additional_signer_even_when_first_certificate_matches(self):
        additional_certificate = (
            "-----BEGIN CERTIFICATE-----\n"
            + base64.b64encode(b"second signer certificate DER").decode()
            + "\n-----END CERTIFICATE-----\n"
        )
        self.bundle_certificate += additional_certificate
        self.assert_rejected("exactly one self-signed developer certificate")

    def test_rejects_existing_output_without_overwriting_files(self):
        self.output.mkdir()
        marker = self.output / "previous-release.apk"
        marker.write_text("keep this")
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual(marker.read_text(), "keep this")

    def test_rejects_external_signature_verification_failure(self):
        with patch("prepare_release.subprocess.run", return_value=subprocess.CompletedProcess([], 1, "", "bad signature")):
            with self.assertRaises(subprocess.CalledProcessError):
                self.prepare()
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
