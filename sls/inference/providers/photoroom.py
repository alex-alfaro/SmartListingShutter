"""Photoroom background removal."""

from io import BytesIO

from PIL import Image

from ..config import api_key
from .http import post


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
