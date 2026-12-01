"""Shared garment prompt, image preparation and prediction parsing."""

import json

from PIL import Image


PROMPT = """Extract metadata for this one garment from its front/back cutouts and label photos.
Return only a JSON object with category, colors, brand, size, patterns, prints, ocr_text.
category must be one of CATEGORY_OPTIONS.
colors is a list of one or two main fabric colors, ignoring small accents.
Use simple color names: black, white, grey, cream, beige, brown, red, orange, yellow, green, blue, navy, purple, pink, multicolor. Use navy for very dark blue.
brand is the manufacturer read from a label, or "unknown". Do not infer brand from characters.
size is a list matching SIZE_OPTIONS using the label text, or ["unknown"]. Never estimate from appearance.
patterns is a list of at most two simple motifs such as stripes, dots, floral, zebra, quilted, hearts, fruit, herringbone, pointelle. Use [] for plain fabric.
prints is a flat list of recognizable artwork subjects, franchises and characters, e.g. ["Paw Patrol", "Chase"]. Include only visibly supported identities. Use simple nouns for generic subjects. Use [] when absent.
ocr_text contains exactly the size text read on the label, preserving its punctuation and units. Use "" if unreadable. Do not include brand or care instructions in ocr_text.
Use English names. Do not guess unreadable label text or uncertain characters.
"""


class ModelOutputError(ValueError):
    def __init__(self, message, raw):
        super().__init__(message)
        self.raw = raw


def parse_json(text):
    start = text.find("{")
    if start < 0:
        raise ModelOutputError("No JSON object in model output", text)
    try:
        value, _ = json.JSONDecoder().raw_decode(text[start:])
    except json.JSONDecodeError as error:
        raise ModelOutputError(str(error), text) from error
    if not isinstance(value, dict):
        raise ValueError("Model output must be an object")
    return value


def prepare_image(path):
    with Image.open(path) as source:
        return prepare_cutout(source)


def prepare_cutout(source):
    rgba = source.convert("RGBA")
    bounds = rgba.getchannel("A").getbbox()
    if bounds is None:
        raise ValueError("Empty cutout")
    rgba = rgba.crop(bounds)
    background = Image.new("RGBA", rgba.size, "white")
    background.alpha_composite(rgba)
    result = background.convert("RGB")
    result.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    return result
