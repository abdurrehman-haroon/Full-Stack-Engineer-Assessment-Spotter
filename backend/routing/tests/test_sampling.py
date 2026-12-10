from datetime import UTC, datetime, timedelta

import pytest

from routing.services.geo import cumulative_miles
from routing.services.sampling import (
    build_checkpoints,
    build_stops,
    checkpoint_miles,
    segment_bounds,
)
from routing.services.types import LatLon, RoutePath

DEPART = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def straight_path(miles: float, mph: float = 50.0, n: int = 200) -> RoutePath:
    """A due-north line starting in Kansas; speed is uniform."""
    deg = miles / 69.05
    coords = [LatLon(37.0 + deg * i / (n - 1), -98.0) for i in range(n)]
    cum = cumulative_miles(coords)
    return RoutePath(coords=coords, cum_miles=cum, cum_drive_seconds=[m / mph * 3600 for m in cum])


def test_checkpoint_miles_regular():
    assert checkpoint_miles(100, 25) == [0, 25, 50, 75, 100]


def test_checkpoint_miles_merges_tiny_tail():
    # 102 mi: a 2-mile tail would put two checkpoints almost together.
    assert checkpoint_miles(102, 25) == [0, 25, 50, 75, 102]


def test_checkpoint_miles_keeps_real_tail():
    assert checkpoint_miles(112, 25) == [0, 25, 50, 75, 100, 112]


def test_segment_bounds_cover_route_exactly():
    miles = [0, 25, 50, 62]
    bounds = segment_bounds(miles)
    assert bounds == [(0, 12.5), (12.5, 37.5), (37.5, 56), (56, 62)]
    assert sum(e - s for s, e in bounds) == pytest.approx(62)


def test_eta_follows_drive_time():
    path = straight_path(100, mph=50)
    cps = build_checkpoints(path, DEPART, 25, use_hos=False)
    assert [round(c.mile) for c in cps] == [0, 25, 50, 75, 100]
    assert cps[2].eta == pytest.approx(DEPART + timedelta(hours=1), abs=timedelta(seconds=30))
    assert cps[-1].eta - DEPART == pytest.approx(timedelta(hours=2), abs=timedelta(seconds=30))
    assert cps[0].timezone == "America/Chicago"


def test_eta_includes_hos_rest():
    path = straight_path(600, mph=50)  # 12 h of driving
    cps = build_checkpoints(path, DEPART, 50, use_hos=True)
    last = cps[-1]
    # 12 h driving + 30 min break + 10 h rest
    assert last.eta - DEPART == pytest.approx(timedelta(hours=22.5), abs=timedelta(minutes=1))
    stops = build_stops(path, DEPART, use_hos=True)
    assert [s.kind for s in stops] == ["break", "rest"]
    assert stops[0].mile == pytest.approx(400, abs=1)
    assert stops[1].mile == pytest.approx(550, abs=1)
