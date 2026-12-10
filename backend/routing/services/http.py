"""Shared HTTP session for third-party APIs."""

from __future__ import annotations

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class UpstreamError(Exception):
    """A third-party API failed or returned something unusable."""


class RateLimited(UpstreamError):
    """A third-party API refused the request because this server's quota is used up (HTTP 429)."""


def _build_session() -> requests.Session:
    session = requests.Session()
    # Retry brief server errors only. Never honour Retry-After or retry 429: a rate-limited API can
    # ask for an hour's wait, which would hang the request (and, past gunicorn's timeout, the worker).
    retry = Retry(
        total=2,
        backoff_factor=0.5,
        backoff_max=2,
        status_forcelist=(500, 502, 503, 504),
        respect_retry_after_header=False,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_maxsize=16)
    session.mount("https://", adapter)
    session.headers["User-Agent"] = "weather-aware-truck-routing/1.0"
    return session


_session = _build_session()


def get_json(url: str, params: dict | None = None, timeout: float | None = None):
    try:
        response = _session.get(url, params=params, timeout=timeout or settings.HTTP_TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise UpstreamError(f"Request to {url.split('?')[0]} failed: {exc}") from exc
    if response.status_code == 429:
        raise RateLimited(f"{url.split('?')[0]} rate-limited this server: {response.text[:200]}")
    if response.status_code >= 400:
        raise UpstreamError(
            f"{url.split('?')[0]} returned HTTP {response.status_code}: {response.text[:200]}"
        )
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamError(f"{url.split('?')[0]} returned invalid JSON") from exc
