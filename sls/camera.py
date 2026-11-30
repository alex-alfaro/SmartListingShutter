"""Camera preview and bounded decoding of explicitly snapped images."""

import base64
from html import escape
from io import BytesIO

from PIL import Image

from pathlib import Path

import gradio as gr


from sls.workflow import BRANDS, CATEGORIES, COLORS, POSITIONS, SIZES
from sls.metadata import SIZE_OPTIONS
from sls.providers import provider


def camera_preview(functions, *, replay=False):
    base = Path(__file__).parent / "web"
    slots = "".join(
        f'<button class="slot" data-position="{key}" aria-pressed="false">'
        f'<span class="guide {key}" aria-hidden="true"></span><img hidden alt="{label} photo">'
        f'<span><strong>{label}</strong><small>{guide}</small><small data-processing></small></span></button>'
        for key, (label, guide) in POSITIONS.items())

    def options(values):
        return "".join(f"<option>{escape(value)}</option>" for value in values)

    template = (base / "station.html").read_text().replace("<!--slots-->", slots)
    notices = []
    if provider("BACKGROUND") == "photoroom":
        notices.append("Snap and Retry send the frozen frame to Photoroom.")
    metadata_provider = provider("METADATA")
    if metadata_provider != "local":
        notices.append(f"Extract metadata sends garment cutouts to {metadata_provider.title()}.")
    template = template.replace("<!--providers-->", "<p>" + " ".join(notices) + "</p>" if notices else "")
    if replay:
        controls = ""
        template = template.replace("<!--recordings-->", '<nav class="recordings" aria-label="Recordings">'
                                    '<h2>Recordings</h2><div data-clips></div></nav>')
        attributes = 'autoplay controls aria-label="Recording preview"'
    else:
        attributes = 'autoplay aria-label="Live camera"'
        controls = ('<label data-camera-picker hidden>Camera <select data-camera-select></select></label>'
                    '<button data-start>Start camera</button><button data-stop disabled>Stop camera</button>')
    template = template.replace("{{source-attributes}}", attributes).replace("<!--source-controls-->", controls)
    scripts = ("station.js", "snap.js", "replay.js" if replay else "camera.js")
    for key, values in (("categories", CATEGORIES), ("brands", BRANDS), ("sizes", SIZE_OPTIONS), ("colors", COLORS)):
        template = template.replace(f"<!--{key}-->", options(values))
    return gr.HTML(value=template,
                   css_template=(base / "station.css").read_text(),
                   js_on_load="\n".join((base / script).read_text() for script in scripts) + "\nloadItem();",
                   server_functions=functions, apply_default_css=False)


def decode_snap(payload, *, cutout=False):
    prefix = "data:image/png;base64,"
    if not isinstance(payload, str) or len(payload) > 24_000_000 or not payload.startswith(prefix):
        raise ValueError("Invalid camera snapshot.")
    try:
        raw = base64.b64decode(payload[len(prefix):], validate=True)
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            if image.width * image.height > 4_000_000:
                raise ValueError("Use a camera resolution of at most 4 megapixels.")
            if cutout:
                if image.mode != "RGBA" or len(set(image.getchannel("A").getextrema())) != 2:
                    raise ValueError("A nonuniform RGBA garment cutout is required.")
                return image.copy()
            return image.convert("RGB")
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError("Invalid camera snapshot.") from error
