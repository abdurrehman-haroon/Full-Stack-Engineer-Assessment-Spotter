"""Place search (autocomplete) limited to the United States."""

from __future__ import annotations

from urllib.parse import quote

from django.core.cache import cache

from .http import get_json
from .tz import timezone_at

OPEN_METEO_GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
MAX_RESULTS = 6
CACHE_SECONDS = 60 * 60 * 24


def _result(label: str, lat: float, lon: float) -> dict:
    return {"label": label, "lat": round(lat, 6), "lon": round(lon, 6), "timezone": timezone_at(lat, lon)}


def _open_meteo(query: str) -> list[dict]:
    """City-level search (no key). Results come ranked by population."""
    data = get_json(
        OPEN_METEO_GEOCODING_URL,
        params={"name": query, "count": MAX_RESULTS, "language": "en", "countryCode": "US", "format": "json"},
        timeout=8,
    )
    out = []
    for r in data.get("results") or []:
        label = ", ".join(p for p in (r.get("name"), r.get("admin1")) if p)
        out.append(_result(label, r["latitude"], r["longitude"]))
    return out


def search(query: str) -> list[dict]:
    query = query.strip()
    if len(query) < 2:
        return []
    key = f"geocode:{quote(query.lower())}"  # quoted: no spaces in cache keys
    cached = cache.get(key)
    if cached is not None:
        return cached
    results = _open_meteo(query)
    cache.set(key, results, CACHE_SECONDS)
    return results
