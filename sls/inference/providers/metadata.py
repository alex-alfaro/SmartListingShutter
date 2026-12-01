"""OpenAI and Anthropic vision adapters for listing metadata."""

import base64
from io import BytesIO
import json
import os

from sls.metadata import suggestions
from sls.workflow import CATEGORIES
from ..config import api_key
from ..vision import PROMPT, parse_json, prepare_cutout
from .http import post


def extract_metadata(selected, images, size_options):
    key = api_key(f"{selected.upper()}_API_KEY")
    model = os.getenv("SLS_METADATA_MODEL") or ("gpt-4.1-mini" if selected == "openai" else "claude-sonnet-4-6")
    prompt = PROMPT.replace("CATEGORY_OPTIONS", json.dumps(CATEGORIES)).replace("SIZE_OPTIONS", json.dumps(size_options))
    content = [{"type": "text", "text": prompt}]
    for position, image in images.items():
        buffer = BytesIO()
        prepare_cutout(image).save(buffer, format="JPEG", quality=95)
        pixels = base64.b64encode(buffer.getvalue()).decode("ascii")
        content.append({"type": "text", "text": position})
        if selected == "openai":
            content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + pixels}})
        else:
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": pixels}})
    payload = {"model": model, "messages": [{"role": "user", "content": content}]}
    if selected == "openai":
        payload.update(response_format={"type": "json_object"}, store=False)
        response = post("https://api.openai.com/v1/chat/completions",
                        headers={"Authorization": f"Bearer {key}"}, json=payload)
    else:
        payload.update(max_tokens=1024)
        response = post("https://api.anthropic.com/v1/messages",
                        headers={"x-api-key": key, "anthropic-version": "2023-06-01"}, json=payload)
    try:
        result = response.json()
        if selected == "openai":
            raw = result["choices"][0]["message"]["content"]
        else:
            raw = "".join(block["text"] for block in result["content"] if block["type"] == "text")
        prediction = parse_json(raw)
        if not isinstance(prediction["ocr_text"], str):
            raise ValueError("Expected OCR text")
        fields, missing = suggestions(prediction, size_options)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        raise ValueError(f"{selected} returned unusable garment metadata. Retry extraction.") from None
    return dict(fields=fields, missing=missing, prediction=prediction, raw=raw,
                ocr_text=prediction["ocr_text"], source_positions=list(images),
                configuration={"provider": selected, "model": result.get("model", model)})
