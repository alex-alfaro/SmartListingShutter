"""Build an offline, anonymous review of an existing mask comparison."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random
import re
import shutil

from PIL import Image

from benchmarks.benchmark import write_json
from benchmarks.compare_models import CANDIDATES


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def contained(root, relative):
    path = (root / relative).resolve()
    if Path(relative).is_absolute() or not path.is_relative_to(root.resolve()):
        raise ValueError("Asset path escapes its directory.")
    return path


def build_review(comparison, output, seed=20):
    comparison, output = Path(comparison).resolve(), Path(output).resolve()
    indexes = [read_json(comparison / name / "index.json") for name in CANDIDATES
               if (comparison / name / "index.json").exists()]
    if not indexes:
        raise ValueError("At least one candidate index is required.")
    index = indexes[0]
    identifiers = [entry["id"] for entry in index["images"]]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Duplicate index identifiers.")
    if any(other != index for other in indexes[1:]):
        raise ValueError("Candidate indexes must match exactly.")
    manifest = Path(index["manifest"])
    if hashlib.sha256(manifest.read_bytes()).hexdigest() != index["manifest_sha256"]:
        raise ValueError("Manifest changed since inference.")
    if output.is_relative_to(manifest.parent) or output.is_relative_to(comparison):
        raise ValueError("Choose a new output directory outside the dataset and comparison.")
    names = list(CANDIDATES)
    random.Random(seed).shuffle(names)
    aliases = dict(zip("ABC", names))
    results, provenance = {}, {}
    for alias, name in aliases.items():
        directory = comparison / name
        result_path = directory / "results.jsonl"
        result_bytes = result_path.read_bytes() if result_path.exists() else b""
        rows = [json.loads(line) for line in result_bytes.decode("utf-8").splitlines()]
        results[alias] = {row["id"]: row for row in rows}
        if len(results[alias]) != len(rows):
            raise ValueError("Duplicate result identifiers.")
        run_path = directory / "run.json"
        run = read_json(run_path) if run_path.exists() else {"error": "Worker run record unavailable."}
        provenance[alias] = dict(candidate=name, run=run,
                                 results_sha256=hashlib.sha256(result_bytes).hexdigest())
    output.mkdir(parents=True, exist_ok=False)
    assets = output / "assets"
    assets.mkdir()
    entries = []
    for entry in index["images"]:
        identifier = entry["id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", identifier):
            raise ValueError("Invalid image identifier.")
        row = dict(entry, candidates={})
        source = None
        try:
            raw = contained(manifest.parent, entry["image"]).read_bytes()
            row["source_sha256"] = hashlib.sha256(raw).hexdigest()
            with Image.open(io.BytesIO(raw)) as image:
                source = image.convert("RGB")
            row["source"] = f"assets/{identifier}.png"
            source.save(output / row["source"])
        except (OSError, ValueError) as error:
            row["source_error"] = str(error)
        for alias, name in aliases.items():
            result = results[alias].get(identifier)
            preview = dict(status="failed")
            try:
                if source is None:
                    raise ValueError("Source unavailable.")
                if result is None:
                    raise ValueError("No result recorded.")
                if result["status"] != "ok":
                    raise ValueError(result.get("error", "Inference failed."))
                if result["source_sha256"] != row["source_sha256"]:
                    raise ValueError("Source checksum changed since inference.")
                mask_path = contained(comparison / name, result["mask"])
                mask_bytes = mask_path.read_bytes()
                provenance[alias].setdefault("mask_sha256", {})[identifier] = hashlib.sha256(mask_bytes).hexdigest()
                with Image.open(io.BytesIO(mask_bytes)) as mask:
                    if mask.mode != "L" or mask.size != source.size or mask.getbbox() is None:
                        raise ValueError("Mask must be nonempty, grayscale and source-aligned.")
                    preview.update(mask=f"assets/{identifier}-{alias}-mask.png",
                                   cutout=f"assets/{identifier}-{alias}-cutout.png")
                    mask.save(output / preview["mask"])
                    cutout = source.copy()
                    cutout.putalpha(mask)
                    cutout.save(output / preview["cutout"])
                preview["status"] = "ok"
            except (OSError, ValueError, KeyError) as error:
                # Keep detailed diagnostics separate from the blinded sheet.
                preview["error"] = "Preview unavailable. Marked as a technical failure."
                provenance[alias].setdefault("failures", {})[identifier] = str(error)
            row["candidates"][alias] = preview
        entries.append(row)
    provenance.update(index=index, comparison=str(comparison), alias_seed=seed)
    environment = comparison / "environment.json"
    if environment.exists():
        provenance["environment"] = read_json(environment)
    review_id = hashlib.sha256(json.dumps(provenance, sort_keys=True).encode()).hexdigest()
    data = dict(schema_version=1, review_id=review_id, entries=entries, aliases=list(aliases))
    write_json(output / "identity-key.json", provenance)
    web = Path(__file__).resolve().parents[1] / "sls" / "web"
    template = (web / "mask_review.html").read_text(encoding="utf-8")
    encoded = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    (output / "index.html").write_text(template.replace("REVIEW_DATA", encoded), encoding="utf-8")
    shutil.copyfile(web / "mask_review.js", output / "mask_review.js")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20)
    args = parser.parse_args()
    try:
        data = build_review(args.comparison, args.output, args.seed)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"Review setup failed: {error}\n")
    print(f"Prepared {len(data['entries'])} views at {args.output / 'index.html'}")


if __name__ == "__main__":
    main()
