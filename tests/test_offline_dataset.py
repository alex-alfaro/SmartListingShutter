import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from benchmarks.import_offline_dataset import import_dataset
from benchmarks.metadata_dataset import capture_position, digest


class OfflineDatasetTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / "offline" / "item"
        self.folder.mkdir(parents=True)
        self.annotation = self.folder / "annotations.json"
        self.annotation.write_text(json.dumps({"garment": {
            "size": {"label": "24-36 MTHS", "estimated_eu_size": "92/98"}, "brand": "Brand",
        }}))
        self.image = self.folder / "one.jpg"
        Image.new("RGB", (20, 20), "blue").save(self.image)
        self.review = {"item": dict(
            annotations_sha256=digest(self.annotation), notes="Reviewed",
            annotations=dict(category="top", colors=["blue"], patterns=[], prints=[]),
            views={"label-2": dict(filename="one.jpg", sha256=digest(self.image))},
        )}

    def run_import(self):
        review = self.root / "review.json"
        review.write_text(json.dumps(self.review))
        return import_dataset(self.folder.parent, review, self.root / "selection.json")

    def test_nested_labels_keep_observed_size_and_repeated_view(self):
        selection = self.run_import()
        record = selection["garments"][0]
        self.assertEqual(record["annotations"]["size"], ["24-36 MTHS"])
        self.assertNotIn("92/98", selection["size_options"])
        self.assertEqual(capture_position("label-2"), "label")
        self.assertEqual(record["annotations"]["brand"], "Brand")

    def test_changed_annotations_require_review(self):
        self.annotation.write_text("{}")
        with self.assertRaisesRegex(ValueError, "Review annotations again"):
            self.run_import()
        self.assertFalse((self.root / "selection.json").exists())

    def test_unmapped_photos_are_rejected(self):
        Image.new("RGB", (20, 20), "red").save(self.folder / "two.jpg")
        with self.assertRaisesRegex(ValueError, "Every JPEG"):
            self.run_import()

    def test_empty_annotations_are_explicitly_unscored(self):
        self.annotation.write_text("")
        self.review["item"]["annotations_sha256"] = digest(self.annotation)
        self.review["item"]["annotations"] = dict.fromkeys(
            ("category", "colors", "size", "brand", "patterns", "prints"))
        result = self.run_import()
        self.assertTrue(all(v is None for v in result["garments"][0]["annotations"].values()))

    def test_unknown_view_is_rejected(self):
        with self.assertRaises(ValueError):
            capture_position("../../front")
