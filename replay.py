"""Development-only access to locally recorded garment clips."""
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

FOLDERS = ("dataset1", "videos")
EXTENSIONS = {".mp4", ".mov"}


def eligible(root, path):
    return (path.parent.parent == root and path.parent.name in FOLDERS
            and path.suffix.lower() in EXTENSIONS and path.resolve() == path
            and path.is_file())


def replay_routes(root):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/replay")
    def list_clips():
        clips = []
        for folder in FOLDERS:
            directory = root / folder
            if directory.is_dir() and directory.resolve() == directory:
                for path in sorted(directory.iterdir()):
                    if eligible(root, path):
                        clips.append(dict(name=path.name, folder=folder,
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
