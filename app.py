"""Local three-position camera workstation."""
import logging
import base64
import hashlib
import hmac
import secrets
import os
from uuid import uuid4
from urllib.parse import quote

from startup import configure_certificate_environment
configure_certificate_environment()

import gradio as gr
from camera import camera_preview, decode_snap
from storage import ListingStorage
from workflow import POSITIONS, validate_review
from inference import segment_png


def create_app(storage=None, *, replay=False):
    storage = storage or ListingStorage()
    processing_key = secrets.token_bytes(32)

    def receipt(data, position, photo, cutout):
        session = os.getenv("SLS_SESSION_ID") or data["session"]
        fields = [session, data["id"], position, photo, cutout]
        return hmac.new(processing_key, repr(fields).encode(), hashlib.sha256).hexdigest()

    def process_shot(data):
        position = data["position"]
        if position not in POSITIONS:
            raise ValueError("Unknown capture position.")
        frame = decode_snap(data["photo"])
        png = segment_png(frame, position)
        cutout = "data:image/png;base64," + base64.b64encode(png).decode()
        return dict(cutout=cutout, receipt=receipt(data, position, data["photo"], cutout))

    def open_item(data):
        session = os.getenv("SLS_SESSION_ID") or data["session"]
        number = storage.reserve(data["id"], session)
        gallery = []
        for row in storage.list_session(session):
            gallery.append(dict(number=row["number"] or row["id"][:8], category=row["category"],
                                brand=row["brand"], size=row["size"], colors=row["colors"], photos={
                                    key: "/gradio_api/file=" + quote(path)
                                    for key, path in row["photos"].items()}))
        return dict(number=number, gallery=gallery, session=session, choices=storage.choices(),
                    version=storage.session_version(session) if replay else None)

    if replay:
        from ground_truth import validate_recording
        for session, folder, name in storage.pending_exports():
            try:
                storage.publish_ground_truth(session, folder, name)
            except (OSError, ValueError) as error:
                logging.warning("Ground truth still pending for %s/%s: %s", folder, name, error)

    def confirm_item(data):
        if set(data["photos"]) != set(POSITIONS):
            raise ValueError("Capture all positions first.")
        cutouts = data.get("cutouts", {})
        if set(cutouts) != set(POSITIONS):
            raise ValueError("Process all current cutouts before confirmation.")
        for position, photo in data["photos"].items():
            proof = data.get("receipts", {}).get(position, "")
            if not isinstance(proof, str) or not hmac.compare_digest(proof, receipt(data, position, photo, cutouts[position])):
                raise ValueError("Process all current photos successfully before confirmation. Retry processing.")
        validate_review(data["category"], data["colors"])
        raw_photos = {key: decode_snap(value) for key, value in data["photos"].items()}
        photos = {key: decode_snap(value, cutout=True) for key, value in cutouts.items()}
        if any(photos[key].size != raw_photos[key].size for key in POSITIONS):
            raise ValueError("Cutouts must match their raw frame dimensions.")
        recording = None
        if replay:
            recording = (data["folder"], data["name"], data["timestamps"])
            validate_recording(storage.root, *recording)
        session = os.getenv("SLS_SESSION_ID") or data["session"]
        item = storage.save_item(data["id"], session,
                                 data["category"], data["colors"], photos,
                                 data.get("brand", "").strip(), data.get("size", "").strip(), recording,
                                 raw_photos=raw_photos if replay else None)
        if replay:
            try:
                storage.publish_ground_truth(session, data["folder"], data["name"])
            except (OSError, ValueError) as error:
                logging.warning("Ground truth still pending for %s: %s", item, error)
                return {"ground_truth_pending": True}
        return item

    with gr.Blocks(analytics_enabled=False, title="SmartListingShutter") as app:
        camera_preview([open_item, confirm_item, process_shot], replay=replay)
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
