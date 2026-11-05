"""Local Gradio entry point for the still-image review demo."""

import gradio as gr

from inference import predict, sample
from workflow import CATEGORIES, edit, snap


def create_app():
    with gr.Blocks(delete_cache=(60, 60), analytics_enabled=False) as app:
        pending = gr.State(None)
        gr.Markdown("# SmartListingShutter\nSimulated inference recognizes the sample T-shirt only.")
        with gr.Row():
            source = gr.Image(value=sample()[0], type="pil", format="png",
                              sources=["upload"], label="Source still")
            preview = gr.Image(interactive=False, format="png", label="Garment cutout")
        with gr.Row():
            capture = gr.Button("Snap", variant="primary")
            retry = gr.Button("Retry", interactive=False)
            discard = gr.Button("Discard", interactive=False)
            reset = gr.Button("Load sample")
        with gr.Row():
            category = gr.Dropdown(CATEGORIES, value=None, label="Category", interactive=False)
            colors = gr.Dropdown(["blue", "white", "black", "red", "green", "yellow",
                                 "pink", "purple", "orange", "brown", "gray"],
                                value=[], multiselect=True, max_choices=2,
                                label="Colors", interactive=False)
        status = gr.Markdown("Ready. Click Snap to review the sample.")

        outputs = [pending, preview, category, colors, capture, retry, discard, status]

        def render(review, message):
            active = review is not None
            return (review, review.image if active else None,
                    gr.update(value=review.category if active else None, interactive=active),
                    gr.update(value=list(review.colors) if active else [], interactive=active),
                    gr.update(interactive=not active), gr.update(interactive=active),
                    gr.update(interactive=active), message)

        def process(frame):
            if frame is None:
                return render(None, "Load the sample or upload its PNG first.")
            try:
                review = snap(frame, predict)
            except ValueError as error:
                return render(None, str(error))
            return render(review, "Review the cutout and edit the suggestions.")

        def capture_once(frame, review):
            if review is not None:
                return render(review, "A capture is already open for review.")
            return process(frame)

        def update_fields(review, selected, palette):
            if review is None:
                return render(None, "Click Snap first.")
            try:
                return render(edit(review, selected, palette or []), "Edits applied to this review.")
            except ValueError as error:
                return render(review, str(error))

        queue = dict(concurrency_id="review", concurrency_limit=1)
        capture.click(capture_once, [source, pending], outputs, **queue)
        retry.click(process, source, outputs, **queue)
        discard.click(lambda: render(None, "Capture discarded."), outputs=outputs, **queue)
        source.input(lambda: render(None, "Source changed. Click Snap."), outputs=outputs, **queue)
        reset.click(lambda: (sample()[0], *render(None, "Sample ready. Click Snap.")),
                    outputs=[source, *outputs], **queue)
        for field in (category, colors):
            field.input(update_fields, [pending, category, colors], outputs, **queue)
    return app


if __name__ == "__main__":
    create_app().launch(server_name="127.0.0.1", max_file_size="4mb")
