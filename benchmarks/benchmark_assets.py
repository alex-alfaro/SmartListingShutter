"""Download pinned benchmark checkpoints into the ignored data/models directory."""
import json
import os
import shutil
import urllib.request

from sls.inference.local.checkpoints import ROOT, HF_MODELS, digest

ONNX_MODELS = {
    "u2net": ("u2net.onnx", "60024c5c889badc19c04ad937298a77b"),
    "birefnet-general": ("BiRefNet-general-epoch_244.onnx", "7a35a0141cbbc80de11d9c9a28f52697"),
}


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
