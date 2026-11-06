import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import certifi


class CertificateStartupTests(unittest.TestCase):
    def run_import(self, certificate_file):
        env = os.environ.copy()
        env["SSL_CERT_FILE"] = certificate_file
        env["GRADIO_ANALYTICS_ENABLED"] = "False"
        return subprocess.run(
            [sys.executable, "-c", "import app; import os; print(os.environ.get('SSL_CERT_FILE', 'DEFAULT'))"],
            cwd=Path(__file__).resolve().parents[1], env=env,
            capture_output=True, text=True, timeout=60,
        )

    def test_missing_bundle_recovers_before_gradio_import(self):
        with tempfile.TemporaryDirectory() as root:
            result = self.run_import(str(Path(root) / "missing.pem"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "DEFAULT")
        self.assertIn("TLS verification remains enabled", result.stderr)

    def test_valid_custom_bundle_is_preserved(self):
        result = self.run_import(certifi.where())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), certifi.where())

    def test_malformed_existing_bundle_is_not_silently_ignored(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = Path(root) / "invalid.pem"
            bundle.write_text("not a certificate")
            result = self.run_import(str(bundle))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SSLError", result.stderr)
