"""Run manifest-defined stills through local image/position mask adapters."""
import argparse
import hashlib
import importlib
import io
import json
import math
from pathlib import Path, PureWindowsPath
import random
import re
import time

from PIL import Image, ImageDraw

from sls.workflow import POSITIONS


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def index_manifest(manifest, seed, tuning_fraction):
    raw = manifest.read_bytes()
    records = json.loads(raw)
    if not isinstance(records, dict) or len(records) < 2:
        raise ValueError("The manifest must contain at least two recordings for the split.")
    names = sorted(records)
    shuffled = names.copy()
    random.Random(seed).shuffle(shuffled)
    count = max(1, min(len(names) - 1, round(len(names) * tuning_fraction)))
    tuning = set(shuffled[:count])
    entries = []
    for number, name in enumerate(names):
        record = records[name]
        for position in POSITIONS:
            relative = record["images"][position]
            timestamp = record["timestamps_seconds"][position]
            if (isinstance(timestamp, bool) or not isinstance(timestamp, (int, float))
                    or not math.isfinite(timestamp) or timestamp < 0):
                raise ValueError(f"Invalid timestamp for {name} / {position}.")
            path = (manifest.parent / relative).resolve()
            if Path(relative).is_absolute() or not path.is_relative_to(manifest.parent):
                raise ValueError(f"Image path escapes the dataset: {relative}")
            entries.append(dict(
                id=f"{number:04d}-{position}", recording=name, position=position,
                timestamp_seconds=timestamp, image=relative,
                split="tuning" if name in tuning else "held-out",
            ))
    return dict(manifest=str(manifest), manifest_sha256=hashlib.sha256(raw).hexdigest(),
                seed=seed, tuning_fraction=tuning_fraction, images=entries)


def synthetic_mask(image, position):
    """Diagnostic rectangle for exercising the runner, with no garment inference."""
    mask = Image.new("L", image.size)
    ImageDraw.Draw(mask).rectangle(
        (image.width // 4, image.height // 4, image.width * 3 // 4, image.height * 3 // 4),
        fill=255,
    )
    return mask


def load_adapter(specification):
    module, name = specification.split(":", 1)
    # Historical run configurations use the original top-level adapter names.
    module = {"benchmark": "benchmarks.benchmark", "benchmark_models": "sls.inference.local.benchmark_models",
              "sls.benchmark_models": "sls.inference.local.benchmark_models"}.get(module, module)
    adapter = getattr(importlib.import_module(module), name)
    if not callable(adapter):
        raise ValueError("Adapter must be callable.")
    return adapter


def run(manifest, output, candidates, seed=18, tuning_fraction=0.8, split=None, limit=None):
    manifest = Path(manifest).resolve()
    output = Path(output).resolve()
    if not 0 < tuning_fraction < 1:
        raise ValueError("Tuning fraction must be between zero and one.")
    if output.is_relative_to(manifest.parent) or manifest.parent.is_relative_to(output):
        raise ValueError("Choose an output directory separate from the dataset.")
    if not candidates or any(not re.fullmatch(r"[A-Za-z0-9_-]+", name) for name in candidates):
        raise ValueError("Candidate names must contain letters, digits, underscores or hyphens.")
    if len({name.casefold() for name in candidates}) != len(candidates):
        raise ValueError("Candidate names must be unique ignoring case on Windows.")
    if any(PureWindowsPath(name).is_reserved() for name in candidates):
        raise ValueError("Candidate names must avoid Windows reserved filenames.")
    index = index_manifest(manifest, seed, tuning_fraction)
    entries = [entry for entry in index["images"] if split is None or entry["split"] == split]
    if limit is not None:
        if limit < 1:
            raise ValueError("Limit must be positive.")
        entries = entries[:limit]
    if not entries:
        raise ValueError("No images selected.")
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "index.json", index)
    summary = dict(status="running", candidates=candidates, expected=len(entries) * len(candidates),
                   succeeded=0, failed=0, split=split, limit=limit, models={})
    write_json(output / "run.json", summary)
    # Flush each result so an interrupted run retains the completed pairs.
    with (output / "results.jsonl").open("x", encoding="utf-8") as results:
        for candidate, specification in candidates.items():
            directory = output / candidate
            directory.mkdir()
            adapter = None
            load_error = None
            load_started = time.perf_counter()
            try:
                adapter = load_adapter(specification)
                if hasattr(adapter, "prepare"):
                    adapter.prepare()
            except Exception as error:
                load_error = f"{type(error).__name__}: {error}"
            summary["models"][candidate] = dict(
                preparation_seconds=time.perf_counter() - load_started,
                configuration=getattr(adapter, "metadata", {}), error=load_error,
            )
            write_json(output / "run.json", summary)
            for entry in entries:
                result = dict(entry, candidate=candidate, status="failed")
                started = time.perf_counter()
                try:
                    if load_error:
                        raise RuntimeError(load_error)
                    raw = (manifest.parent / entry["image"]).read_bytes()
                    result["source_sha256"] = hashlib.sha256(raw).hexdigest()
                    with Image.open(io.BytesIO(raw)) as source:
                        if source.format != "PNG":
                            raise ValueError("Source must be PNG.")
                        frame = source.convert("RGB")
                        frame.info.clear()
                    size = frame.size
                    result["size"] = list(size)
                    # Only pixels and position cross the inference boundary.
                    inference_started = time.perf_counter()
                    try:
                        mask = adapter(frame, entry["position"])
                    finally:
                        result["inference_seconds"] = time.perf_counter() - inference_started
                    if not isinstance(mask, Image.Image) or mask.mode != "L" or mask.size != size:
                        raise ValueError("Adapter must return an L-mode mask aligned to the source dimensions.")
                    if mask.getbbox() is None:
                        raise ValueError("Mask contains no foreground.")
                    destination = directory / (entry["id"] + ".png")
                    temporary = destination.with_suffix(".tmp")
                    mask.save(temporary, format="PNG")
                    temporary.replace(destination)
                    result.update(status="ok", mask=destination.relative_to(output).as_posix())
                    summary["succeeded"] += 1
                except Exception as error:
                    result["error"] = f"{type(error).__name__}: {error}"
                    summary["failed"] += 1
                result["elapsed_seconds"] = time.perf_counter() - started
                results.write(json.dumps(result, ensure_ascii=False) + "\n")
                results.flush()
            del adapter
    summary["status"] = "complete"
    write_json(output / "run.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="New directory outside the dataset")
    parser.add_argument("--candidate", action="append", required=True, metavar="NAME=MODULE:CALLABLE")
    parser.add_argument("--seed", type=int, default=18)
    parser.add_argument("--tuning-fraction", type=float, default=0.8)
    parser.add_argument("--split", choices=["tuning", "held-out"])
    parser.add_argument("--limit", type=int, help="Limit selected frames for a smoke test")
    args = parser.parse_args()
    candidates = {}
    for value in args.candidate:
        name, separator, specification = value.partition("=")
        if not separator or not specification or name in candidates:
            parser.error("Supply unique candidates as NAME=MODULE:CALLABLE.")
        candidates[name] = specification
    try:
        summary = run(args.manifest, args.output, candidates, args.seed, args.tuning_fraction, args.split, args.limit)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"Benchmark setup failed: {error}\n")
    print(json.dumps(summary, indent=2))
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
