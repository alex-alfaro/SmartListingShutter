import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from benchmarks.studio_smoke import run


class StudioSmokeTests(unittest.TestCase):
    def test_external_stage_is_rejected_before_output_creation(self):
        for background, metadata in (("photoroom", "local"), ("local", "openai"), ("local", "anthropic")):
            with self.subTest(background=background, metadata=metadata), TemporaryDirectory() as root:
                output = Path(root) / "smoke"
                with patch.dict(os.environ, SLS_BACKGROUND_PROVIDER=background, SLS_METADATA_PROVIDER=metadata):
                    with self.assertRaisesRegex(ValueError, "both providers to be local"):
                        asyncio.run(run(SimpleNamespace(output=output)))
                self.assertFalse(output.exists())
