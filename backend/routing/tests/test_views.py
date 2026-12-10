from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from routing.services import planner

DALLAS = {"label": "Dallas, TX", "lat": 32.7767, "lon": -96.797}
DENVER = {"label": "Denver, CO", "lat": 39.7392, "lon": -104.9903}


def local(hours_from_now: float) -> str:
    t = datetime.now(ZoneInfo("America/Chicago")) + timedelta(hours=hours_from_now)
    return t.strftime("%Y-%m-%dT%H:%M")


def payload(**overrides):
    body = {
        "origin": DALLAS,
        "destination": DENVER,
        "departure_local": local(2),
        "load_weight_lb": 40000,
        "interval_miles": 25,
    }
    body.update(overrides)
    return body


@pytest.mark.parametrize(
    "overrides, field",
    [
        ({"load_weight_lb": 80001}, "load_weight_lb"),
        ({"load_weight_lb": -1}, "load_weight_lb"),
        ({"interval_miles": 4}, "interval_miles"),
        ({"interval_miles": 101}, "interval_miles"),
        ({"departure_local": local(-3)}, "departure_local"),
        ({"departure_local": local(50)}, "departure_local"),
        ({"destination": {**DALLAS, "lat": 32.78}}, "non_field_errors"),
    ],
)
def test_plan_validation(client, overrides, field):
    response = client.post("/api/trips/plan/", payload(**overrides), content_type="application/json")
    assert response.status_code == 400
    assert field in response.json()


def test_plan_interprets_departure_in_origin_timezone(client, monkeypatch):
    captured = {}

    def fake_plan(req):
        captured["departure"] = req.departure
        return {"ok": True}

    monkeypatch.setattr("routing.views.plan_trip", fake_plan)
    dep = local(2)
    response = client.post("/api/trips/plan/", payload(departure_local=dep), content_type="application/json")
    assert response.status_code == 200
    assert str(captured["departure"].tzinfo) == "America/Chicago"
    assert captured["departure"].strftime("%Y-%m-%dT%H:%M") == dep


def test_plan_upstream_failure_is_502(client, monkeypatch):
    from routing.services.http import UpstreamError

    def boom(req):
        raise UpstreamError("routing down")

    monkeypatch.setattr("routing.views.plan_trip", boom)
    response = client.post("/api/trips/plan/", payload(), content_type="application/json")
    assert response.status_code == 502
    assert response.json()["detail"] == "routing down"


def test_geocode_short_query_returns_nothing(client):
    assert client.get("/api/geocode/?q=a").json() == {"results": []}


def test_heatmap_requires_routes(client):
    response = client.post(
        "/api/trips/heatmap/",
        {"routes": [], "start": "2026-12-11T12:00:00Z", "load_weight_lb": 1000},
        content_type="application/json",
    )
    assert response.status_code == 400


def test_plan_accepts_any_interval_in_range(client, monkeypatch):
    monkeypatch.setattr("routing.views.plan_trip", lambda req: {"interval": req.interval_miles})
    for miles in (5, 30, 100):
        response = client.post("/api/trips/plan/", payload(interval_miles=miles), content_type="application/json")
        assert response.status_code == 200
        assert response.json() == {"interval": miles}
