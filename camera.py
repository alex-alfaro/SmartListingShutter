"""Camera preview and bounded decoding of explicitly snapped images."""

import base64
from io import BytesIO

from PIL import Image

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
          <button type="button" data-snap disabled>Snap camera</button>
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

def decode_snap(payload):
    prefix = "data:image/png;base64,"
    if not isinstance(payload, str) or len(payload) > 24_000_000 or not payload.startswith(prefix):
        raise ValueError("Invalid camera snapshot.")
    try:
        raw = base64.b64decode(payload[len(prefix):], validate=True)
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            if image.width * image.height > 4_000_000:
                raise ValueError("Use a camera resolution of at most 4 megapixels.")
            return image.convert("RGB")
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError("Invalid camera snapshot.") from error
