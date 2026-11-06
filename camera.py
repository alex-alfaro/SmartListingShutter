"""Browser-only preview: no frame upload or workflow callbacks."""

from pathlib import Path

import gradio as gr


def camera_preview():
    return gr.HTML(
        value="""
        <section aria-label="Live camera preview">
          <h2>Live camera preview</h2>
          <video autoplay muted playsinline aria-label="Camera feed"></video>
          <p role="status" aria-live="polite">Camera off.</p>
          <button type="button" data-start>Start camera</button>
          <button type="button" data-stop disabled>Stop camera</button>
          <p>Preview only. Segmentation unavailable; camera Snap follows in A4-9.
          Snap below processes the source still, not this camera feed.
          Preview frames stay in this browser and are not saved.</p>
        </section>
        """,
        css_template="""
        video { width: 100%; max-height: 420px; background: #181818; }
        button { padding: 10px 16px; margin: 4px; border: 1px solid #888;
                 border-radius: 6px; cursor: pointer; }
        button:disabled { opacity: .5; cursor: default; }
        """,
        js_on_load=Path(__file__).with_name("camera.js").read_text(encoding="utf-8"),
    )
