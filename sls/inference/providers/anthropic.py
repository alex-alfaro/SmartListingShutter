"""Anthropic Messages vision adapter."""

import os

from sls.provider_errors import ProviderError
from ..config import api_key
from .http import post


def predict(prompt, views):
    key = api_key("ANTHROPIC_API_KEY")
    model = os.getenv("SLS_METADATA_MODEL") or "claude-sonnet-4-6"
    content = [{"type": "text", "text": prompt}]
    for position, pixels in views:
        content.append({"type": "text", "text": position})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": pixels}})
    response = post("Anthropic", "https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                    json={"model": model, "messages": [{"role": "user", "content": content}], "max_tokens": 1024})
    try:
        result = response.json()
        raw = "".join(block["text"] for block in result["content"] if block["type"] == "text")
        return raw, result.get("model", model)
    except (ValueError, KeyError, TypeError):
        raise ProviderError("anthropic returned unusable garment metadata. Retry extraction.") from None
