"""Browser weather fallback: server rate-limited → 428 with points → retry with forecasts (no network)."""

from datetime import UTC, datetime, timedelta

import pytest
from django.core.cache import cache

from routing.services import planner, weather
from routing.services.http import RateLimited
from routing.services.types import LatLon
from routing.tests.test_pipeline import line
from routing.tests.test_views import payload

HOUR0 = int(datetime.now(UTC).replace(minute=0, second=0, microsecond=0).timestamp()) - 3 * 3600


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def rate_limited(monkeypatch):
    """The server's own weather requests are always refused with HTTP 429."""
    calls = {"n": 0}

    def get_json(url, params=None, timeout=None):
        calls["n"] += 1
        raise RateLimited("Daily API request limit exceeded")

    monkeypatch.setattr(weather, "get_json", get_json)
    return calls


@pytest.fixture
def fake_routes(monkeypatch):
    paths = [line(0), line(1.5, mph=50), line(-1.5, mph=45)]
    monkeypatch.setattr(planner, "three_routes", lambda *a: (paths, []))


def browser_items(points, gust=10.0, hours=96):
    """What the frontend sends back: Open-Meteo hourly arrays per requested point."""
    return [
        {
            "point": p,
            "hourly": {
                "time": [HOUR0 + i * 3600 for i in range(hours)],
                "wind_speed_10m": [5.0] * hours,
                "wind_gusts_10m": [gust] * hours,
                "rain": [0.0] * hours,
                "snowfall": [0.0] * hours,
            },
        }
        for p in points
    ]


def test_rate_limit_asks_client_for_points(rate_limited):
    pts = [LatLon(35.001, -100.004), LatLon(35.5, -100)]
    with pytest.raises(weather.WeatherNeeded) as info:
        weather.fetch_series(pts, HOUR0 + 30 * 3600)
    need = info.value
    assert sorted(need.points) == sorted([(35.0, -100.0), (35.5, -100.0)])
    body = need.as_response()
    assert body["code"] == "weather_needed"
    assert body["url"] == "https://api.open-meteo.com/v1/forecast"  # public API, not the server's URL
    assert body["params"]["wind_speed_unit"] == "mph"
    assert body["params"]["precipitation_unit"] == "inch"
    assert body["params"]["forecast_days"] == need.days


def test_provided_weather_is_used_without_any_request(rate_limited):
    provided = weather.parse_provided(browser_items([[35.0, -100.0]], gust=40.0))
    out = weather.fetch_series([LatLon(35.0, -100.0)], HOUR0 + 30 * 3600, provided)
    assert rate_limited["n"] == 0
    assert out[(35.0, -100.0)].at(HOUR0 + 3600).gust_mph == 40.0


def test_points_missing_from_provided_weather_are_left_unknown(rate_limited):
    out = weather.fetch_series([LatLon(36.0, -100.0)], HOUR0 + 30 * 3600, provided={})
    assert out == {} and rate_limited["n"] == 0


@pytest.mark.parametrize(
    "items",
    [
        [{"point": [35, -100]}],  # no hourly data
        [{"point": [35], "hourly": {}}],  # bad point
        [{**browser_items([[35, -100]])[0], "hourly": {**browser_items([[35, -100]])[0]["hourly"], "rain": [0.0]}}],
        [{**browser_items([[35, -100]])[0], "hourly": {**browser_items([[35, -100]])[0]["hourly"], "rain": ["x"] * 96}}],
        browser_items([[35, -100]], hours=16 * 24 + 1),  # longer than any forecast
    ],
)
def test_malformed_browser_weather_is_rejected(items):
    with pytest.raises(ValueError):
        weather.parse_provided(items)


def test_plan_round_trip_through_the_browser(client, rate_limited, fake_routes):
    first = client.post("/api/trips/plan/", payload(), content_type="application/json")
    assert first.status_code == 428
    need = first.json()
    assert need["code"] == "weather_needed" and need["points"]

    # Strong gusts everywhere → every checkpoint is rated (none Unknown).
    second = client.post(
        "/api/trips/plan/",
        payload(weather=browser_items(need["points"], gust=38.0)),
        content_type="application/json",
    )
    assert second.status_code == 200
    plan = second.json()
    levels = {cp["level"] for r in plan["routes"] for cp in r["checkpoints"]}
    # 38 mph gusts → High. The load is exactly 40,000 lb, and the load rule needs *over* 40,000.
    assert levels == {"high"}
    assert all(r["summary"]["unknown_miles"] == 0 for r in plan["routes"])
    assert rate_limited["n"] == len(range(0, len(need["points"]), weather.BATCH_SIZE))


def test_browser_weather_is_not_cached_for_other_clients(client, rate_limited, fake_routes):
    need = client.post("/api/trips/plan/", payload(), content_type="application/json").json()
    client.post("/api/trips/plan/", payload(weather=browser_items(need["points"])), content_type="application/json")
    again = client.post("/api/trips/plan/", payload(), content_type="application/json")
    assert again.status_code == 428


def test_browser_that_also_fails_gets_an_unknown_plan(client, rate_limited, fake_routes):
    response = client.post("/api/trips/plan/", payload(weather=[]), content_type="application/json")
    assert response.status_code == 200
    assert all(cp["level"] == "unknown" for r in response.json()["routes"] for cp in r["checkpoints"])


def test_heatmap_round_trip_through_the_browser(client, rate_limited):
    body = {
        "routes": [[[-100.0, 35.0], [-100.0, 36.0]]],
        "start": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        "load_weight_lb": 30000,
    }
    first = client.post("/api/trips/heatmap/", body, content_type="application/json")
    assert first.status_code == 428
    points = first.json()["points"]
    second = client.post(
        "/api/trips/heatmap/",
        {**body, "weather": browser_items(points, gust=27.0)},
        content_type="application/json",
    )
    assert second.status_code == 200
    heat = second.json()
    assert len(heat["cells"]) == len(points)
    assert set(heat["risk"][0]) == {1}  # 27 mph gusts → Moderate everywhere


def test_malformed_weather_is_a_400(client):
    bad = payload(weather=[{"point": [35, -100], "hourly": {"time": [1]}}])
    response = client.post("/api/trips/plan/", bad, content_type="application/json")
    assert response.status_code == 400
    assert "weather" in response.json()
