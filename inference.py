"""Deterministic sample garment for the A4-5 demo."""

from dataclasses import dataclass

from PIL import Image, ImageDraw


@dataclass
class Prediction:
    mask: Image.Image
    category: str
    colors: tuple[str, ...]


def sample():
    size = (320, 288)
    mask = Image.new("L", size)
    outline = [(104, 42), (62, 60), (24, 113), (69, 139), (88, 117),
               (88, 249), (232, 249), (232, 117), (251, 139), (296, 113),
               (258, 60), (216, 42), (186, 54), (134, 54)]
    ImageDraw.Draw(mask).polygon(outline, fill=255)
    fabric = Image.new("RGB", size, "#346aa2")
    ImageDraw.Draw(fabric).rectangle((0, 141, 320, 160), fill="white")
    frame = Image.new("RGB", size, "#efe4d4")
    frame.paste(fabric, mask=mask)
    return frame, mask


def predict(frame):
    reference, mask = sample()
    if frame.size != reference.size or frame.tobytes() != reference.tobytes():
        raise ValueError("This demo recognizes only the sample T-shirt. Use the sample PNG and retry.")
    return Prediction(mask, "t-shirt", ("blue", "white"))
