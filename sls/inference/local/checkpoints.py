"""Verify local model checkpoint files and pinned revisions."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "data" / "models"
HF_MODELS = {
    "grounding-dino-tiny": ("IDEA-Research/grounding-dino-tiny", "a2bb814dd30d776dcf7e30523b00659f4f141c71"),
    "sam2.1-hiera-small": ("facebook/sam2.1-hiera-small", "ee5bba1d82bb8749febdf90f45e84b687142ba03"),
}


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def verify_snapshot(name):
    folder = ROOT / name
    lock = json.loads((folder / "checkpoint-lock.json").read_text(encoding="utf-8"))
    repository, revision = HF_MODELS[name]
    if lock["repository"] != repository or lock["revision"] != revision or not lock["files"]:
        raise ValueError(f"Checkpoint revision mismatch for {name}.")
    for filename, checksum in lock["files"].items():
        if digest(folder / filename) != checksum:
            raise ValueError(f"Checkpoint file checksum mismatch: {name}/{filename}")
    return lock
