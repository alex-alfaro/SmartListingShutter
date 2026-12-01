import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from benchmarks.benchmark import index_manifest, run, synthetic_mask
from sls.workflow import POSITIONS


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.dataset = self.root / "dataset"
        self.dataset.mkdir()
        self.manifest = self.dataset / "ground_truth.json"
        self.output = self.root / "run"
        self.records = {}
        for number in range(5):
            images = {}
            for position in POSITIONS:
                name = f"{number}-{position}.png"
                Image.new("RGB", (12, 8), "red").save(self.dataset / name)
                images[position] = name
            self.records[f"clip {number}.mov"] = dict(
                images=images, timestamps_seconds=dict.fromkeys(POSITIONS, 1.5),
                metadata={"shape": "secret truth"},
            )
        self.save_manifest()

    def save_manifest(self):
        self.manifest.write_text(json.dumps(self.records), encoding="utf-8")

    def results(self):
        return [json.loads(line) for line in (self.output / "results.jsonl").read_text().splitlines()]

    def test_split_reproducible_and_grouped(self):
        first = index_manifest(self.manifest, 18, 0.8)
        self.records = dict(reversed(list(self.records.items())))
        self.save_manifest()
        self.assertEqual(first["images"], index_manifest(self.manifest, 18, 0.8)["images"])
        for name in self.records:
            self.assertEqual(1, len({row["split"] for row in first["images"] if row["recording"] == name}))
        self.assertEqual(3, sum(row["split"] == "held-out" for row in first["images"]))

    def test_complete_run_preserves_sources_and_limits_adapter_input(self):
        (self.dataset / "unreferenced.png").write_bytes(b"ignored")
        before = {path.name: path.read_bytes() for path in self.dataset.iterdir()}
        calls = []

        def adapter(image, position):
            calls.append(position)
            self.assertEqual("RGB", image.mode)
            self.assertEqual({}, image.info)
            return synthetic_mask(image, position)

        with patch("benchmarks.benchmark.load_adapter", return_value=adapter):
            summary = run(self.manifest, self.output, {"one": "test:one", "two": "test:two"})
        self.assertEqual(30, summary["succeeded"])
        self.assertEqual(30, len(calls))
        self.assertEqual(before, {path.name: path.read_bytes() for path in self.dataset.iterdir()})
        for result in self.results():
            with Image.open(self.output / result["mask"]) as mask:
                self.assertEqual("L", mask.mode)
                self.assertEqual((12, 8), mask.size)
        with self.assertRaises(FileExistsError):
            run(self.manifest, self.output, {"one": "benchmarks.benchmark:synthetic_mask"})

    def test_explicit_failures_continue(self):
        (self.dataset / "0-front.png").unlink()
        summary = run(self.manifest, self.output, {
            "missing": "nonexistent_benchmark_module:predict", "working": "benchmark:synthetic_mask",
        })
        self.assertEqual(16, summary["failed"])
        self.assertEqual(14, summary["succeeded"])
        self.assertEqual(30, len(self.results()))
        self.assertTrue(all("error" in row for row in self.results() if row["status"] == "failed"))

    def test_invalid_masks_are_failures(self):
        for mask in (None, Image.new("RGB", (12, 8)), Image.new("L", (3, 3)), Image.new("L", (12, 8))):
            with self.subTest(mask=mask), tempfile.TemporaryDirectory(dir=self.root) as folder:
                with patch("benchmarks.benchmark.load_adapter", return_value=lambda image, position: mask):
                    summary = run(self.manifest, Path(folder) / "run", {"bad": "test:bad"})
                self.assertEqual(15, summary["failed"])

    def test_paths_and_invalid_manifest_fail_before_output(self):
        for candidates in ({"A": "test:a", "a": "test:b"}, {"CON": "test:a"}):
            with self.assertRaises(ValueError):
                run(self.manifest, self.output, candidates)
            self.assertFalse(self.output.exists())
        with self.assertRaises(ValueError):
            run(self.manifest, self.dataset / "run", {"one": "benchmarks.benchmark:synthetic_mask"})
        self.records["clip 0.mov"]["images"]["front"] = "../outside.png"
        self.save_manifest()
        with self.assertRaises(ValueError):
            run(self.manifest, self.output, {"one": "benchmarks.benchmark:synthetic_mask"})
        self.assertFalse(self.output.exists())

    def test_interrupted_run_retains_progress(self):
        calls = 0

        def interrupted(image, position):
            nonlocal calls
            calls += 1
            if calls > 1:
                raise KeyboardInterrupt()
            return synthetic_mask(image, position)

        with patch("benchmarks.benchmark.load_adapter", return_value=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                run(self.manifest, self.output, {"interrupted": "test:predict"})
        self.assertEqual("running", json.loads((self.output / "run.json").read_text())["status"])
        self.assertEqual(1, len(self.results()))

    def test_preparation_failure_and_smoke_selection(self):
        class Unavailable:
            def prepare(self):
                raise RuntimeError("No CUDA provider")

            def __call__(self, image, position):
                raise AssertionError("Failed preparation must prevent inference")

        with patch("benchmarks.benchmark.load_adapter", return_value=Unavailable()):
            summary = run(self.manifest, self.output, {"gpu": "test:gpu"}, split="tuning", limit=3)
        self.assertEqual(3, summary["failed"])
        self.assertIn("No CUDA provider", summary["models"]["gpu"]["error"])
        self.assertTrue(all(row["split"] == "tuning" for row in self.results()))
        self.assertTrue(all("inference_seconds" not in row for row in self.results()))


if __name__ == "__main__":
    unittest.main()
