"""Local three-position camera workstation."""
import logging
import base64
import hashlib
import hmac
import secrets
import os
import json
from uuid import uuid4
from urllib.parse import quote

from sls.startup import configure_certificate_environment
from sls.diagnostics import configure_logging, diagnose
configure_certificate_environment()

import gradio as gr
from sls.camera import camera_preview, decode_snap
from sls.storage import ListingStorage
from sls.workflow import POSITIONS, validate_review
from sls.inference import segment_png, extract_metadata, provider
from sls.metadata import SIZE_OPTIONS, validate_metadata
from sls.drafts import DraftStore
from uuid import UUID
from PIL import Image


def create_app(storage=None, *, replay=False, segment_image=None, infer_metadata=None):
    storage = storage or ListingStorage()
    processing_key = secrets.token_bytes(32)
    drafts = DraftStore(storage.root)
    previews = storage.root / "draft-previews"
    previews.mkdir(exist_ok=True)

    def owner(data):
        return os.getenv("SLS_SESSION_ID") or data["session"], data["id"]

    def create_draft(data):
        drafts.cleanup()
        return dict(draft=drafts.create(*owner(data)))

    @diagnose("start_capture")
    def start_capture(data):
        position = data["position"]
        if position not in POSITIONS:
            raise ValueError("Unknown capture position.")
        reference = UUID(data["capture"]).hex
        def prepare(directory, manifest):
            if manifest.get("confirmed"):
                raise ValueError("Item already confirmed. Open a new item.")
            if manifest["captures"].get(position) == reference:
                return reference
            if manifest["captures"].get(position) != data.get("previous"):
                raise ValueError("A newer capture already exists.")
            frame = decode_snap(data["photo"])
            frame.save(directory / f"{reference}-raw.png")
            frame.save(previews / f"{data['draft']}-{reference}-raw.png")
            manifest["captures"][position] = reference
            return reference
        def execute(directory, reference):
            with Image.open(directory / f"{reference}-raw.png") as frame:
                png = (segment_image or segment_png)(frame.copy(), position)
            (directory / f"{reference}-cutout.png").write_bytes(png)
            preview = previews / f"{data['draft']}-{reference}.png"
            preview.write_bytes(png)
            return dict(capture=reference, cutout="/gradio_api/file=" + quote(str(preview)))
        result = drafts.submit(data["draft"], *owner(data), "segment", reference, prepare, execute)
        return dict(result, raw="/gradio_api/file=" + quote(str(previews / f"{data['draft']}-{reference}-raw.png")))

    def poll_job(data):
        return drafts.poll(data["draft"], *owner(data), data["job"])

    def suggest_for_photos(photos):
        saved_sizes = (value for field, value in storage.choices() if field == "size")
        sizes = list(dict.fromkeys((*SIZE_OPTIONS, *saved_sizes)))
        return (infer_metadata or extract_metadata)(photos, sizes)

    @diagnose("start_metadata")
    def start_metadata(data):
        captures = data["captures"]
        key = json.dumps(captures, sort_keys=True)
        def prepare(directory, manifest):
            _, images = drafts.images(directory, manifest, captures)
            return images
        def execute(directory, images):
            return dict(suggestion=suggest_for_photos(images), captures=captures)
        return drafts.submit(data["draft"], *owner(data), "metadata", key, prepare, execute)


    def receipt(data, position, photo, cutout):
        session = os.getenv("SLS_SESSION_ID") or data["session"]
        fields = [session, data["id"], position, photo, cutout]
        return hmac.new(processing_key, repr(fields).encode(), hashlib.sha256).hexdigest()

    @diagnose("process_shot")
    def process_shot(data):
        position = data["position"]
        if position not in POSITIONS:
            raise ValueError("Unknown capture position.")
        frame = decode_snap(data["photo"])
        png = (segment_image or segment_png)(frame, position)
        cutout = "data:image/png;base64," + base64.b64encode(png).decode()
        return dict(cutout=cutout, receipt=receipt(data, position, data["photo"], cutout))

    def open_item(data):
        session = os.getenv("SLS_SESSION_ID") or data["session"]
        number = storage.reserve(data["id"], session)
        gallery = []
        for row in storage.list_session(session):
            gallery.append(dict(number=row["number"] or row["id"][:8], category=row["category"],
                                brand=row["brand"], size=row["size"], colors=row["colors"],
                                patterns=row["patterns"], prints=row["prints"], photos={
                                    key: "/gradio_api/file=" + quote(path)
                                    for key, path in row["photos"].items()}))
        return dict(number=number, gallery=gallery, session=session, choices=storage.choices(),
                    version=storage.session_version(session) if replay else None)

    if replay:
        from sls.ground_truth import validate_recording
        for session, folder, name in storage.pending_exports():
            try:
                storage.publish_ground_truth(session, folder, name)
            except (OSError, ValueError) as error:
                logging.warning("Ground truth still pending for %s/%s: %s", folder, name, error)

    def approved_photos(data):
        if "draft" in data:
            with drafts.locked(data["draft"], *owner(data)) as (directory, manifest):
                return drafts.images(directory, manifest, data["captures"])
        if set(data["photos"]) != set(POSITIONS):
            raise ValueError("Capture all positions first.")
        cutouts = data.get("cutouts", {})
        if set(cutouts) != set(POSITIONS):
            raise ValueError("Process all current cutouts before confirmation.")
        for position, photo in data["photos"].items():
            proof = data.get("receipts", {}).get(position, "")
            if not isinstance(proof, str) or not hmac.compare_digest(proof, receipt(data, position, photo, cutouts[position])):
                raise ValueError("Process all current photos successfully before confirmation. Retry processing.")
        raw_photos = {key: decode_snap(value) for key, value in data["photos"].items()}
        photos = {key: decode_snap(value, cutout=True) for key, value in cutouts.items()}
        if any(photos[key].size != raw_photos[key].size for key in POSITIONS):
            raise ValueError("Cutouts must match their raw frame dimensions.")
        return raw_photos, photos

    def metadata_receipt(data, suggestion):
        payload = json.dumps([os.getenv("SLS_SESSION_ID") or data["session"], data["id"],
                              data["cutouts"], suggestion], sort_keys=True).encode()
        return hmac.new(processing_key, payload, hashlib.sha256).hexdigest()

    @diagnose("suggest_metadata")
    def suggest_metadata(data):
        _, photos = approved_photos(data)
        suggestion = suggest_for_photos(photos)
        return dict(suggestion=suggestion, receipt=metadata_receipt(data, suggestion))

    def confirm_item(data):
        if "draft" in data:
            with drafts.locked(data["draft"], *owner(data)) as (directory, manifest):
                images = drafts.images(directory, manifest, data["captures"])
                result = manifest["jobs"].get(data["metadata_job"], {})
                if result.get("state") != "complete" or result["result"]["captures"] != data["captures"]:
                    raise ValueError("Extract metadata for the current captures first.")
                saved = confirm_stored(dict(data, suggestion=result["result"]["suggestion"]), *images)
                manifest["confirmed"] = True
                return saved
        return confirm_stored(data, *approved_photos(data))

    def confirm_stored(data, raw_photos, photos):
        final = validate_metadata(data["category"], data["colors"], data.get("brand", ""),
                                  data.get("size", ["unknown"]), data.get("patterns", []), data.get("prints", []))
        suggestion = data.get("suggestion")
        if suggestion is not None and "draft" not in data:
            proof = data.get("metadata_receipt", "")
            if not isinstance(proof, str) or not hmac.compare_digest(proof, metadata_receipt(data, suggestion)):
                raise ValueError("Metadata suggestions belong to different cutouts. Retry extraction.")
        recording = None
        if replay:
            recording = (data["folder"], data["name"], data["timestamps"])
            validate_recording(storage.root, *recording)
        session = os.getenv("SLS_SESSION_ID") or data["session"]
        item = storage.save_item(data["id"], session,
                                 final["category"], final["colors"], photos,
                                 final["brand"], final["size"], recording,
                                 raw_photos=raw_photos if replay else None,
                                 patterns=final["patterns"], prints=final["prints"], suggestions=suggestion)
        if replay:
            try:
                storage.publish_ground_truth(session, data["folder"], data["name"])
            except (OSError, ValueError) as error:
                logging.warning("Ground truth still pending for %s: %s", item, error)
                return {"ground_truth_pending": True}
        return item

    with gr.Blocks(analytics_enabled=False, title="SmartListingShutter") as app:
        camera_preview([open_item, confirm_item, process_shot, suggest_metadata, create_draft, start_capture, start_metadata, poll_job], replay=replay)
    return app


def main():
    storage = ListingStorage()
    configure_logging(storage.root)
    if os.environ.get("SLS_DEV_MODE") == "1":
        import uvicorn
        from sls.replay import replay_routes

        app = gr.mount_gradio_app(replay_routes(storage.root), create_app(storage, replay=True),
                                  path="/", allowed_paths=[str(storage.images), str(storage.root / "draft-previews")])
        uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("GRADIO_SERVER_PORT", 7860)))
    else:
        local_only = provider("BACKGROUND") == provider("METADATA") == "local"
        create_app(storage).launch(share=local_only, allowed_paths=[str(storage.images), str(storage.root / "draft-previews")])
