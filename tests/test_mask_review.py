import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from benchmarks.benchmark import run
from benchmarks.compare_models import CANDIDATES
from benchmarks.review_masks import build_review


class MaskReviewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        dataset = self.root / "dataset"
        dataset.mkdir()
        Image.new("RGB", (12, 8), "red").save(dataset / "source.png")
        self.manifest = dataset / "truth.json"
        self.manifest.write_text(json.dumps({name: dict(
            images=dict.fromkeys(("front", "label", "back"), "source.png"),
            timestamps_seconds=dict.fromkeys(("front", "label", "back"), 1.0),
        ) for name in ("one.mov", "two</script>.mov")}), encoding="utf-8")
        self.comparison = self.root / "comparison"
        for candidate in CANDIDATES:
            run(self.manifest, self.comparison / candidate, {candidate: "benchmarks.benchmark:synthetic_mask"})
        self.output = self.root / "review"

    def test_native_assets_and_blinded_sheet(self):
        data = build_review(self.comparison, self.output)
        self.assertEqual(6, len(data["entries"]))
        html = (self.output / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("two</script>", html)
        for candidate in CANDIDATES:
            self.assertNotIn(candidate, html)
        for entry in data["entries"]:
            for preview in entry["candidates"].values():
                self.assertEqual("ok", preview["status"])
                with Image.open(self.output / preview["cutout"]) as image:
                    self.assertEqual((12, 8), image.size)
                    self.assertEqual("RGBA", image.mode)
                    self.assertEqual(0, image.getpixel((0, 0))[3])
        with self.assertRaises(FileExistsError):
            build_review(self.comparison, self.output)

    def test_missing_result_and_bad_mask_remain_visible(self):
        candidate = CANDIDATES[0]
        results = self.comparison / candidate / "results.jsonl"
        rows = results.read_text().splitlines()
        results.write_text("\n".join(rows[1:]) + "\n")
        mask = self.comparison / candidate / candidate / "0000-label.png"
        Image.new("L", (2, 2), 255).save(mask)
        data = build_review(self.comparison, self.output)
        failed = [preview for entry in data["entries"] for preview in entry["candidates"].values() if preview["status"] == "failed"]
        self.assertEqual(2, len(failed))

    def test_changed_source_fails_all_affected_pairs(self):
        Image.new("RGB", (12, 8), "blue").save(self.manifest.parent / "source.png")
        data = build_review(self.comparison, self.output)
        self.assertTrue(all(preview["status"] == "failed" for entry in data["entries"] for preview in entry["candidates"].values()))

    def test_missing_worker_is_shown_as_failed_for_every_view(self):
        for filename in ("index.json", "run.json", "results.jsonl"):
            (self.comparison / CANDIDATES[0] / filename).unlink()
        data = build_review(self.comparison, self.output)
        failures = [preview for entry in data["entries"] for preview in entry["candidates"].values()
                    if preview["status"] == "failed"]
        self.assertEqual(6, len(failures))

    def test_mismatched_indexes_rejected_before_writing(self):
        path = self.comparison / CANDIDATES[0] / "index.json"
        index = json.loads(path.read_text())
        index["seed"] = 99
        path.write_text(json.dumps(index))
        with self.assertRaisesRegex(ValueError, "indexes"):
            build_review(self.comparison, self.output)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
