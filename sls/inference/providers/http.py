"""HTTP transport for external inference."""

import re

import httpx

from sls.provider_errors import ProviderError


def check_response(provider, response, secrets=()):
    if response.is_success:
        return
    try:
        body = response.json()
    except ValueError:
        body = {}
    detail = body.get("error", body) if isinstance(body, dict) else {}
    if not isinstance(detail, dict):
        detail = {}
    parts = [f"{provider} returned HTTP {response.status_code}."]
    code = detail.get("code") or detail.get("error_code") or detail.get("type")
    message = detail.get("message") or detail.get("error_message")
    for value in (code, message):
        if isinstance(value, (str, int)) and value:
            value = str(value)
            for secret in secrets:
                if secret:
                    value = value.replace(secret, "[redacted]")
            value = re.sub(r"(?:https?://|data:|sk-)[^\s]+", "[redacted]", value)
            parts.append(" ".join(value.split())[:400])
    if code == "insufficient_quota":
        parts.append("Check API billing and available quota before retrying.")
    elif response.status_code == 429:
        delay = response.headers.get("retry-after", "")
        if re.fullmatch(r"[0-9]{1,9}", delay):
            parts.append(f"Retry after {delay} seconds.")
        else:
            parts.append("Check provider limits before retrying.")
    elif response.status_code == 401:
        parts.append("Check the API key configured on the server.")
    raise ProviderError(" ".join(parts))


def post(provider, url, **kwargs):
    try:
        response = httpx.post(url, timeout=90, **kwargs)
    except httpx.TimeoutException:
        raise ProviderError(f"{provider} request timed out.") from None
    except httpx.RequestError:
        raise ProviderError(f"Could not reach {provider}. Check the connection and retry.") from None
    headers = kwargs["headers"]
    check_response(provider, response, (headers.get("Authorization", "").removeprefix("Bearer "),
                                        headers.get("x-api-key")))
    return response
