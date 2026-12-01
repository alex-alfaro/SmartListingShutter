"""Prepare versioned, reviewed garment cutouts for metadata benchmarking."""

import argparse
from collections import Counter
import hashlib
import html
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile

from PIL import Image, __version__ as pillow_version

from benchmarks.benchmark import write_json
from sls.inference import BIREFNET_SHA256, apply_mask, segment
from sls.workflow import CATEGORIES, SIZES


FIELDS = ("category", "colors", "brand", "size", "patterns", "prints")
CANDIDATES = (
    "Qwen/Qwen3-VL-4B-Instruct",
    "Qwen/Qwen3-VL-8B-Instruct (4-bit)",
    "anushreeberlia/fashion-florence",
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def nonempty(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def capture_position(view_id):
    """Allow repeated captures of a position while retaining the original three keys."""
    if not isinstance(view_id, str) or not re.fullmatch(r"(front|back|label)(-[2-9][0-9]*)?", view_id):
        raise ValueError("Views must be front, back, label or numbered repeats such as label-2.")
    return view_id.split("-")[0]


def validate_annotations(values, size_options):
    """Null is unreviewed/unscored. Empty reviewed lists mean observed absence."""
    if not isinstance(values, dict) or set(values) != set(FIELDS):
        raise ValueError("Annotations must contain exactly the six metadata fields.")
    for field, value in values.items():
        if value is None:
            continue
        if field in ("category", "brand"):
            if not nonempty(value):
                raise ValueError(f"{field} must be a nonempty string or null.")
        else:
            if not isinstance(value, list) or not all(nonempty(item) for item in value):
                raise ValueError(f"{field} must be a string list or null.")
            if len({item.casefold() for item in value}) != len(value):
                raise ValueError(f"{field} values must be unique ignoring case.")
    if values["category"] is not None and values["category"] not in CATEGORIES:
        raise ValueError("Category must use the shop taxonomy.")
    if values["colors"] is not None and not 1 <= len(values["colors"]) <= 2:
        raise ValueError("Colors require one or two values.")
    if values["patterns"] is not None and len(values["patterns"]) > 2:
        raise ValueError("Patterns allow at most two values.")
    sizes = values["size"]
    if sizes is not None and sizes != ["unknown"]:
        if not sizes or any(value not in size_options for value in sizes):
            raise ValueError("Size must match the options list or be ['unknown'].")


def selection_root(selection_path):
    directory = Path(selection_path).resolve().parent
    if directory == Path(__file__).with_name("manifests").resolve():
        return directory.parents[1]
    return directory


def checked_path(root, relative, expected_hash):
    if not isinstance(relative, str) or Path(relative).is_absolute():
        raise ValueError("Image paths must be relative to the selection file.")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Missing image or path outside the dataset: {relative}")
    if digest(path) != expected_hash:
        raise ValueError(f"Image hash changed: {relative}")
    return path


def validate_selection(selection, root, previous=None):
    if not isinstance(selection, dict) or selection.get("schema_version") != 1:
        raise ValueError("Unsupported selection schema version.")
    if type(selection.get("seed", 24)) is not int:
        raise ValueError("The split seed must be an integer.")
    options = selection.get("size_options", list(SIZES))
    if (not isinstance(options, list) or not options or not all(nonempty(x) for x in options)
            or len(set(options)) != len(options) or "unknown" in options):
        raise ValueError("Provide unique nonempty size options excluding the unknown sentinel.")
    records = selection.get("garments")
    if not isinstance(records, list) or not records:
        raise ValueError("Select at least one reviewed garment.")
    ids = set()
    hashes = {} if previous is None else dict(previous["pixel_groups"])
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Each garment record must be an object.")
        for field in ("id", "group_id", "reviewer", "review_notes"):
            if not nonempty(record.get(field)):
                raise ValueError(f"Missing garment {field}.")
        if record["id"].casefold() in ids:
            raise ValueError("Garment IDs must be unique ignoring case.")
        ids.add(record["id"].casefold())
        if record.get("single_garment") is not True:
            raise ValueError("Each selected image must be reviewed as exactly one garment.")
        provenance = record.get("provenance", {})
        if not isinstance(provenance, dict) or provenance.get("kind") not in ("local", "public"):
            raise ValueError("Source kind must be local or public.")
        for field in ("dataset", "version", "source", "use_terms"):
            if not nonempty(provenance.get(field)):
                raise ValueError(f"Missing provenance {field}.")
        validate_annotations(record.get("annotations"), options)
        evidence = record.get("ocr_evidence")
        if evidence is not None and not isinstance(evidence, str):
            raise ValueError("OCR evidence must be text or null.")
        views = record.get("views", {})
        if not isinstance(views, dict) or not views:
            raise ValueError("Provide front, label or back views.")
        for view_id, view in views.items():
            capture_position(view_id)
            if not isinstance(view, dict):
                raise ValueError("Each view must be an object.")
            source = checked_path(root, view["source"], view["source_sha256"])
            # Identical pixels must share a group even if file metadata differs.
            with Image.open(source) as image:
                if image.width * image.height > 4_000_000:
                    raise ValueError("Source exceeds the four-megapixel limit.")
                rgb = image.convert("RGB")
                fingerprint = hashlib.sha256(str(rgb.size).encode() + rgb.tobytes()).hexdigest()
            prior = hashes.setdefault(fingerprint, record["group_id"])
            if prior != record["group_id"]:
                raise ValueError("Duplicate source pixels must use the same group_id.")
            if "mask" in view:
                checked_path(root, view["mask"], view["mask_sha256"])
                if view.get("checkpoint_sha256") != BIREFNET_SHA256:
                    raise ValueError("Existing masks must identify the approved BiRefNet checkpoint.")
    return options, hashes


def assign_splits(records, seed, previous=None):
    """Hash whole garments for stable extension, retaining an explicitly frozen split."""
    splits = {} if previous is None else dict(previous["group_splits"])
    for record in records:
        group = record["group_id"]
        requested = record.get("split")
        if requested is not None and requested not in ("tuning", "held-out"):
            raise ValueError("Split must be tuning or held-out.")
        if group in splits and requested is not None and splits[group] != requested:
            raise ValueError("A garment cannot change its frozen split.")
        value = int(hashlib.sha256(f"{seed}:{group}".encode()).hexdigest()[:8], 16) / 2**32
        splits.setdefault(group, requested or ("tuning" if value < 0.8 else "held-out"))
    return splits


def coverage(records):
    report = {}
    for kind in ("local", "public"):
        for split in ("tuning", "held-out"):
            rows = [r for r in records if r["provenance"]["kind"] == kind and r["split"] == split]
            report[f"{kind}/{split}"] = {
                "garments": len({r["group_id"] for r in rows}),
                "records": len(rows),
                "views": sum(len(r["views"]) for r in rows),
                "scored": {field: sum(r["annotations"][field] is not None for r in rows) for field in FIELDS},
                "missing": {field: sum(r["annotations"][field] is None for r in rows) for field in FIELDS},
                "categories": dict(Counter(r["annotations"]["category"] for r in rows
                                           if r["annotations"]["category"] is not None)),
            }
    return report


def review_page(records):
    cards = []
    for record in records:
        pictures = "".join(
            f'<figure><img src="{html.escape(view["cutout"], quote=True)}"><figcaption>{position}</figcaption></figure>'
            for position, view in record["views"].items()
        )
        values = html.escape(json.dumps(record["annotations"], ensure_ascii=False, indent=2))
        cards.append(f'<article><h2>{html.escape(record["id"])}</h2><p>{record["split"]}</p>'
                     f'<div>{pictures}</div><pre>{values}</pre></article>')
    return ('<!doctype html><meta charset="utf-8"><title>Metadata dataset review</title>'
            '<style>body{font:16px system-ui;margin:24px}article{border-bottom:1px solid #bbb}'
            'article>div{display:flex;flex-wrap:wrap}img{max-width:360px;max-height:360px;'
            'background:#ddd}figure{margin:8px}pre{white-space:pre-wrap}</style>'
            '<h1>Metadata dataset review</h1><p>Null fields are unscored. Edit the source selection '
            'and prepare a new version to revise annotations.</p>' + "".join(cards))


def prepare(selection_path, output, previous_path=None, backend=None):
    selection_path = Path(selection_path).resolve()
    root = selection_root(selection_path)
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("Choose a new output directory.")
    selection_bytes = selection_path.read_bytes()
    selection = json.loads(selection_bytes)
    previous = None
    if previous_path:
        previous = json.loads(Path(previous_path).read_text(encoding="utf-8"))
        if previous["schema_version"] != 1 or previous["seed"] != selection.get("seed", 24):
            raise ValueError("Previous dataset schema and split seed must match.")
        old_records = {r["id"]: r for r in previous["garments"]}
        for record in selection["garments"]:
            old = old_records.get(record["id"])
            if old and (old["group_id"] != record["group_id"] or {
                p: v["source_sha256"] for p, v in old["views"].items()
            } != {p: v["source_sha256"] for p, v in record["views"].items()}):
                raise ValueError("Existing garment identity or source changed. Use a new record ID.")
    options, pixel_groups = validate_selection(selection, root, previous)
    seed = selection.get("seed", 24)
    splits = assign_splits(selection["garments"], seed, previous)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Only publish a complete dataset. A failure leaves the requested destination absent.
    with TemporaryDirectory(prefix="metadata-", dir=output.parent) as temporary:
        stage = Path(temporary) / "dataset"
        images = stage / "images"
        images.mkdir(parents=True)
        records = []
        for record in selection["garments"]:
            result = dict(record, split=splits[record["group_id"]], views={})
            for position, view in record["views"].items():
                source_path = checked_path(root, view["source"], view["source_sha256"])
                with Image.open(source_path) as source:
                    if "mask" in view:
                        mask_path = checked_path(root, view["mask"], view["mask_sha256"])
                        with Image.open(mask_path) as mask:
                            cutout = apply_mask(source, mask)
                    else:
                        cutout = segment(source, capture_position(position), backend=backend)
                filename = hashlib.sha256((record["id"] + "/" + position).encode()).hexdigest() + ".png"
                destination = images / filename
                cutout.save(destination)
                result["views"][position] = dict(view, cutout=f"images/{filename}",
                    cutout_sha256=digest(destination), dimensions=list(cutout.size),
                    checkpoint_sha256=BIREFNET_SHA256)
            records.append(result)
        manifest = dict(schema_version=1, seed=seed, group_splits=splits, pixel_groups=pixel_groups,
                        size_options=options,
                        selection_sha256=hashlib.sha256(selection_bytes).hexdigest(),
                        candidates=list(CANDIDATES),
                        checkpoint_sha256=BIREFNET_SHA256,
                        pipeline_sources={path.name: digest(path) for path in (
                            Path(__file__).with_name("metadata_dataset.py"),
                            Path(__file__).resolve().parents[1] / "sls" / "inference" / "segmentation.py",
                            Path(__file__).resolve().parents[1] / "sls" / "inference" / "local" / "benchmark_models.py",
                        )},
                        pillow_version=pillow_version, garments=records)
        write_json(stage / "manifest.json", manifest)
        write_json(stage / "coverage.json", coverage(records))
        (stage / "review.html").write_text(review_page(records), encoding="utf-8")
        stage.rename(output)
    return manifest


def extract_public(selection_path, archive_path):
    """Extract only explicitly selected, hash-pinned members of a local archive."""
    root = selection_root(selection_path)
    selection = json.loads(Path(selection_path).read_text(encoding="utf-8"))
    archive_hash = digest(Path(archive_path))
    with zipfile.ZipFile(archive_path) as archive:
        for record in selection["garments"]:
            if record["provenance"]["kind"] != "public":
                continue
            provenance = record["provenance"]
            if provenance["archive_sha256"] != archive_hash:
                raise ValueError("Public archive hash differs from the reviewed version.")
            if set(record["views"]) != {"front"}:
                raise ValueError("Archive import expects one reviewed front view per product.")
            view = record["views"]["front"]
            destination = (root / view["source"]).resolve()
            if Path(view["source"]).is_absolute() or not destination.is_relative_to(root):
                raise ValueError("Public destination escapes the selection directory.")
            raw = archive.read(provenance["archive_member"])
            if hashlib.sha256(raw).hexdigest() != view["source_sha256"]:
                raise ValueError("Public image differs from the reviewed image.")
            if destination.exists():
                if digest(destination) != view["source_sha256"]:
                    raise ValueError("Existing public source differs. Choose a new destination.")
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as stream:
                stream.write(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--public-archive", type=Path,
                        help="Extract the selected public images from a hash-pinned local ZIP.")
    args = parser.parse_args()
    try:
        if args.public_archive:
            extract_public(args.selection, args.public_archive)
        result = prepare(args.selection, args.output, args.previous)
    except (ValueError, OSError, KeyError, TypeError, zipfile.BadZipFile) as error:
        parser.exit(2, f"Dataset preparation failed: {error}\n")
    print(f"Prepared {len(result['garments'])} garments in {args.output}")


if __name__ == "__main__":
    main()
