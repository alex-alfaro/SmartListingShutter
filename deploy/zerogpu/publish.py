"""Publish the committed application to the authenticated user's private Space."""
from pathlib import Path
import subprocess
import tempfile

from huggingface_hub import HfApi


def stage(destination):
    root = Path(__file__).resolve().parents[2]
    paths = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", "HEAD", "--", "sls", "LICENSE",
         "requirements-external.txt", "deploy/zerogpu/app.py", "deploy/zerogpu/README.md",
         "deploy/zerogpu/requirements.txt"], cwd=root, text=True
    ).splitlines()
    for path in paths:
        target = destination / (Path(path).name if path.startswith("deploy/") else path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=root))


def main():
    api = HfApi()
    repo = api.whoami()["name"] + "/SmartListingShutter"
    with tempfile.TemporaryDirectory() as temporary:
        stage(Path(temporary))
        api.create_repo(repo, repo_type="space", space_sdk="gradio", space_hardware="zero-a10g",
                        private=True, exist_ok=True)
        if not api.space_info(repo).private:
            raise RuntimeError(f"Existing Space {repo} is public. Set it to private before uploading.")
        api.request_space_hardware(repo, hardware="zero-a10g")
        api.upload_folder(repo_id=repo, repo_type="space", folder_path=temporary)
    print(f"https://huggingface.co/spaces/{repo}")


if __name__ == "__main__":
    main()
