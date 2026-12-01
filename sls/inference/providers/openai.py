"""OpenAI Chat Completions vision adapter."""

import os

from sls.provider_errors import ProviderError
from ..config import api_key
from .http import post


def predict(prompt, views):
    key = api_key("OPENAI_API_KEY")
    model = os.getenv("SLS_METADATA_MODEL") or "gpt-4.1-mini"
    content = [{"type": "text", "text": prompt}]
    for position, pixels in views:
        content.append({"type": "text", "text": position})
        content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + pixels}})
    response = post("OpenAI", "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json={"model": model, "messages": [{"role": "user", "content": content}],
                          "response_format": {"type": "json_object"}, "store": False})
    try:
        result = response.json()
        return result["choices"][0]["message"]["content"], result.get("model", model)
    except (ValueError, KeyError, TypeError, IndexError):
        raise ProviderError("openai returned unusable garment metadata. Retry extraction.") from None
