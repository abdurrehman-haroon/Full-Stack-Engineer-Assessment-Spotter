"""OSRM parsing, routing cache and parallel detour fetching (no network)."""

import threading
import time

import pytest
from django.core.cache import cache

from routing.services import alternatives, osrm
from routing.services.http import UpstreamError
from routing.services.types import LatLon, RoutePath

A, B = LatLon(32.7767, -96.797), LatLon(39.7392, -104.9903)

# A 2-segment OSRM-shaped response: each segment ~6.9 mi; first driven in 60 s (car, ~414 mph — absurd),
# second in 600 s (~41 mph).
OSRM_RESPONSE = {
    "code": "Ok",
    "routes": [
        {
            "duration": 660,
            "geometry": {"coordinates": [[-98.0, 37.0], [-98.0, 37.1], [-98.0, 37.2]]},
            "legs": [{"summary": "I 35", "annotation": {"duration": [60, 600]}}],
        }
    ],
}


def tiny_path() -> RoutePath:
    return RoutePath(coords=[A, B], cum_miles=[0.0, 700.0], cum_drive_seconds=[0.0, 40000.0])


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def fake_osrm(monkeypatch):
    calls = {"n": 0, "fail": False}

    def get_json(url, params=None, timeout=None):
        calls["n"] += 1
        if calls["fail"]:
            raise UpstreamError("down")
        return OSRM_RESPONSE

    monkeypatch.setattr(osrm, "get_json", get_json)
    return calls


def test_parse_caps_segments_at_truck_speed(fake_osrm):
    [route] = osrm.fetch_routes([A, B], alternatives=True)
    seg_miles = route.cum_miles[1]
    assert route.label == "I 35"
    # First segment raised to 65 mph; second (slower than 65 mph) kept as is.
    assert route.cum_drive_seconds[1] == pytest.approx(seg_miles / 65 * 3600)
    assert route.cum_drive_seconds[2] - route.cum_drive_seconds[1] == pytest.approx(600)


def test_repeat_request_is_served_from_cache(fake_osrm):
    first = osrm.fetch_routes([A, B], alternatives=True)
    second = osrm.fetch_routes([A, B], alternatives=True)
    assert fake_osrm["n"] == 1
    assert second[0].cum_miles == first[0].cum_miles
    assert second[0] is not first[0]  # cached copies can be mutated safely


def test_cache_key_depends_on_points_and_alternatives():
    k = osrm.routes_cache_key
    assert k([A, B], True) == k([LatLon(32.77671, -96.79701), B], True)  # ~1 m apart
    assert k([A, B], True) != k([A, B], False)
    assert k([A, B], True) != k([B, A], True)


def test_failures_are_not_cached(fake_osrm):
    fake_osrm["fail"] = True
    for _ in range(2):
        with pytest.raises(UpstreamError):
            osrm.fetch_routes([A, B], alternatives=True)
    assert fake_osrm["n"] == 2


def test_detours_run_in_parallel_and_keep_order(monkeypatch):
    vias = [LatLon(35, -100 + i) for i in range(4)]
    monkeypatch.setattr(alternatives, "detour_vias", lambda *a: vias)
    active, peak = 0, 0
    lock = threading.Lock()

    def fake_fetch(waypoints, alternatives):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        via = waypoints[1]
        if via.lon == -98:
            raise UpstreamError("this detour failed")
        return [RoutePath(coords=[A, via, B], cum_miles=[0, 1, 2], cum_drive_seconds=[0, 1, 2])]

    monkeypatch.setattr(alternatives, "fetch_routes", fake_fetch)
    results = list(alternatives._fetch_detours(tiny_path(), A, B))
    assert peak == 4  # all four requests were in flight together
    assert [r[0].coords[1].lon if r else None for r in results] == [-100, -99, None, -97]


def test_first_detour_returns_without_waiting_for_slower_ones(monkeypatch):
    vias = [LatLon(35, -100), LatLon(35, -99)]
    monkeypatch.setattr(alternatives, "detour_vias", lambda *a: vias)

    def fake_fetch(waypoints, alternatives):
        time.sleep(0.02 if waypoints[1].lon == -100 else 0.5)
        return [tiny_path()]

    monkeypatch.setattr(alternatives, "fetch_routes", fake_fetch)
    started = time.perf_counter()
    first = next(alternatives._fetch_detours(tiny_path(), A, B))
    assert first and time.perf_counter() - started < 0.3


def test_http_client_never_waits_on_rate_limits():
    from routing.services import http

    retry = http._session.get_adapter("https://example.com").max_retries
    assert 429 not in retry.status_forcelist
    assert retry.respect_retry_after_header is False
    assert retry.backoff_max <= 2
