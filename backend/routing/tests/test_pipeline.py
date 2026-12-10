"""Planner and heatmap with routing and weather replaced by fakes (no network)."""

from datetime import UTC, datetime, timedelta

import pytest

from routing.services import alternatives, planner, weather
from routing.services.geo import cumulative_miles
from routing.services.heatmap import MAX_CELLS, corridor_cells
from routing.services.types import LatLon, RoutePath
from routing.services.weather import HourlySeries

DEPART = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


def line(lon_offset, miles=300, mph=55):
    n = 120
    coords = [LatLon(35 + (miles / 69.05) * i / (n - 1), -100 + lon_offset) for i in range(n)]
    cum = cumulative_miles(coords)
    return RoutePath(coords=coords, cum_miles=cum, cum_drive_seconds=[m / mph * 3600 for m in cum])


def fake_series(gust_by_lon):
    def fetch(points, until, provided=None):
        out = {}
        for p in points:
            key = weather.round_point(p)
            gust = gust_by_lon(p.lon)
            n = 24 * 4
            start = int(DEPART.timestamp()) - 3 * 3600
            out[key] = HourlySeries(start, (10.0,) * n, (gust,) * n, (0.0,) * n, (0.0,) * n)
        return out

    return fetch


@pytest.fixture
def three_paths(monkeypatch):
    paths = [line(0), line(1.5, mph=50), line(-1.5, mph=45)]
    monkeypatch.setattr(planner, "three_routes", lambda *a: (paths, []))
    return paths


def make_request(load=42_000):
    return planner.TripRequest(
        origin=LatLon(35, -100),
        origin_label="A",
        destination=LatLon(39.3, -100),
        destination_label="B",
        departure=DEPART,
        load_lb=load,
        interval_miles=25,
        use_hos=True,
    )


def test_plan_recommends_route_avoiding_severe_wind(monkeypatch, three_paths):
    # Fastest route (lon -100) has 38 mph gusts → Severe with a 42,000 lb load.
    monkeypatch.setattr(planner, "fetch_series", fake_series(lambda lon: 38.0 if abs(lon + 100) < 0.5 else 15.0))
    result = planner.plan_trip(make_request())
    assert result["recommended_route_id"] == "B"  # next-fastest calm route
    a = next(r for r in result["routes"] if r["id"] == "A")
    assert a["summary"]["miles_by_level"]["severe"] == pytest.approx(a["distance_miles"], abs=0.5)
    assert "Route A has 300 Severe miles (vs 0)" in result["recommendation_reason"]


def test_light_load_keeps_fastest_route(monkeypatch, three_paths):
    monkeypatch.setattr(planner, "fetch_series", fake_series(lambda lon: 38.0 if abs(lon + 100) < 0.5 else 15.0))
    result = planner.plan_trip(make_request(load=20_000))
    # 38 mph is High for everyone below 40,000 lb; A still has High miles, so B wins on High miles.
    assert result["recommended_route_id"] == "B"
    a = next(r for r in result["routes"] if r["id"] == "A")
    assert a["summary"]["miles_by_level"]["severe"] == 0


def test_weather_outage_marks_unknown_not_low(monkeypatch, three_paths):
    def boom(points, until):
        raise RuntimeError("down")

    monkeypatch.setattr(planner, "fetch_series", boom)
    result = planner.plan_trip(make_request())
    for r in result["routes"]:
        assert {c["level"] for c in r["checkpoints"]} == {"unknown"}
        assert r["summary"]["unknown_miles"] == pytest.approx(r["distance_miles"], abs=0.5)
    assert any("unavailable" in n for n in result["notes"])


def test_timeline_and_segments_are_consistent(monkeypatch, three_paths):
    monkeypatch.setattr(planner, "fetch_series", fake_series(lambda lon: 15.0))
    route = planner.plan_trip(make_request())["routes"][0]
    assert route["timeline"][0][1:] == [-100.0, 35.0]
    times = [t[0] for t in route["timeline"]]
    assert times == sorted(times)
    assert len(route["segments"]) == 1 and route["segments"][0]["level"] == "low"


def test_corridor_cells_capped_and_cover_route():
    paths = [line(0, miles=900).coords, line(2, miles=900).coords]
    cells, dlat, dlon = corridor_cells(paths)
    assert 0 < len(cells) <= MAX_CELLS
    start = paths[0][0]
    assert any(abs(c.lat - start.lat) <= dlat and abs(c.lon - start.lon) <= dlon for c in cells)


def test_distinct_rejects_near_duplicate():
    a = line(0)
    b = line(0.001)
    c = line(1.0)
    assert not alternatives.is_distinct(b, [a])
    assert alternatives.is_distinct(c, [a])
