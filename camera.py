"""Camera preview and bounded decoding of explicitly snapped images."""

import base64
from io import BytesIO

from PIL import Image

from pathlib import Path

import gradio as gr


from workflow import POSITIONS, CATEGORIES


def camera_preview(functions):
    base = Path(__file__).parent
    slots = "".join(
        f'<button class="slot" data-position="{key}" aria-pressed="false">'
        f'<span class="guide {key}" aria-hidden="true"></span><img hidden alt="{label} photo">'
        f'<span><strong>{label}</strong><small>{guide}</small></span></button>'
        for key, (label, guide) in POSITIONS.items())
    options = "".join(f"<option>{value}</option>" for value in CATEGORIES)
    template = (base / "station.html").read_text().replace("<!--slots-->", slots)
    # Both scripts share the component scope. Start only after their handlers are installed.
    return gr.HTML(value=template.replace("<!--categories-->", options),
                   css_template=(base / "station.css").read_text(),
                   js_on_load=(base / "station.js").read_text() + "\n" + (base / "camera.js").read_text() + "\nstart.click(); loadItem();",
                   server_functions=functions, apply_default_css=False)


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
