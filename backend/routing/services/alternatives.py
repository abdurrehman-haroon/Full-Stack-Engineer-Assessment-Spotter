"""Guarantee up to three genuinely different route options.

Routing APIs often return only one or two alternatives on long trips. When
that happens we request detours through a via point offset sideways from the
fastest route's midpoint, and keep only detours that (a) mostly use different
roads and (b) are not absurdly slower.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

from .geo import bearing_deg, haversine_miles, offset_point, point_at
from .http import UpstreamError
from .osrm import fetch_routes
from .types import LatLon, RoutePath

TARGET_ROUTES = 3
MAX_OVERLAP = 0.75  # reject a route sharing more than 75% of its length with another
MAX_SLOWDOWN = 1.5  # reject a route more than 50% slower than the fastest
FALLBACK_SLOWDOWN = 2.0  # relaxed limit used only to reach three options
NEAR_DUPLICATE = 0.97  # never show two routes that are practically the same road
NEAR_MILES = 2.0
SAMPLE_STEP_MILES = 5.0


def _samples(path: RoutePath) -> list[LatLon]:
    n = max(2, int(path.distance_miles / SAMPLE_STEP_MILES))
    return [point_at(path.coords, path.cum_miles, path.distance_miles * i / n) for i in range(n + 1)]


def overlap_fraction(candidate: RoutePath, existing: RoutePath) -> float:
    """Share of the candidate's length lying within NEAR_MILES of ``existing``."""
    cand, ref = _samples(candidate), _samples(existing)
    near = 0
    for p in cand:
        # cheap bounding check before haversine
        if any(
            abs(p.lat - q.lat) < 0.05 and abs(p.lon - q.lon) < 0.06 and haversine_miles(p, q) <= NEAR_MILES
            for q in ref
        ):
            near += 1
    return near / len(cand)


def is_distinct(candidate: RoutePath, chosen: list[RoutePath]) -> bool:
    return all(overlap_fraction(candidate, c) <= MAX_OVERLAP for c in chosen)


def detour_vias(fastest: RoutePath, origin: LatLon, destination: LatLon) -> list[LatLon]:
    """Via points either side of the fastest route's midpoint, nearest first."""
    mid = point_at(fastest.coords, fastest.cum_miles, fastest.distance_miles / 2)
    straight = haversine_miles(origin, destination)
    base = min(120.0, max(20.0, 0.15 * straight))
    heading = bearing_deg(origin, destination)
    vias = []
    for scale in (1.0, 1.8):
        for side in (90, -90):
            vias.append(offset_point(mid, heading + side, base * scale))
    return vias


# Shared pool so detour requests that are no longer needed can finish in the
# background (and populate the cache) without blocking the response.
_DETOUR_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="detour")


def _fetch_detours(
    fastest: RoutePath, origin: LatLon, destination: LatLon
) -> Iterator[list[RoutePath]]:
    """Start every detour request at once, then yield results in via order (nearest first).

    The caller can stop iterating as soon as it has enough routes, so a trip
    that needs one detour waits for one, while a trip that needs all of them
    waits only as long as the slowest. A failed detour yields an empty list.
    """

    def one(via: LatLon) -> list[RoutePath]:
        try:
            return fetch_routes([origin, via, destination], alternatives=False)
        except UpstreamError:
            return []

    futures = [_DETOUR_POOL.submit(one, via) for via in detour_vias(fastest, origin, destination)]
    for future in futures:
        yield future.result()


def _max_overlap(candidate: RoutePath, chosen: list[RoutePath]) -> float:
    return max((overlap_fraction(candidate, c) for c in chosen), default=0.0)


def three_routes(origin: LatLon, destination: LatLon) -> tuple[list[RoutePath], list[str]]:
    """Return (routes sorted fastest first, notes for the UI).

    Pass 1 keeps only clearly different, reasonably fast routes. If that leaves
    fewer than three (e.g. a corridor with one real highway), pass 2 fills the
    gap with the most different remaining candidates, up to FALLBACK_SLOWDOWN.
    """
    routes = fetch_routes([origin, destination], alternatives=True)
    if not routes:
        raise UpstreamError("No drivable route found between these locations.")
    routes.sort(key=lambda r: r.drive_seconds)
    fastest = routes[0]
    candidates: list[RoutePath] = list(routes)

    def acceptable(r: RoutePath, chosen: list[RoutePath]) -> bool:
        return r.drive_seconds <= fastest.drive_seconds * MAX_SLOWDOWN and is_distinct(r, chosen)

    chosen: list[RoutePath] = []
    for r in routes:
        if len(chosen) < TARGET_ROUTES and acceptable(r, chosen):
            chosen.append(r)

    if len(chosen) < TARGET_ROUTES:
        for detours in _fetch_detours(fastest, origin, destination):
            for d in detours:
                d.label = d.label or "Detour"
                candidates.append(d)
                if len(chosen) < TARGET_ROUTES and acceptable(d, chosen):
                    chosen.append(d)
            if len(chosen) >= TARGET_ROUTES:
                break  # remaining detours finish in the background

    # Pass 2: relax the filters rather than show fewer than three options.
    relaxed = 0
    while len(chosen) < TARGET_ROUTES:
        pool = [
            (_max_overlap(c, chosen), c)
            for c in candidates
            if all(c is not x for x in chosen)
            and c.drive_seconds <= fastest.drive_seconds * FALLBACK_SLOWDOWN
        ]
        pool = [(o, c) for o, c in pool if o < NEAR_DUPLICATE]
        if not pool:
            break
        chosen.append(min(pool, key=lambda oc: (oc[0], oc[1].drive_seconds))[1])
        relaxed += 1

    chosen.sort(key=lambda r: r.drive_seconds)
    notes: list[str] = []
    for i, r in enumerate(chosen):
        rid = chr(ord("A") + i)
        if not r.label:
            r.label = "Fastest" if i == 0 else "Alternative"
        if r.label == "Detour":
            notes.append(f"Route {rid} is a generated detour (OSRM returned fewer alternatives).")
    if relaxed:
        notes.append(
            "Few distinct roads exist for this trip, so some options share much of their path "
            "or are notably slower."
        )
    if len(chosen) < TARGET_ROUTES:
        notes.append(f"Only {len(chosen)} distinct route(s) could be found for this trip.")
    return chosen, notes
