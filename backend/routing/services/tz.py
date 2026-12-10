"""Offline coordinate → IANA timezone lookup."""

from __future__ import annotations

from functools import lru_cache

from timezonefinder import TimezoneFinder


@lru_cache(maxsize=1)
def _finder() -> TimezoneFinder:
    return TimezoneFinder()


@lru_cache(maxsize=4096)
def _lookup(lat_r: float, lon_r: float) -> str:
    return _finder().timezone_at(lat=lat_r, lng=lon_r) or "UTC"


def timezone_at(lat: float, lon: float) -> str:
    return _lookup(round(lat, 2), round(lon, 2))
