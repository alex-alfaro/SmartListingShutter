"""Download pinned benchmark checkpoints into the ignored data/models directory."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import urllib.request

ROOT = Path(__file__).resolve().parents[1] / "data" / "models"
HF_MODELS = {
    "grounding-dino-tiny": ("IDEA-Research/grounding-dino-tiny", "a2bb814dd30d776dcf7e30523b00659f4f141c71"),
    "sam2.1-hiera-small": ("facebook/sam2.1-hiera-small", "ee5bba1d82bb8749febdf90f45e84b687142ba03"),
}
ONNX_MODELS = {
    "u2net": ("u2net.onnx", "60024c5c889badc19c04ad937298a77b"),
    "birefnet-general": ("BiRefNet-general-epoch_244.onnx", "7a35a0141cbbc80de11d9c9a28f52697"),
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


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(ROOT / ".huggingface"))
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    from huggingface_hub import snapshot_download

    for name, (filename, checksum) in ONNX_MODELS.items():
        path = ROOT / f"{name}.onnx"
        if not path.exists() or digest(path, "md5") != checksum:
            temporary = path.with_suffix(".download")
            url = f"https://github.com/danielgatis/rembg/releases/download/v0.0.0/{filename}"
            with urllib.request.urlopen(url, timeout=60) as source, temporary.open("wb") as target:
                shutil.copyfileobj(source, target)
            if digest(temporary, "md5") != checksum:
                raise ValueError(f"Download checksum mismatch for {name}.")
            temporary.replace(path)
        print(f"Verified {name}", flush=True)
    for name, (repository, revision) in HF_MODELS.items():
        folder = ROOT / name
        snapshot_download(repository, revision=revision, local_dir=folder,
                          allow_patterns=["*.json", "*.safetensors", "*.txt", "README.md", "LICENSE*"])
        files = {path.relative_to(folder).as_posix(): digest(path) for path in folder.rglob("*")
                 if path.is_file() and ".cache" not in path.parts and path.name != "checkpoint-lock.json"}
        lock = dict(repository=repository, revision=revision, files=files)
        (folder / "checkpoint-lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        print(f"Verified {name} at {revision}", flush=True)


if __name__ == "__main__":
    main()
