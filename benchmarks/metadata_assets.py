"""Download the three metadata candidates at reviewed, immutable revisions."""

import argparse
from pathlib import Path

from benchmarks.benchmark import write_json
from sls.inference.local.metadata_models import MODELS


def main():
    from huggingface_hub import snapshot_download

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/metadata-models"))
    args = parser.parse_args()
    for candidate, (directory, revision) in MODELS.items():
        repository = "anushreeberlia/fashion-florence" if candidate == "florence" else f"Qwen/{directory}"
        path = args.output / directory
        snapshot_download(repository, revision=revision, local_dir=path,
                          allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.tiktoken", "README.md", "LICENSE*"],
                          max_workers=3)
        write_json(path / "revision.json", dict(repo=repository, revision=revision))


if __name__ == "__main__":
    main()
