"""Routing via the public OSRM server, normalised to :class:`RoutePath`.

OSRM uses a car profile, so per-segment durations are capped at truck speed.
Responses are cached; OSRM ignores departure time and vehicle weight, so the
cache key is just the waypoints.
"""

from __future__ import annotations

from django.core.cache import cache

from .geo import cumulative_miles
from .http import UpstreamError, get_json
from .types import LatLon, RoutePath

OSRM_URL = "https://router.project-osrm.org/route/v1/driving/"
TRUCK_MAX_MPH = 65.0
ROUTES_CACHE_SECONDS = 60 * 15


def _apply_truck_speed_cap(cum_miles: list[float], seg_seconds: list[float]) -> list[float]:
    """Cumulative drive time with no segment driven faster than TRUCK_MAX_MPH."""
    cum = [0.0]
    for i, secs in enumerate(seg_seconds):
        miles = cum_miles[i + 1] - cum_miles[i]
        cum.append(cum[-1] + max(secs, miles / TRUCK_MAX_MPH * 3600))
    return cum


def _parse_route(route: dict) -> RoutePath:
    pts = [LatLon(lat, lon) for lon, lat in route["geometry"]["coordinates"]]
    cum_miles = cumulative_miles(pts)
    seg_secs = [d for leg in route["legs"] for d in leg["annotation"]["duration"]]
    if len(seg_secs) != len(pts) - 1:
        # Fallback: spread the total duration proportionally to distance.
        total, dist = route["duration"], cum_miles[-1] or 1.0
        seg_secs = [total * (cum_miles[i + 1] - cum_miles[i]) / dist for i in range(len(pts) - 1)]
    summary = ", ".join(leg["summary"] for leg in route["legs"] if leg.get("summary"))
    return RoutePath(
        coords=pts,
        cum_miles=cum_miles,
        cum_drive_seconds=_apply_truck_speed_cap(cum_miles, seg_secs),
        label=summary,
    )


def routes_cache_key(waypoints: list[LatLon], alternatives: bool) -> str:
    """Coordinates rounded to 4 decimals (~11 m)."""
    points = ";".join(f"{p.lat:.4f},{p.lon:.4f}" for p in waypoints)
    return f"routes:osrm:{int(alternatives)}:{points}"


def fetch_routes(waypoints: list[LatLon], alternatives: bool) -> list[RoutePath]:
    """Routes through ``waypoints`` (cached for 15 minutes; failures are not cached)."""
    key = routes_cache_key(waypoints, alternatives)
    cached = cache.get(key)
    if cached is not None:
        return cached
    coords = ";".join(f"{p.lon:.6f},{p.lat:.6f}" for p in waypoints)
    data = get_json(
        OSRM_URL + coords,
        params={
            "alternatives": "3" if alternatives else "false",
            "overview": "full",
            "geometries": "geojson",
            "annotations": "duration",
            "steps": "false",
        },
    )
    if data.get("code") != "Ok":
        raise UpstreamError(f"OSRM: {data.get('message') or data.get('code')}")
    routes = [_parse_route(r) for r in data.get("routes", [])]
    cache.set(key, routes, ROUTES_CACHE_SECONDS)
    return routes
