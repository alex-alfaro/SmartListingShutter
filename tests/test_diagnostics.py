import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from sls.diagnostics import configure_logging, diagnose, logger, request_id
from sls.inference.local.runtime import run_worker


class DiagnosticsTests(unittest.TestCase):
    def test_callback_file_logging_and_context_reset(self):
        previous = logger.handlers[:], logger.level, logger.propagate
        logger.handlers = []
        try:
            with tempfile.TemporaryDirectory() as root:
                configure_logging(root)
                configure_logging(root)
                self.assertEqual(len(logger.handlers), 2)
                file_handler = next(h for h in logger.handlers if isinstance(h, RotatingFileHandler))
                self.assertEqual(file_handler.backupCount, 3)
                ids = []

                @diagnose("metadata")
                def callback(payload, fail=False):
                    ids.append(request_id.get())
                    if fail:
                        raise ValueError("test failure")
                    return payload

                self.assertEqual(callback("private payload"), "private payload")
                with self.assertRaisesRegex(ValueError, "test failure"):
                    callback("private payload", fail=True)
                self.assertEqual(request_id.get(), "-")
                self.assertNotEqual(*ids)
                content = Path(file_handler.baseFilename).read_text(encoding="utf-8")
                for expected in ("metadata started", "metadata completed", "metadata failed",
                                 "Traceback", "elapsed=", *ids):
                    self.assertIn(expected, content)
                self.assertNotIn("private payload", content)
                for handler in logger.handlers:
                    handler.close()
        finally:
            for handler in logger.handlers:
                handler.close()
            logger.handlers, logger.level, logger.propagate = previous

    @patch.dict("os.environ", {"SLS_INFERENCE_MODE": "oneshot"})
    def test_worker_failure_timeout_and_success_diagnostics(self):
        image = Image.new("RGB", (3, 3))

        def success(command, **kwargs):
            (Path(command[-1]) / "cutout.png").write_bytes(b"png")
            return subprocess.CompletedProcess(command, 0)

        outcomes = [subprocess.CompletedProcess([], 1, stderr="CUDA failed"),
                    subprocess.TimeoutExpired([], 600, stderr=b"loading stalled")]
        with tempfile.TemporaryDirectory() as root, patch("sls.inference.local.runtime.ROOT", Path(root)):
            with self.assertLogs("sls", logging.INFO) as logs:
                with patch("sls.inference.local.runtime.subprocess.run", side_effect=outcomes):
                    with self.assertRaises(ValueError):
                        run_worker("metadata", {"front": image})
                    with self.assertRaises(subprocess.TimeoutExpired):
                        run_worker("metadata", {"front": image})
                with patch("sls.inference.local.runtime.subprocess.run", side_effect=success):
                    self.assertEqual(run_worker("segment", {"front": image}), b"png")
            content = "\n".join(logs.output)
            for expected in ("waiting for GPU", "gpu_wait=", "CUDA failed", "timed out",
                             "loading stalled", "returncode=0"):
                self.assertIn(expected, content)
