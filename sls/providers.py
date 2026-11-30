"""Server-side selection of the capture studio's two inference backends."""

import base64
from io import BytesIO
import json
import os

import httpx
from PIL import Image

from sls import inference, local_inference
from sls.metadata import suggestions
from sls.metadata_models import PROMPT, parse_json, prepare_cutout
from sls.workflow import CATEGORIES


def provider(stage):
    setting = f"SLS_{stage}_PROVIDER"
    selected = os.getenv(setting, "local").strip().lower()
    choices = {"BACKGROUND": ("local", "photoroom"), "METADATA": ("local", "openai", "anthropic")}
    if selected not in choices[stage]:
        raise ValueError(f"{setting} must be one of {', '.join(choices[stage])}.")
    return selected


def api_key(name):
    key = os.getenv(name, "").strip()
    if not key:
        raise ValueError(f"Set {name} in the server environment and restart the studio.")
    return key


def post(url, **kwargs):
    try:
        response = httpx.post(url, timeout=90, **kwargs)
    except httpx.RequestError:
        raise ValueError("Could not reach the inference provider. Check the connection and retry.") from None
    if not response.is_success:
        raise ValueError(f"Inference provider returned HTTP {response.status_code}. Check credentials, quota and model settings.")
    return response


def photoroom_mask(frame, position):
    key = api_key("PHOTOROOM_API_KEY")
    image = BytesIO()
    frame.save(image, format="PNG")
    response = post("https://sdk.photoroom.com/v1/segment", headers={"x-api-key": key},
                    files={"image_file": ("frame.png", image.getvalue(), "image/png")},
                    data={"format": "png", "size": "full", "crop": "false"})
    with Image.open(BytesIO(response.content), formats=["PNG"]) as cutout:
        if cutout.size != frame.size or "A" not in cutout.getbands():
            raise ValueError("Photoroom returned a cutout without an aligned alpha channel.")
        return cutout.getchannel("A")


def segment_png(frame, position):
    if provider("BACKGROUND") == "local":
        return local_inference.segment_png(frame, position)
    return inference.segment_png(frame, position, backend=photoroom_mask)


def extract_metadata(images, size_options):
    selected = provider("METADATA")
    if selected == "local":
        return local_inference.extract_metadata(images, size_options)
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
