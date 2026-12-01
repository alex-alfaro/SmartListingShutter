"""Claid.ai background removal."""

from io import BytesIO
import json
import os
from tempfile import NamedTemporaryFile

import httpx
from PIL import Image

from sls.provider_errors import ProviderError
from sls.diagnostics import logger

from ..config import api_key
from .http import check_response, post


def claid_mask(frame, position):
    key = api_key("CLAID_API_KEY")
    image = BytesIO()
    frame.save(image, format="PNG")
    options = {
        "operations": {"background": {"remove": True, "color": "transparent"}},
        "output": {"format": "png"},
    }
    response = post(
        "Claid.ai",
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
        raise ProviderError("Claid.ai returned no valid cutout URL. Retry the capture.") from None
    try:
        download = httpx.get(url, timeout=90)
    except httpx.RequestError:
        raise ProviderError("Could not download the Claid.ai cutout. Retry the capture.") from None
    check_response("Claid.ai cutout download", download, (key, url))
    debug_dir = os.getenv("SLS_CLAID_DEBUG_DIR")
    if debug_dir:
        try:
            with NamedTemporaryFile(dir=debug_dir, prefix="claid-cutout-", suffix=".png", delete=False) as image_file:
                image_file.write(download.content)
            logger.info("Saved Claid.ai cutout to %s", image_file.name)
        except OSError as error:
            logger.warning("Could not save Claid.ai debug cutout: %s", error)
    with Image.open(BytesIO(download.content), formats=["PNG"]) as cutout:
        logger.info("Claid.ai cutout size=%s mode=%s", cutout.size, cutout.mode)
        if cutout.size != frame.size:
            raise ProviderError(f"Claid.ai returned a {cutout.width}×{cutout.height} cutout for a "
                                f"{frame.width}×{frame.height} capture.")
        if "A" not in cutout.getbands():
            raise ProviderError(f"Claid.ai returned a {cutout.mode} PNG without an alpha channel.")
        return cutout.getchannel("A")
