"""Local three-position camera workstation."""
import os
from uuid import uuid4
from urllib.parse import quote

from startup import configure_certificate_environment
configure_certificate_environment()

import gradio as gr
from camera import camera_preview, decode_snap
from storage import ListingStorage
from workflow import POSITIONS


def create_app(storage=None, *, replay=False):
    storage = storage or ListingStorage()

    def open_item(data):
        session = os.getenv("SLS_SESSION_ID") or data["session"]
        number = storage.reserve(data["id"], session)
        gallery = []
        for row in storage.list_session(session):
            gallery.append(dict(number=row["number"] or row["id"][:8], category=row["category"],
                                colors=row["colors"], photos={
                                    key: "/gradio_api/file=" + quote(path)
                                    for key, path in row["photos"].items()}))
        return dict(number=number, gallery=gallery, session=session)

    def confirm_item(data):
        if set(data["photos"]) != set(POSITIONS):
            raise ValueError("Capture all positions first.")
        photos = {key: decode_snap(value) for key, value in data["photos"].items()}
        return storage.save_item(data["id"], os.getenv("SLS_SESSION_ID") or data["session"],
                                 data["category"], data["colors"], photos)

    with gr.Blocks(analytics_enabled=False, title="SmartListingShutter") as app:
        camera_preview([open_item, confirm_item], replay=replay)
    return app


if __name__ == "__main__":
    storage = ListingStorage()
    if os.environ.get("SLS_DEV_MODE") == "1":
        import uvicorn
        from replay import replay_routes

        app = gr.mount_gradio_app(replay_routes(storage.root), create_app(storage, replay=True),
                                  path="/", allowed_paths=[str(storage.images)])
        uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("GRADIO_SERVER_PORT", 7860)))
    else:
        create_app(storage).launch(server_name="127.0.0.1", allowed_paths=[str(storage.images)])
