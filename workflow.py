"""Listing review rules for the shared workstation."""

CATEGORIES = (
    "top", "t-shirt", "bodysuit", "sweater/sweatshirt", "trousers/leggings",
    "shorts", "dress", "skirt", "outerwear", "other",
)


def validate_review(category: str, colors: list[str]) -> None:
    if category not in CATEGORIES:
        raise ValueError("Choose a category from the shop taxonomy.")
    if len(colors) > 2:
        raise ValueError("Choose up to two colors.")
