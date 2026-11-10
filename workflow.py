"""Listing review rules for the shared workstation."""

from dataclasses import dataclass, field, replace
from uuid import uuid4

from PIL import Image

CATEGORIES = (
    "top", "t-shirt", "bodysuit", "sweater/sweatshirt", "trousers/leggings",
    "shorts", "dress", "skirt", "outerwear", "other",
)


def validate_review(category: str, colors: list[str]) -> None:
    if category not in CATEGORIES:
        raise ValueError("Choose a category from the shop taxonomy.")
    if len(colors) > 2:
        raise ValueError("Choose up to two colors.")

@dataclass(frozen=True)
class Review:
    image: Image.Image
    original_category: str
    original_colors: tuple[str, ...]
    category: str
    colors: tuple[str, ...]
    id: str = field(default_factory=lambda: str(uuid4()))


def snap(frame, predict):
    if frame.width * frame.height > 4_000_000:
        raise ValueError("Use an image of at most 4 megapixels.")
    frozen = frame.convert("RGB")
    result = predict(frozen)
    if not hasattr(result, "mask"):
        result = next(iter(result), None)
    if result is None:
        raise ValueError("No garment detected. Retry or discard and snap again.")
    mask = result.mask
    if mask.mode != "L" or mask.size != frozen.size or mask.getextrema() != (0, 255):
        raise ValueError("The mask is unusable. Retry with the sample.")
    cutout = frozen.convert("RGBA")
    cutout.putalpha(mask)
    validate_review(result.category, list(result.colors))
    return Review(cutout, result.category, result.colors, result.category, result.colors)


def edit(review, category, colors):
    validate_review(category, colors)
    return replace(review, category=category, colors=tuple(colors))


def confirm(review, session_id, storage):
    if review is None:
        raise ValueError("Click Snap first.")
    validate_review(review.category, list(review.colors))
    return storage.save(review, session_id)


# Insertion order drives the capture sequence and the gallery.
POSITIONS = {
    "front": ("Front", "Lay flat, neckline up"),
    "label": ("Label", "Fill the frame with the label"),
    "back": ("Back", "Turn the garment over"),
}

BRANDS = ("C&A", "H&M", "Lupilu", "Name It", "Next", "s.Oliver", "Steiff",
          "Sterntaler", "Topomini", "Topolino", "Zara Kids")
SIZES = tuple(str(cm) for cm in range(44, 177, 6))
COLORS = ("black", "white", "grey", "beige", "brown", "red", "orange", "yellow",
          "green", "blue", "navy", "purple", "pink", "multicolor")
