"""HTTP transport for external inference."""

import httpx


def post(url, **kwargs):
    try:
        response = httpx.post(url, timeout=90, **kwargs)
    except httpx.RequestError:
        raise ValueError("Could not reach the inference provider. Check the connection and retry.") from None
    if not response.is_success:
        raise ValueError(f"Inference provider returned HTTP {response.status_code}. Check credentials, quota and model settings.")
    return response
