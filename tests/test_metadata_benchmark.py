import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from benchmarks.metadata_benchmark import edit_distance, run, run_lock, score, unique_garments
from sls.inference.vision import ModelOutputError, parse_json, prepare_image


class MetadataBenchmarkTests(unittest.TestCase):
    def record(self, **annotations):
        values = dict(category="top", colors=["blue"], brand="unknown", size=["unknown"], patterns=[], prints=[])
        values.update(annotations)
        return dict(id="one", annotations=values, ocr_evidence=None, provenance={"dataset": "owner-offline"})

    def test_scoring_preserves_empty_absence_and_missing_coverage(self):
        record = self.record()
        scores = score([record], [{"id": "one", "prediction": record["annotations"]}])
        self.assertEqual(scores["patterns"]["accuracy"], 1)
        missing = score([record], [{"id": "one", "error": "failed"}])
        self.assertEqual(missing["patterns"]["accuracy"], 0)
        self.assertEqual(missing["colors"]["fn"], 1)
        self.assertEqual(missing["runtime"]["failures"], 1)

    def test_set_counts_and_unscored_fields(self):
        record = self.record(prints=["Paw Patrol", "Chase"], brand=None)
        prediction = dict(record["annotations"], prints=["Paw Patrol", "Skye"])
        scores = score([record], [{"id": "one", "prediction": prediction}])
        self.assertEqual(scores["prints"]["f1"], .5)
        self.assertEqual(scores["prints"]["fp"], 1)
        self.assertEqual(scores["brand"]["n"], 0)

    def test_ocr_and_normalization(self):
        record = self.record(brand="H&M")
        record["ocr_evidence"] = "H&M; 92"
        prediction = dict(record["annotations"], brand="h&m", ocr_text="h&m; 98")
        scores = score([record], [{"id": "one", "prediction": prediction}])
        self.assertEqual(scores["brand"]["exact"], 1)
        self.assertEqual(scores["ocr"]["edits"], 1)
        self.assertEqual(edit_distance("", "abc"), 3)

    def test_group_deduplication_and_split_leakage(self):
        original = dict(id="a", group_id="same", split="tuning", provenance={"dataset": "replay"})
        owner = dict(original, id="b", provenance={"dataset": "owner-offline"})
        self.assertEqual(unique_garments({"garments": [original, owner]}), [owner])
        with self.assertRaises(ValueError):
            unique_garments({"garments": [original, dict(owner, split="held-out")]})

    def test_json_output_and_failures(self):
        self.assertEqual(parse_json('```json\n{"colors": ["red"]}\n```'), {"colors": ["red"]})
        with self.assertRaises(ValueError):
            parse_json("no answer")
        with self.assertRaises(ModelOutputError) as context:
            parse_json('{"incomplete":')
        self.assertEqual(context.exception.raw, '{"incomplete":')

    def test_cutout_preparation_preserves_aspect_and_removes_metadata(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "source.png"
            source = Image.new("RGBA", (40, 30))
            source.paste((0, 0, 255, 128), (10, 10, 30, 20))
            source.save(path)
            prepared = prepare_image(path)
            self.assertEqual(prepared.size, (20, 10))
            self.assertEqual(prepared.mode, "RGB")
            self.assertEqual(prepared.getpixel((0, 0)), (127, 127, 255))
            self.assertEqual(prepared.info, {})

    def test_runner_failure_resume_and_changed_config(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            dataset = root / "dataset"
            dataset.mkdir()
            image = dataset / "image.png"
            Image.new("RGBA", (20, 20), "blue").save(image)
            image_hash = hashlib.sha256(image.read_bytes()).hexdigest()
            record = self.record()
            record.update(group_id="one", split="tuning", provenance={"dataset": "owner-offline", "kind": "local"},
                          views={"front": {"cutout": "image.png", "cutout_sha256": image_hash}})
            broken = dict(record, id="broken", group_id="broken",
                          views={"front": {"cutout": "missing.png", "cutout_sha256": image_hash}})
            manifest = dataset / "manifest.json"
            manifest.write_text(json.dumps(dict(garments=[record, broken], size_options=["92"])))
            model_root = root / "models"
            (model_root / "Qwen3-VL-4B-Instruct").mkdir(parents=True)
            args = argparse.Namespace(manifest=manifest, output=root / "run", models=model_root,
                                      candidate="qwen4b", split="tuning", limit=None)
            cuda = Mock()
            cuda.get_device_name.return_value = "fixture"
            cuda.memory_allocated.return_value = 0
            cuda.max_memory_allocated.return_value = 0
            cuda.max_memory_reserved.return_value = 0
            torch = SimpleNamespace(cuda=cuda, manual_seed=Mock())
            model = Mock()
            model.predict.return_value = (record["annotations"], "raw")
            with patch.dict("sys.modules", {"torch": torch}), patch(
                "benchmarks.metadata_benchmark.MetadataModel", return_value=model
            ) as factory, patch("benchmarks.metadata_benchmark.importlib.metadata.version", return_value="fixture"):
                self.assertEqual(run(args), 1)
                rows = [json.loads(line) for line in (args.output / "predictions.jsonl").read_text().splitlines()]
                self.assertEqual(len(rows), 2)
                self.assertIn("error", rows[0])
                self.assertEqual(rows[1]["prediction"], record["annotations"])
                views = model.predict.call_args.args[0]
                self.assertEqual(views[0][0], "front")
                self.assertIsInstance(views[0][1], Image.Image)
                with (args.output / "predictions.jsonl").open("ab") as stream:
                    stream.write(b'{"partial":')
                run(args)
                self.assertEqual(factory.call_count, 1)
                self.assertEqual(len((args.output / "predictions.jsonl").read_text().splitlines()), 2)
                args.limit = 1
                with self.assertRaises(ValueError):
                    run(args)

    def test_concurrent_run_is_rejected_and_lock_is_released(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with run_lock(root):
                with self.assertRaises(OSError):
                    with run_lock(root):
                        self.fail("Concurrent run acquired the lock")
            with run_lock(root):
                pass


if __name__ == "__main__":
    unittest.main()
