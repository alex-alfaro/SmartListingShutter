"""Development-only access to locally recorded garment clips."""
import json
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

FOLDERS = ("dataset1", "videos")
EXTENSIONS = {".mp4", ".mov"}


def eligible(root, path):
    return (path.parent.parent == root and path.parent.name in FOLDERS
            and path.suffix.lower() in EXTENSIONS and path.resolve() == path
            and path.is_file())


def read_ground_truth(path):
    if path.is_symlink():
        raise ValueError("Use a regular ground-truth file.")
    records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not isinstance(records, dict):
        raise ValueError("Expected the ground-truth file to contain a recording map.")
    return records


def replay_routes(root):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/replay")
    def list_clips(version: str | None = Query(None, pattern=r"^[0-9]{8}T[0-9]{6}\.[0-9]{6}Z_[0-9]+$")):
        clips = []
        for folder in FOLDERS:
            directory = root / folder
            if directory.is_dir() and directory.resolve() == directory:
                manifest = f"ground_truth_{version}.json" if version else "ground_truth.json"
                annotated = read_ground_truth(directory / manifest)
                for path in sorted(directory.iterdir()):
                    if eligible(root, path):
                        clips.append(dict(name=path.name, folder=folder, annotated=path.name in annotated,
                                          url=f"/replay/{folder}/{quote(path.name, safe='')}"))
        return clips

    @app.get("/replay/{folder}/{name}")
    def serve_clip(folder: str, name: str):
        path = root / folder / name
        if folder not in FOLDERS or path.parent != root / folder or not eligible(root, path):
            raise HTTPException(404)
        return FileResponse(path, media_type="video/mp4" if path.suffix.lower() == ".mp4"
                            else "video/quicktime")

    return app
