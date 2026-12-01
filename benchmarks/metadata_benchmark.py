"""Reproducible, resumable metadata comparison on a frozen cutout manifest."""

import argparse
from contextlib import contextmanager
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import statistics
import time
import unicodedata

from benchmarks.benchmark import write_json
from sls.inference.local.metadata_models import MODELS, FLORENCE_PROMPT, MetadataModel
from sls.inference.vision import PROMPT, prepare_image
from benchmarks.metadata_dataset import validate_annotations


FIELDS = ("category", "colors", "brand", "size", "patterns", "prints")


def sha256(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def unique_garments(manifest):
    groups = {}
    for record in manifest["garments"]:
        previous = groups.get(record["group_id"])
        if previous is not None and previous["split"] != record["split"]:
            raise ValueError("Garment appears in multiple splits")
        if previous is None or record["provenance"]["dataset"] == "owner-offline":
            groups[record["group_id"]] = record
    return sorted(groups.values(), key=lambda record: record["id"])


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def edit_distance(left, right):
    row = list(range(len(right) + 1))
    for i, first in enumerate(left, 1):
        following = [i]
        for j, second in enumerate(right, 1):
            following.append(min(following[-1] + 1, row[j] + 1, row[j - 1] + (first != second)))
        row = following
    return row[-1]


def score(records, results):
    by_id = {result["id"]: result for result in results}
    metrics = {}
    for field in FIELDS:
        count = covered = correct = tp = fp = fn = 0
        for record in records:
            expected = record["annotations"][field]
            if expected is None:
                continue
            count += 1
            actual = by_id.get(record["id"], {}).get("prediction", {}).get(field)
            valid = isinstance(actual, str) if isinstance(expected, str) else (
                isinstance(actual, list) and all(isinstance(item, str) for item in actual))
            covered += valid
            if isinstance(expected, str):
                correct += valid and normalize(actual) == normalize(expected)
                continue
            target = {normalize(item) for item in expected}
            predicted = {normalize(item) for item in actual} if valid else set()
            correct += valid and target == predicted
            tp += len(target & predicted)
            fp += len(predicted - target)
            fn += len(target - predicted)
        metrics[field] = dict(n=count, covered=covered, exact=correct,
                              accuracy=correct / count if count else None)
        if field in ("colors", "size", "patterns", "prints"):
            metrics[field].update(tp=tp, fp=fp, fn=fn,
                                  precision=tp / (tp + fp) if tp + fp else None,
                                  recall=tp / (tp + fn) if tp + fn else None,
                                  f1=2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None)
    distance = characters = evidence_count = 0
    for record in records:
        # Owner annotations provide a verbatim size-label reference. Legacy replay
        # evidence mixes brand and size in prose, so it has no comparable CER target.
        expected = record.get("ocr_evidence") if record.get("provenance", {}).get("dataset") == "owner-offline" else None
        if expected:
            actual = by_id.get(record["id"], {}).get("prediction", {}).get("ocr_text")
            actual = actual if isinstance(actual, str) else ""
            expected, actual = normalize(expected), normalize(actual)
            distance += edit_distance(expected, actual)
            characters += len(expected)
            evidence_count += 1
    metrics["ocr"] = dict(n=evidence_count, characters=characters, edits=distance,
                          cer=distance / characters if characters else None)
    selected = [by_id[record["id"]] for record in records if record["id"] in by_id]
    times = sorted(result["seconds"] for result in selected if "seconds" in result)
    metrics["runtime"] = dict(completed=len(selected), failures=sum("error" in result for result in selected),
                              median_seconds=statistics.median(times) if times else None,
                              p95_seconds=times[max(0, math.ceil(len(times) * .95) - 1)] if times else None)
    return metrics


@contextmanager
def run_lock(directory):
    """OS-owned lock releases automatically when an interrupted worker exits."""
    with (directory / "run.lock").open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def run(args):
    dataset = args.manifest.resolve().parent
    args.output = args.output.resolve()
    if args.output.is_relative_to(dataset) or dataset.is_relative_to(args.output):
        raise ValueError("Choose a run directory separate from the dataset")
    args.output.mkdir(parents=True, exist_ok=True)
    with run_lock(args.output):
        return run_worker(args)


def run_worker(args):
    import torch

    manifest_path = args.manifest.resolve()
    if args.limit is not None and args.limit < 1:
        raise ValueError("Limit must be positive")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = unique_garments(manifest)
    records = [record for record in records if args.split == "all" or record["split"] == args.split]
    if args.limit:
        records = records[:args.limit]
    directory = args.models / MODELS[args.candidate][0]
    config = dict(candidate=args.candidate, manifest_sha256=sha256(manifest_path),
                  revision=MODELS[args.candidate][1],
                  model_files={path.name: sha256(path) for path in sorted(directory.iterdir())
                               if path.suffix in (".safetensors", ".json", ".txt", ".model")},
                  prompt=PROMPT, florence_prompt=FLORENCE_PROMPT, max_new_tokens=384,
                  image_preparation="alpha bounds crop, white composite, aspect-preserving 1024px Lanczos",
                  decoding="greedy Qwen / Florence 3 beams, 256 tokens", seed=25,
                  code_sha256={path.name: sha256(path) for path in (
                      Path(__file__).resolve().parents[1] / "sls" / "inference" / "local" / "metadata_models.py",
                      Path(__file__).with_name("metadata_benchmark.py"),
                      Path(__file__).resolve().parents[1] / "sls" / "inference" / "vision.py",
                      Path(__file__).resolve().parents[1] / "sls" / "inference" / "local" / "metadata_florence.py",
                  )},
                  dependencies={name: importlib.metadata.version(name) for name in
                                ("torch", "transformers", "accelerate", "bitsandbytes", "Pillow")},
                  platform=platform.platform(), gpu=torch.cuda.get_device_name(),
                  records=[record["id"] for record in records])
    args.output.mkdir(parents=True, exist_ok=True)
    config_path = args.output / "config.json"
    if config_path.exists() and json.loads(config_path.read_text(encoding="utf-8")) != config:
        raise ValueError("Run configuration changed. Choose a new output directory.")
    write_json(config_path, config)
    results_path = args.output / "predictions.jsonl"
    results = []
    if results_path.exists():
        # A crash may leave a partial final line. Only that line can be discarded.
        lines = results_path.read_bytes().splitlines(keepends=True)
        for index, line in enumerate(lines):
            try:
                results.append(json.loads(line))
            except (json.JSONDecodeError, UnicodeDecodeError):
                if index != len(lines) - 1 or line.endswith(b"\n"):
                    raise
        with results_path.open("w", encoding="utf-8") as stream:
            for result in results:
                stream.write(json.dumps(result, ensure_ascii=False) + "\n")
    completed = {result["id"] for result in results}
    pending = [record for record in records if record["id"] not in completed]
    if pending:
        torch.manual_seed(25)
        started = time.perf_counter()
        try:
            model = MetadataModel(args.candidate, args.models, manifest["size_options"])
        except Exception as error:
            write_json(args.output / "load-error.json", dict(error=f"{type(error).__name__}: {error}"))
            raise
        torch.cuda.synchronize()
        write_json(args.output / "load.json", dict(seconds=time.perf_counter() - started,
                   allocated_bytes=torch.cuda.memory_allocated()))
        for record in pending:
            started = time.perf_counter()
            result = dict(id=record["id"], split=record["split"], positions=list(record["views"]))
            torch.cuda.reset_peak_memory_stats()
            try:
                views = []
                for position, view in record["views"].items():
                    path = (manifest_path.parent / view["cutout"]).resolve()
                    if not path.is_relative_to(manifest_path.parent) or sha256(path) != view["cutout_sha256"]:
                        raise ValueError("Cutout missing, changed or outside dataset")
                    views.append((position, prepare_image(path)))
                result["preparation_seconds"] = time.perf_counter() - started
                prediction, raw = model.predict(views)
                result.update(prediction=prediction, raw=raw, uncertainty=None)
                try:
                    validate_annotations({field: prediction.get(field) for field in FIELDS}, manifest["size_options"])
                    if not isinstance(prediction.get("ocr_text"), str):
                        raise ValueError("ocr_text must be a string")
                    result["schema_error"] = None
                except ValueError as error:
                    result["schema_error"] = str(error)
                torch.cuda.synchronize()
            except Exception as error:
                result["error"] = f"{type(error).__name__}: {error}"
                if hasattr(error, "raw"):
                    result["raw"] = error.raw
                torch.cuda.empty_cache()
            result.update(seconds=time.perf_counter() - started,
                          peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                          peak_reserved_bytes=torch.cuda.max_memory_reserved())
            with results_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(result, ensure_ascii=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            results.append(result)
            print(f"{args.candidate} {len(results)}/{len(records)} {record['id']} {result['seconds']:.1f}s {result.get('error', 'ok')}", flush=True)
    groups = {"all": records}
    for split in ("tuning", "held-out"):
        groups[split] = [record for record in records if record["split"] == split]
        for kind in ("local", "public"):
            groups[f"{split}-{kind}"] = [record for record in records
                                         if record["split"] == split and record["provenance"]["kind"] == kind]
    groups["readable-label"] = [record for record in records if record.get("ocr_evidence")]
    write_json(args.output / "scores.json", {name: score(group, results) for name, group in groups.items()})
    corrections = []
    by_id = {result["id"]: result for result in results}
    for record in records:
        prediction = by_id.get(record["id"], {}).get("prediction", {})
        differences = {}
        for field, target in record["annotations"].items():
            if target is None:
                continue
            actual = prediction.get(field)
            field_score = score([record], [{"id": record["id"], "prediction": prediction}])[field]
            if field_score["exact"] == 0:
                differences[field] = dict(expected=target, predicted=actual)
        corrections.append(dict(id=record["id"], split=record["split"],
                                kind=record["provenance"]["kind"], differences=differences))
    write_json(args.output / "corrections.json", corrections)
    return int(any("error" in result for result in results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--models", type=Path, default=Path("data/metadata-models"))
    parser.add_argument("--candidate", choices=MODELS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--split", choices=("tuning", "held-out", "all"), default="tuning")
    parser.add_argument("--limit", type=int)
    raise SystemExit(run(parser.parse_args()))
