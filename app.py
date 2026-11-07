"""Local Gradio entry point for the still-image review demo."""

import os
import sqlite3
import logging
from uuid import uuid4

from startup import configure_certificate_environment

configure_certificate_environment()

import gradio as gr

from inference import predict, sample
from workflow import CATEGORIES, confirm, edit, snap
from storage import ListingStorage
from camera import camera_preview, decode_snap


def create_app(storage=None):
    storage = storage if storage is not None else ListingStorage(os.getenv("SLS_DATA_DIR", "data"))
    with gr.Blocks(delete_cache=(60, 60), analytics_enabled=False) as app:
        pending = gr.State(None)
        session = gr.State(None)
        gr.Markdown("# SmartListingShutter\nSimulated inference recognizes the sample T-shirt only.")
        camera = camera_preview()
        frozen = gr.State(None)
        with gr.Row():
            source = gr.Image(value=sample()[0], type="pil", format="png",
                              sources=["upload"], label="Source still")
            preview = gr.Image(interactive=False, format="png", label="Garment cutout")
        with gr.Row():
            capture = gr.Button("Snap still", variant="primary")
            retry = gr.Button("Retry", interactive=False)
            discard = gr.Button("Discard", interactive=False)
            reset = gr.Button("Load sample")
            save = gr.Button("Confirm", variant="primary", interactive=False)
        with gr.Row():
            category = gr.Dropdown(CATEGORIES, value=None, label="Category", interactive=False)
            colors = gr.Dropdown(["blue", "white", "black", "red", "green", "yellow",
                                 "pink", "purple", "orange", "brown", "gray"],
                                value=[], multiselect=True, max_choices=2,
                                label="Colors", interactive=False)
        status = gr.Markdown("Ready. Click Snap to review the sample.")
        session_label = gr.Markdown()
        saved = gr.Gallery(label="Confirmed items in this session", type="pil", format="png")
        refresh = gr.Button("Refresh saved items")

        outputs = [pending, preview, category, colors, capture, retry, discard, status, save, frozen]

        def render(review, message, frame=None):
            active = review is not None
            captured = active or frame is not None
            return (review, review.image if active else None,
                    gr.update(value=review.category if active else None, interactive=active),
                    gr.update(value=list(review.colors) if active else [], interactive=active),
                    gr.update(interactive=not captured), gr.update(interactive=captured),
                    gr.update(interactive=captured), message, gr.update(interactive=active),
                    gr.skip() if active and frame is None else frame)

        def saved_items(session_id):
            return [(item["front_image_path"],
                     f'{item["category"]} - {", ".join(item["colors"])} - {item["id"]}')
                    for item in storage.list_session(session_id)]

        def confirm_review(review, selected, palette, session_id):
            updated = review
            try:
                updated = edit(review, selected, palette or []) if review is not None else None
                listing_id = confirm(updated, session_id, storage)
            except ValueError as error:
                return (*render(review, str(error)), gr.skip())
            except (OSError, sqlite3.Error):
                logging.getLogger(__name__).exception("Listing confirmation failed")
                return (*render(updated, "Could not save. Check local storage, then retry Confirm."),
                        gr.skip())
            try:
                items = saved_items(session_id)
            except (OSError, sqlite3.Error):
                return (*render(None, f"Saved listing {listing_id}. Refresh saved items to reload the view."), gr.skip())
            return (*render(None, f"Saved listing {listing_id}. Ready for the next garment."), items)

        def process(frame):
            if frame is None:
                return render(None, "Load the sample or upload its PNG first.")
            try:
                review = snap(frame, predict)
            except ValueError as error:
                return render(None, str(error), frame)
            return render(review, "Review the cutout and edit the suggestions.", frame)

        def capture_once(frame, previous):
            if previous is not None:
                return [gr.skip()] * len(outputs)
            return process(frame)

        def capture_camera(previous, event: gr.EventData):
            if previous is not None:
                return [gr.skip()] * len(outputs)
            try:
                frame = decode_snap(getattr(event, "frame", None))
            except ValueError as error:
                return render(None, str(error))
            return process(frame)

        def update_fields(review, selected, palette):
            if review is None:
                return render(None, "Click Snap first.")
            try:
                return render(edit(review, selected, palette or []), "Edits applied to this review.")
            except ValueError as error:
                return render(review, str(error))

        queue = dict(concurrency_id="review", concurrency_limit=1)
        def open_session(session_id):
            session_id = session_id or os.getenv("SLS_SESSION_ID") or str(uuid4())
            return session_id, f"Session: {session_id}", saved_items(session_id)

        save.click(confirm_review, [pending, category, colors, session], [*outputs, saved], **queue)
        app.load(open_session, session, [session, session_label, saved], **queue)
        refresh.click(saved_items, session, saved, **queue)
        capture.click(capture_once, [source, frozen], outputs, **queue)
        camera.click(capture_camera, frozen, outputs, trigger_mode="once", **queue)
        retry.click(process, frozen, outputs, **queue)
        discard.click(lambda: render(None, "Capture discarded."), outputs=outputs, **queue)
        source.input(lambda: render(None, "Source changed. Click Snap."), outputs=outputs, **queue)
        reset.click(lambda: (sample()[0], *render(None, "Sample ready. Click Snap.")),
                    outputs=[source, *outputs], **queue)
        for field in (category, colors):
            field.input(update_fields, [pending, category, colors], outputs, **queue)
    return app


if __name__ == "__main__":
    listing_storage = ListingStorage(os.getenv("SLS_DATA_DIR", "data"))
    application = create_app(listing_storage)
    application.launch(server_name="127.0.0.1", max_file_size="4mb",
                       allowed_paths=[str(listing_storage.images)])
