from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from sls.ground_truth import export_recording
from sls.workflow import POSITIONS


class GroundTruthTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.folder = self.root / "dataset1"
        self.folder.mkdir()
        self.version = "20261110T090000.000000Z_1"
        self.names = ("clip #1.mov", "clip.mp4")
        for name in self.names:
            (self.folder / name).touch()
        self.photos = {key: self.root / f"{key}.png" for key in POSITIONS}
        for path, color in zip(self.photos.values(), ["red", "blue", "black"]):
            Image.new("RGB", (5, 3), color).save(path)
        self.times = dict(front=1.5, label=2.5, back=3.5)
        self.metadata = dict(shape="dress", brand="Custom", size="98/104", colors=["red", "blue"])

    def export(self, name):
        return export_recording(self.root, "dataset1", name, self.photos, self.times, self.metadata, self.version)

    def test_concurrent_exports_and_retake(self):
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(self.export, self.names))
        manifest = self.folder / f"ground_truth_{self.version}.json"
        before = json.loads(manifest.read_text())
        Image.new("RGB", (5, 3), "green").save(self.photos["label"])
        self.export(self.names[0])
        after = json.loads(manifest.read_text())
        self.assertEqual(after[self.names[1]], before[self.names[1]])
        item = after[self.names[0]]
        self.assertEqual(item["metadata"], self.metadata)
        self.assertEqual(item["timestamps_seconds"], self.times)
        for position, relative in item["images"].items():
            path = self.folder / relative
            self.assertFalse(Path(relative).is_absolute())
            self.assertTrue(path.resolve().is_relative_to(self.folder))
            self.assertEqual(path.read_bytes(), self.photos[position].read_bytes())

    def test_failure_preserves_previous_export(self):
        self.export(self.names[0])
        manifest = self.folder / f"ground_truth_{self.version}.json"
        previous = manifest.read_bytes()
        with patch.object(Path, "write_bytes", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.export(self.names[0])
        self.assertEqual(manifest.read_bytes(), previous)
        with self.assertRaises(ValueError):
            self.export("../elsewhere.mov")
