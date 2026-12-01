"""Import owner-provided item folders using explicit, hash-bound review mappings."""

import argparse
import json
from pathlib import Path

from benchmarks.benchmark import write_json
from benchmarks.metadata_dataset import FIELDS, digest, selection_root, validate_selection
from sls.workflow import SIZES


def import_dataset(root, review_path, output, seed_selection=None):
    root = Path(root).resolve()
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("Choose a new selection filename.")
    base = selection_root(output)
    if not root.is_relative_to(base):
        raise ValueError("Write the selection above the dataset directory.")
    review = json.loads(Path(review_path).read_text(encoding="utf-8"))
    folders = {p.name: p for p in root.iterdir() if p.is_dir()}
    if set(folders) != set(review):
        raise ValueError("Review mappings must cover exactly the dataset's item folders.")
    selection = {"schema_version": 1, "seed": 24, "size_options": list(SIZES), "garments": []}
    if seed_selection:
        selection = json.loads(Path(seed_selection).read_text(encoding="utf-8"))
        seed_root = selection_root(seed_selection)
        for record in selection["garments"]:
            for view in record["views"].values():
                for key in ("source", "mask"):
                    if key in view:
                        view[key] = (seed_root / view[key]).resolve().relative_to(base).as_posix()
    for name, folder in sorted(folders.items()):
        mapping = review[name]
        annotation_path = folder / "annotations.json"
        annotation_hash = digest(annotation_path)
        if annotation_hash != mapping["annotations_sha256"]:
            raise ValueError(f"Review annotations again after changes: {name}")
        text = annotation_path.read_text(encoding="utf-8-sig").strip()
        source = json.loads(text).get("garment") if text else {}
        if not isinstance(source, dict) or (text and not source):
            raise ValueError(f"Expected a nonempty garment object: {name}")
        annotations = dict.fromkeys(FIELDS)
        evidence = None
        if source:
            label = source.get("size", {}).get("label")
            annotations.update(mapping["annotations"])
            annotations["size"] = [label.strip()] if label else ["unknown"]
            annotations["brand"] = source.get("brand") or "unknown"
            evidence = label
        elif any(value is not None for value in mapping["annotations"].values()):
            raise ValueError(f"Empty source annotations must remain unscored: {name}")
        for size in annotations["size"] or []:
            if size != "unknown" and size not in selection["size_options"]:
                selection["size_options"].append(size)
        photos = {p.name for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".jpeg")}
        if (len(photos) != len(mapping["views"])
                or photos != {v["filename"] for v in mapping["views"].values()}):
            raise ValueError(f"Every JPEG must have one explicit reviewed view assignment: {name}")
        views = {}
        for position, view in mapping["views"].items():
            path = (folder / view["filename"]).resolve()
            if path.parent != folder or digest(path) != view["sha256"]:
                raise ValueError(f"Review changed image again: {name}/{view['filename']}")
            views[position] = {"source": path.relative_to(base).as_posix(),
                               "source_sha256": view["sha256"]}
        selection["garments"].append(dict(
            id="offline-" + name, group_id=mapping.get("group_id", "offline/" + name),
            single_garment=True, reviewer="Codex visual view assignment; owner-provided annotations",
            review_notes=mapping["notes"], annotations=annotations, ocr_evidence=evidence, views=views,
            provenance=dict(kind="local", dataset="owner-offline", version="2026-11-19",
                            source=name, use_terms="Owner-provided images for local evaluation",
                            annotations_sha256=annotation_hash,
                            annotations_source=annotation_path.relative_to(base).as_posix(),
                            review_sha256=digest(Path(review_path))),
        ))
    validate_selection(selection, base)
    write_json(output, selection)
    return selection


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-selection", type=Path)
    args = parser.parse_args()
    try:
        result = import_dataset(args.root, args.review, args.output, args.seed_selection)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(2, f"Offline import failed: {error}\n")
    print(f"Imported {len(result['garments'])} garment records")
