"""Review schema and source-aware normalization for local metadata suggestions."""

import re

from sls.workflow import CATEGORIES, SIZES

FIELDS = ("category", "colors", "brand", "size", "patterns", "prints")
SIZE_OPTIONS = (*SIZES, "86/92", "98/104", "unknown")


def string_list(value, name, maximum=None):
    if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip() for v in value):
        raise ValueError(f"{name} must be a flat list of nonempty strings.")
    values = [v.strip() for v in value]
    if len({v.casefold() for v in values}) != len(values):
        raise ValueError(f"Remove duplicate {name} values.")
    if maximum is not None and len(values) > maximum:
        raise ValueError(f"Choose at most {maximum} {name} values.")
    return values


def size_array(value):
    """Accept historical scalar sizes at read and compatibility boundaries."""
    if isinstance(value, str):
        return [value.strip()] if value.strip() else ["unknown"]
    return value


def validate_metadata(category, colors, brand, size, patterns, prints):
    if category not in CATEGORIES:
        raise ValueError("Choose a category from the shop taxonomy.")
    colors = string_list(colors, "colors", 2)
    if not colors:
        raise ValueError("Choose one or two colors.")
    if not isinstance(brand, str):
        raise ValueError("Brand must be text.")
    size = string_list(size_array(size), "size")
    if not size or ("unknown" in size and len(size) > 1):
        raise ValueError("Choose sizes or unknown.")
    return dict(category=category, colors=colors, brand=brand.strip(), size=size,
                patterns=string_list(patterns, "patterns", 2), prints=string_list(prints, "prints"))


def match_sizes(text, options):
    # Normalize whitespace around ranges, retaining exact option spellings.
    text = re.sub(r"\s*[/–-]\s*", "/", text.casefold())
    matches = []
    for option in options:
        normalized = re.sub(r"\s*[/–-]\s*", "/", option.casefold())
        if option != "unknown" and re.search(r"(?<![\w/])" + re.escape(normalized) + r"(?![\w/])", text):
            matches.append(option)
    return matches or ["unknown"]


def suggestions(prediction, options):
    values, missing = {}, []
    for field in FIELDS:
        value = prediction.get(field)
        try:
            if field in ("colors", "patterns", "prints"):
                value = string_list(value, field, 2 if field != "prints" else None)
            elif field == "size":
                value = match_sizes(prediction.get("ocr_text") or "", options)
            elif not isinstance(value, str) or not value.strip():
                raise ValueError("Missing text")
            if field == "category" and value not in CATEGORIES:
                raise ValueError("Unknown category")
        except (ValueError, TypeError):
            value = None
        values[field] = value
        if value is None or value == "unknown" or value == ["unknown"] or (field == "colors" and not value):
            missing.append(field)
    return values, missing


def corrections(final, original):
    fields = []
    for key in FIELDS:
        before, after = original.get(key), final[key]
        if isinstance(before, list) and isinstance(after, list):
            before, after = sorted(before), sorted(after)
        if before != after:
            fields.append(key)
    return dict(count=len(fields), fields=fields)
