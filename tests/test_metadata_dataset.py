import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from PIL import Image, ImageDraw

from benchmarks.metadata_dataset import (
    assign_splits, coverage, digest, extract_public, prepare, validate_annotations,
)


class MetadataDatasetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        Image.new("RGB", (20, 20), "blue").save(self.root / "source.png")
        self.annotations = dict(category="t-shirt", colors=["blue"], brand=None,
                                size=["unknown"], patterns=[], prints=["Paw Patrol", "Chase"])
        self.record = dict(
            id="one", group_id="garment-one", single_garment=True, reviewer="reviewer",
            review_notes="One isolated garment", annotations=self.annotations, ocr_evidence="",
            provenance=dict(kind="public", dataset="fixture", version="1", source="fixture",
                            use_terms="synthetic test fixture"),
            views=dict(front=dict(source="source.png", source_sha256=digest(self.root / "source.png"))),
        )
        self.selection = dict(schema_version=1, seed=24, size_options=["92"], garments=[self.record])

    @staticmethod
    def backend(image, position):
        mask = Image.new("L", image.size)
        ImageDraw.Draw(mask).rectangle((3, 3, 16, 16), fill=255)
        return mask

    def write_selection(self):
        path = self.root / "selection.json"
        path.write_text(json.dumps(self.selection), encoding="utf-8")
        return path

    def test_schema_cardinality_and_size_options(self):
        validate_annotations(self.annotations, ["92"])
        for field, value in [("colors", []), ("colors", ["a", "b", "c"]),
                             ("patterns", ["a", "b", "c"]), ("size", "92"),
                             ("size", ["98"]), ("size", ["unknown", "92"]),
                             ("prints", [{"subject": "Chase"}]), ("prints", ["Chase", "chase"])]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                validate_annotations(dict(self.annotations, **{field: value}), ["92"])

    def test_prepare_preserves_pixels_and_reports_missing(self):
        result = prepare(self.write_selection(), self.root / "output", backend=self.backend)
        view = result["garments"][0]["views"]["front"]
        with Image.open(self.root / "output" / view["cutout"]) as cutout:
            self.assertEqual(cutout.mode, "RGBA")
            self.assertEqual(cutout.getchannel("A").getextrema(), (0, 255))
            self.assertEqual(cutout.getpixel((10, 10)), (0, 0, 255, 255))
        split = result["garments"][0]["split"]
        counts = coverage(result["garments"])[f"public/{split}"]
        self.assertEqual(counts["missing"]["brand"], 1)
        self.assertEqual(counts["scored"]["patterns"], 1)
        self.assertTrue((self.root / "output" / "review.html").is_file())

    def test_changed_source_or_ineligible_image_rejected(self):
        for change in ("hash", "eligibility", "escape"):
            with self.subTest(change=change):
                original = copy.deepcopy(self.record)
                if change == "hash":
                    self.record["views"]["front"]["source_sha256"] = "wrong"
                elif change == "eligibility":
                    self.record["single_garment"] = False
                else:
                    self.record["views"]["front"]["source"] = "../outside.png"
                with self.assertRaises(ValueError):
                    prepare(self.write_selection(), self.root / "output", backend=self.backend)
                self.record.clear()
                self.record.update(original)
                self.assertFalse((self.root / "output").exists())

    def test_duplicate_pixels_require_same_group(self):
        other = copy.deepcopy(self.record)
        other.update(id="two", group_id="garment-two")
        self.selection["garments"].append(other)
        with self.assertRaisesRegex(ValueError, "Duplicate source"):
            prepare(self.write_selection(), self.root / "output", backend=self.backend)
        other["group_id"] = self.record["group_id"]
        result = prepare(self.write_selection(), self.root / "output", backend=self.backend)
        self.assertEqual(result["garments"][0]["split"], result["garments"][1]["split"])

    def test_frozen_split_and_duplicate_registry_survive_extension(self):
        self.record["split"] = "held-out"
        prepare(self.write_selection(), self.root / "first", backend=self.backend)
        previous = self.root / "first" / "manifest.json"
        self.record["split"] = "tuning"
        with self.assertRaisesRegex(ValueError, "frozen split"):
            prepare(self.write_selection(), self.root / "next", previous, self.backend)
        self.record.update(id="new-id", group_id="new-group", split="tuning")
        with self.assertRaisesRegex(ValueError, "Duplicate source"):
            prepare(self.write_selection(), self.root / "next", previous, self.backend)

    def test_failure_does_not_publish_partial_dataset(self):
        def fail(image, position):
            raise RuntimeError("inference failed")
        with self.assertRaises(ValueError):
            prepare(self.write_selection(), self.root / "output", backend=fail)
        self.assertFalse((self.root / "output").exists())

    def test_split_extension_is_stable(self):
        initial = assign_splits([self.record], 24)
        extended = assign_splits([dict(self.record, group_id="new"), self.record], 24)
        self.assertEqual(initial["garment-one"], extended["garment-one"])

    def test_public_archive_is_pinned_and_only_selected_member_is_written(self):
        archive = self.root / "public.zip"
        with zipfile.ZipFile(archive, "w") as source:
            source.write(self.root / "source.png", "images/one.png")
            source.writestr("../unselected.txt", "must stay in archive")
        self.record["provenance"].update(archive_sha256=digest(archive), archive_member="images/one.png")
        self.record["views"]["front"]["source"] = "imported/image.png"
        extract_public(self.write_selection(), archive)
        self.assertEqual(digest(self.root / "imported/image.png"), digest(self.root / "source.png"))
        self.assertFalse((self.root / "unselected.txt").exists())
        self.record["provenance"]["archive_sha256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "archive hash"):
            extract_public(self.write_selection(), archive)

    def test_existing_mask_uses_approved_checkpoint(self):
        from sls.inference import BIREFNET_SHA256
        self.backend(Image.new("RGB", (20, 20)), "front").save(self.root / "mask.png")
        self.record["views"]["front"].update(mask="mask.png", mask_sha256=digest(self.root / "mask.png"),
                                             checkpoint_sha256=BIREFNET_SHA256)
        def unused(image, position):
            self.fail("Existing mask should avoid model inference")
        prepare(self.write_selection(), self.root / "output", backend=unused)
        self.record["views"]["front"]["checkpoint_sha256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "approved BiRefNet"):
            prepare(self.write_selection(), self.root / "wrong", backend=unused)


if __name__ == "__main__":
    unittest.main()
