"""Server-side provider settings."""

import os

from sls.provider_errors import ProviderError


def provider(stage):
    setting = f"SLS_{stage}_PROVIDER"
    selected = os.getenv(setting, "local").strip().lower()
    choices = {"BACKGROUND": ("local", "claid"), "METADATA": ("local", "openai", "anthropic")}
    if selected not in choices[stage]:
        raise ValueError(f"{setting} must be one of {', '.join(choices[stage])}.")
    return selected


def api_key(name):
    key = os.getenv(name, "").strip()
    if not key:
        raise ProviderError(f"Set {name} in the server environment and restart the studio.")
    return key
