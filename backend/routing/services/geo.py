"""Small geometry helpers (pure functions, no dependencies)."""

from __future__ import annotations

import bisect
import math

from .types import LatLon

EARTH_RADIUS_MILES = 3958.8
METERS_PER_MILE = 1609.344


def haversine_miles(a: LatLon, b: LatLon) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(h)))


def cumulative_miles(coords: list[LatLon]) -> list[float]:
    out = [0.0]
    for prev, cur in zip(coords, coords[1:]):
        out.append(out[-1] + haversine_miles(prev, cur))
    return out


def interpolate_series(xs: list[float], ys: list[float], x: float) -> float:
    """Linear interpolation of y at x over a non-decreasing ``xs``, clamped at the ends."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect.bisect_right(xs, x)
    x0, x1 = xs[i - 1], xs[i]
    if x1 == x0:
        return ys[i]
    t = (x - x0) / (x1 - x0)
    return ys[i - 1] + t * (ys[i] - ys[i - 1])


def point_at(coords: list[LatLon], cum: list[float], value: float) -> LatLon:
    """Position at ``value`` along the polyline, where ``cum`` is a per-vertex cumulative measure."""
    if value <= cum[0]:
        return coords[0]
    if value >= cum[-1]:
        return coords[-1]
    i = bisect.bisect_right(cum, value)
    c0, c1 = cum[i - 1], cum[i]
    t = 0.0 if c1 == c0 else (value - c0) / (c1 - c0)
    a, b = coords[i - 1], coords[i]
    return LatLon(a.lat + t * (b.lat - a.lat), a.lon + t * (b.lon - a.lon))


def slice_polyline(coords: list[LatLon], cum: list[float], start: float, end: float) -> list[LatLon]:
    """Sub-polyline between two cumulative measures, with interpolated end points."""
    if end <= start:
        return [point_at(coords, cum, start)]
    out = [point_at(coords, cum, start)]
    i0 = bisect.bisect_right(cum, start)
    i1 = bisect.bisect_left(cum, end)
    out.extend(coords[i0:i1])
    out.append(point_at(coords, cum, end))
    return out


def simplify(coords: list[LatLon], tolerance_deg: float) -> list[LatLon]:
    """Ramer-Douglas-Peucker simplification (iterative, planar in degrees)."""
    n = len(coords)
    if n <= 2:
        return list(coords)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    tol2 = tolerance_deg * tolerance_deg
    while stack:
        first, last = stack.pop()
        a, b = coords[first], coords[last]
        dx, dy = b.lon - a.lon, b.lat - a.lat
        seg2 = dx * dx + dy * dy
        best_i, best_d2 = -1, tol2
        for i in range(first + 1, last):
            p = coords[i]
            if seg2 == 0:
                d2 = (p.lon - a.lon) ** 2 + (p.lat - a.lat) ** 2
            else:
                t = max(0.0, min(1.0, ((p.lon - a.lon) * dx + (p.lat - a.lat) * dy) / seg2))
                px, py = a.lon + t * dx, a.lat + t * dy
                d2 = (p.lon - px) ** 2 + (p.lat - py) ** 2
            if d2 > best_d2:
                best_i, best_d2 = i, d2
        if best_i != -1:
            keep[best_i] = True
            stack.append((first, best_i))
            stack.append((best_i, last))
    return [c for c, k in zip(coords, keep) if k]


def offset_point(origin: LatLon, bearing_deg: float, miles: float) -> LatLon:
    """Point ``miles`` away from ``origin`` along ``bearing_deg`` (great circle)."""
    d = miles / EARTH_RADIUS_MILES
    brg = math.radians(bearing_deg)
    lat1, lon1 = math.radians(origin.lat), math.radians(origin.lon)
    lat2 = math.asin(math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(brg))
    lon2 = lon1 + math.atan2(
        math.sin(brg) * math.sin(d) * math.cos(lat1), math.cos(d) - math.sin(lat1) * math.sin(lat2)
    )
    return LatLon(math.degrees(lat2), (math.degrees(lon2) + 540) % 360 - 180)


def bearing_deg(a: LatLon, b: LatLon) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlon = math.radians(b.lon - a.lon)
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360
