"""Trip planning pipeline: routes → checkpoints → weather → risk → recommendation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from . import hos
from .alternatives import three_routes
from .geo import point_at, simplify, slice_polyline
from .recommend import explain, rank, summarize
from .risk import assess
from .sampling import arrival_time, build_checkpoints, build_stops, mile_at_drive_seconds
from .types import Checkpoint, LatLon, PlannedRoute, RoutePath
from .tz import timezone_at
from .weather import HourlySeries, WeatherNeeded, fetch_series, round_point, sample_for_eta

GEOMETRY_TOLERANCE_DEG = 0.0008  # ~80 m; keeps payloads small without visible change
TIMELINE_STEP = timedelta(minutes=10)
TIMELINE_MAX = timedelta(hours=49)


@dataclass(frozen=True)
class TripRequest:
    origin: LatLon
    origin_label: str
    destination: LatLon
    destination_label: str
    departure: datetime  # timezone-aware
    load_lb: float
    interval_miles: int
    use_hos: bool
    # Forecasts fetched by the browser when the server is rate-limited (see weather.py).
    weather: dict[tuple[float, float], HourlySeries] | None = None


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _lonlat(points: list[LatLon]) -> list[list[float]]:
    return [[round(p.lon, 5), round(p.lat, 5)] for p in points]


def _apply_weather(
    routes: list[PlannedRoute], load_lb: float, provided: dict[tuple[float, float], HourlySeries] | None
) -> bool:
    """Attach weather + risk to every checkpoint. Returns False if weather was unavailable."""
    checkpoints = [cp for r in routes for cp in r.checkpoints]
    until = max(cp.eta for cp in checkpoints).timestamp() + 3600
    try:
        series = fetch_series([cp.position for cp in checkpoints], until, provided)
    except WeatherNeeded:
        raise  # the view asks the browser to fetch the forecasts
    except Exception:  # noqa: BLE001 — never fail the plan because weather is down
        series = {}
    for cp in checkpoints:
        sample, _ = sample_for_eta(series.get(round_point(cp.position)), cp.eta.timestamp())
        cp.weather = sample
        if sample is None:
            cp.level, cp.reasons = None, ("No forecast data for this place and time",)
        else:
            result = assess(sample, load_lb)
            cp.level, cp.reasons = result.level, result.reasons
    return bool(series)


def _segments(path: RoutePath, checkpoints: list[Checkpoint]) -> list[dict]:
    """Route geometry split into runs of equal risk level (for colouring the line)."""
    runs: list[tuple[str, float, float]] = []
    for cp in checkpoints:
        key = cp.level.key if cp.level is not None else "unknown"
        if runs and runs[-1][0] == key:
            runs[-1] = (key, runs[-1][1], cp.segment_end_mile)
        else:
            runs.append((key, cp.segment_start_mile, cp.segment_end_mile))
    return [
        {
            "level": key,
            "coordinates": _lonlat(
                simplify(slice_polyline(path.coords, path.cum_miles, start, end), GEOMETRY_TOLERANCE_DEG)
            ),
        }
        for key, start, end in runs
    ]


def _timeline(route: PlannedRoute, use_hos: bool) -> list[list[float]]:
    """Truck position every 10 minutes: [unix, lon, lat]."""
    out = []
    end = min(route.arrival, route.departure + TIMELINE_MAX)
    t = route.departure
    while True:
        elapsed = (t - route.departure).total_seconds()
        mile = mile_at_drive_seconds(route.path, hos.drive_seconds_at_elapsed(elapsed, use_hos))
        p = point_at(route.path.coords, route.path.cum_miles, mile)
        out.append([int(t.timestamp()), round(p.lon, 5), round(p.lat, 5)])
        if t >= end:
            break
        t = min(t + TIMELINE_STEP, end)
    return out


def _checkpoint_dict(cp: Checkpoint) -> dict:
    w = cp.weather
    return {
        "mile": round(cp.mile, 1),
        "position": [round(cp.position.lon, 5), round(cp.position.lat, 5)],
        "eta": _iso(cp.eta),
        "timezone": cp.timezone,
        "segment_miles": round(cp.segment_miles, 1),
        "level": cp.level.key if cp.level is not None else "unknown",
        "reasons": list(cp.reasons),
        "weather": None
        if w is None
        else {
            "wind_mph": round(w.wind_mph, 1),
            "gust_mph": round(w.gust_mph, 1),
            "rain_in_hr": round(w.rain_in_hr, 3),
            "snow_in_hr": round(w.snow_in_hr, 3),
        },
    }


def _route_dict(route: PlannedRoute, use_hos: bool) -> dict:
    s = route.summary
    assert s is not None
    return {
        "id": route.id,
        "label": route.path.label,
        "distance_miles": round(route.path.distance_miles, 1),
        "drive_hours": round(route.path.drive_seconds / 3600, 2),
        "duration_hours": round((route.arrival - route.departure).total_seconds() / 3600, 2),
        "departure": _iso(route.departure),
        "arrival": _iso(route.arrival),
        "geometry": _lonlat(simplify(route.path.coords, GEOMETRY_TOLERANCE_DEG)),
        "segments": _segments(route.path, route.checkpoints),
        "checkpoints": [_checkpoint_dict(cp) for cp in route.checkpoints],
        "stops": [
            {
                "kind": st.kind,
                "mile": round(st.mile, 1),
                "position": [round(st.position.lon, 5), round(st.position.lat, 5)],
                "timezone": timezone_at(st.position.lat, st.position.lon),
                "start": _iso(st.start),
                "end": _iso(st.end),
            }
            for st in route.stops
        ],
        "timeline": _timeline(route, use_hos),
        "summary": {
            "miles_by_level": s.miles_by_level,
            "unknown_miles": s.unknown_miles,
            "average_risk": s.average_risk,
            "worst_level": s.worst_level.key if s.worst_level is not None else None,
        },
    }


def plan_trip(req: TripRequest) -> dict:
    paths, notes = three_routes(req.origin, req.destination)

    routes: list[PlannedRoute] = []
    for i, path in enumerate(paths):
        routes.append(
            PlannedRoute(
                id=chr(ord("A") + i),
                path=path,
                departure=req.departure,
                arrival=arrival_time(path, req.departure, req.use_hos),
                checkpoints=build_checkpoints(path, req.departure, req.interval_miles, req.use_hos),
                stops=build_stops(path, req.departure, req.use_hos),
            )
        )

    weather_ok = _apply_weather(routes, req.load_lb, req.weather)
    if not weather_ok:
        notes.append("Weather service unavailable — all checkpoints are marked Unknown.")
    for r in routes:
        r.summary = summarize(r.checkpoints)

    ranked = rank(routes)
    return {
        "trip": {
            "origin": {"label": req.origin_label, "lat": req.origin.lat, "lon": req.origin.lon},
            "destination": {
                "label": req.destination_label,
                "lat": req.destination.lat,
                "lon": req.destination.lon,
            },
            "departure": _iso(req.departure),
            "origin_timezone": str(req.departure.tzinfo),
            "load_weight_lb": req.load_lb,
            "interval_miles": req.interval_miles,
            "use_hos": req.use_hos,
        },
        "recommended_route_id": ranked[0].id,
        "recommendation_reason": explain(ranked),
        "ranking": [r.id for r in ranked],
        "notes": notes,
        "routes": [_route_dict(r, req.use_hos) for r in routes],
    }
