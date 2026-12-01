"""OpenAI and Anthropic vision adapters for listing metadata."""

import base64
from io import BytesIO
import json

from sls.provider_errors import ProviderError
from sls.metadata import suggestions
from sls.workflow import CATEGORIES
from ..vision import PROMPT, parse_json, prepare_cutout
from . import anthropic, openai


ADAPTERS = {"openai": openai.predict, "anthropic": anthropic.predict}


def encoded_views(images):
    for position, image in images.items():
        buffer = BytesIO()
        prepare_cutout(image).save(buffer, format="JPEG", quality=95)
        yield position, base64.b64encode(buffer.getvalue()).decode("ascii")


def extract_metadata(selected, images, size_options):
    if selected not in ADAPTERS:
        raise ProviderError(f"Unsupported metadata provider: {selected}")
    prompt = PROMPT.replace("CATEGORY_OPTIONS", json.dumps(CATEGORIES)).replace("SIZE_OPTIONS", json.dumps(size_options))
    raw, model = ADAPTERS[selected](prompt, encoded_views(images))
    try:
        prediction = parse_json(raw)
        if not isinstance(prediction["ocr_text"], str):
            raise ValueError("Expected OCR text")
        fields, missing = suggestions(prediction, size_options)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        raise ProviderError(f"{selected} returned unusable garment metadata. Retry extraction.") from None
    return dict(fields=fields, missing=missing, prediction=prediction, raw=raw,
                ocr_text=prediction["ocr_text"], source_positions=list(images),
                configuration={"provider": selected, "model": model})
