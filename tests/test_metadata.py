import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from sls.inference.local.runtime import run_worker
from sls.metadata import SIZE_OPTIONS, corrections, match_sizes, suggestions, validate_metadata


class MetadataTests(unittest.TestCase):
    def test_size_ocr_matches_options_without_substring_guesses(self):
        for text, expected in [("Gr. 98 / 104", ["98/104"]), ("Size 92 cm", ["92"]),
                               ("192", ["unknown"]), ("", ["unknown"]),
                               ("86–92", ["86/92"]), ("92 98", ["92", "98"])]:
            self.assertEqual(match_sizes(text, SIZE_OPTIONS), expected)

    def test_validation_and_missing_suggestions(self):
        values = dict(category="top", colors=["blue"], brand="unknown", size=["unknown"],
                      patterns=["zebra"], prints=["Paw Patrol", "Chase"])
        self.assertEqual(validate_metadata(**values), values)
        for field, invalid in [("colors", []), ("colors", "blue"), ("patterns", ["a", "b", "c"]),
                               ("prints", [["Chase"]]), ("prints", ["Chase", "chase"]),
                               ("size", []), ("size", ["unknown", "92"]), ("category", "coat")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_metadata(**dict(values, **{field: invalid}))
        fields, missing = suggestions(dict(values, size=["92"], ocr_text=""), SIZE_OPTIONS)
        self.assertEqual(fields["size"], ["unknown"])
        self.assertIn("size", missing)
        self.assertIn("brand", missing)
        self.assertEqual(corrections(dict(values, colors=["red"]), values), dict(count=1, fields=["colors"]))

    @patch.dict("os.environ", {"SLS_INFERENCE_MODE": "oneshot"})
    def test_worker_failure_timeout_and_retry(self):
        image = Image.new("RGB", (3, 3))
        def success(command, **kwargs):
            directory = Path(command[-1])
            request = json.loads((directory / "request.json").read_text())
            self.assertEqual(request["positions"], ["front"])
            (directory / "cutout.png").write_bytes(b"png")
            return subprocess.CompletedProcess(command, 0)
        with patch("sls.inference.local.runtime.subprocess.run", side_effect=[
            subprocess.CompletedProcess([], 1, stderr="CUDA unavailable"),
            subprocess.TimeoutExpired([], 600)]):
            with self.assertRaisesRegex(ValueError, "CUDA unavailable"):
                run_worker("segment", {"front": image})
            with self.assertRaises(subprocess.TimeoutExpired):
                run_worker("segment", {"front": image})
        with patch("sls.inference.local.runtime.subprocess.run", side_effect=success):
            self.assertEqual(run_worker("segment", {"front": image}), b"png")
