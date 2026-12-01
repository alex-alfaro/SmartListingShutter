"""Claid.ai background removal."""

from io import BytesIO
import json

import httpx
from PIL import Image

from ..config import api_key
from .http import post


def claid_mask(frame, position):
    key = api_key("CLAID_API_KEY")
    image = BytesIO()
    frame.save(image, format="PNG")
    options = {
        "operations": {"background": {"remove": True, "color": "transparent"}},
        "output": {"format": "png"},
    }
    response = post(
        "https://api.claid.ai/v1/image/edit/upload",
        headers={"Authorization": f"Bearer {key}"},
        files={
            "file": ("frame.png", image.getvalue(), "image/png"),
            "data": (None, json.dumps(options), "application/json"),
        },
    )
    try:
        url = response.json()["data"]["output"]["tmp_url"]
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ValueError("Claid.ai returned no valid cutout URL. Retry the capture.") from None
    try:
        download = httpx.get(url, timeout=90)
    except httpx.RequestError:
        raise ValueError("Could not download the Claid.ai cutout. Retry the capture.") from None
    if not download.is_success:
        raise ValueError(f"Claid.ai cutout download returned HTTP {download.status_code}.")
    with Image.open(BytesIO(download.content), formats=["PNG"]) as cutout:
        if cutout.size != frame.size or "A" not in cutout.getbands():
            raise ValueError("Claid.ai returned a cutout without an aligned alpha channel.")
        return cutout.getchannel("A")
