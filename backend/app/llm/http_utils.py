"""Shared HTTP helpers for REST-based adapters."""
from __future__ import annotations

from typing import Any

import httpx

from app.core.security import redact
from app.llm.base_provider import (
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)


def raise_for_status(resp: httpx.Response, provider: str) -> None:
    if resp.status_code < 400:
        return
    body = redact(resp.text[:800])
    if resp.status_code in (401, 403):
        raise ProviderAuthError(f"{provider}: authentication failed ({resp.status_code}): {body}", status_code=resp.status_code)
    if resp.status_code == 429:
        raise ProviderRateLimitError(f"{provider}: rate limited: {body}")
    if resp.status_code == 404:
        raise ProviderError(f"{provider}: not found (check model / deployment name): {body}", status_code=404)
    raise ProviderError(
        f"{provider}: HTTP {resp.status_code}: {body}",
        retryable=resp.status_code >= 500,
        status_code=resp.status_code,
    )


def request_json(
    method: str,
    url: str,
    provider: str,
    *,
    headers: dict[str, str] | None = None,
    json: Any = None,
    params: dict[str, str] | None = None,
    timeout: float = 60,
) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.request(method, url, headers=headers, json=json, params=params)
    except httpx.ConnectError as exc:
        raise ProviderUnavailableError(f"{provider}: cannot connect to {url.split('?')[0]}: {exc}", retryable=True) from exc
    except httpx.TimeoutException as exc:
        raise ProviderError(f"{provider}: request timed out after {timeout}s", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise ProviderError(f"{provider}: HTTP error: {redact(str(exc))}", retryable=True) from exc
    raise_for_status(resp, provider)
    try:
        return resp.json()
    except ValueError as exc:
        raise ProviderError(f"{provider}: invalid JSON response") from exc
