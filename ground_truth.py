"""Publish replay annotations with dataset-relative, immutable image references."""
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from filelock import FileLock

from replay import FOLDERS, eligible
from workflow import POSITIONS


def export_recording(root, folder, name, photos, timestamps, metadata):
    clip = root / folder / name
    if (folder not in FOLDERS or Path(name).name != name or not eligible(root, clip)):
        raise ValueError("Choose a dataset recording.")
    if set(timestamps) != set(POSITIONS) or not all(
        isinstance(time, (int, float)) and math.isfinite(time) and time >= 0
        for time in timestamps.values()
    ):
        raise ValueError("Each capture needs a playback timestamp.")
    dataset = clip.parent
    images = dataset / "ground_truth_images"
    manifest = dataset / "ground_truth.json"
    lock = dataset / ".ground_truth.lock"
    if any(path.is_symlink() for path in (images, manifest, lock)):
        raise ValueError("Use regular dataset files and directories.")
    with TemporaryDirectory(dir=dataset) as staging:
        stage = Path(staging)
        paths = {}
        for position in POSITIONS:
            buffer = BytesIO()
            photos[position].save(buffer, format="PNG")
            png = buffer.getvalue()
            filename = hashlib.sha256(png).hexdigest() + ".png"
            (stage / filename).write_bytes(png)
            paths[position] = (Path(images.name) / filename).as_posix()

        with FileLock(lock, timeout=30):
            records = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
            records[name] = dict(images=paths, timestamps_seconds=timestamps, metadata=metadata)
            update = stage / manifest.name
            update.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            images.mkdir(exist_ok=True)
            for path in stage.glob("*.png"):
                path.replace(images / path.name)
            update.replace(manifest)
    return f"{folder}/{manifest.name}"
