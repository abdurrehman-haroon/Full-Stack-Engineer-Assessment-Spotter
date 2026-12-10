"""Open-Meteo hourly forecasts for many points, batched and cached.

Hourly ``rain`` and ``snowfall`` are totals for the preceding hour, so with
``precipitation_unit=inch`` they are directly in in/hr. Times are requested as
Unix timestamps in GMT so no timezone conversion is needed.

Browser fallback: Open-Meteo's free tier is limited per IP address, and shared
hosting IPs (e.g. Render's free tier) can exhaust it. When that happens the
server raises :class:`WeatherNeeded` listing the points and the exact query; the
browser fetches them from Open-Meteo itself (its own IP, its own quota) and
repeats the request with the forecasts attached (``provided``). Browser-supplied
forecasts are used for that request only and never cached, so one client cannot
change what others see.
"""

from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache

from .http import RateLimited, UpstreamError, get_json
from .risk import worst_sample
from .types import LatLon, WeatherSample

HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,snowfall"
BATCH_SIZE = 50
MAX_WORKERS = 4
CACHE_SECONDS = 60 * 15
COORD_PRECISION = 2  # ~1 km; forecast models are coarser than this
MAX_FORECAST_DAYS = 16
MAX_PROVIDED_POINTS = 1000

Key = tuple[float, float]


class WeatherNeeded(Exception):
    """The server is rate-limited; the client should fetch these points itself and retry."""

    def __init__(self, points: list[Key], days: int):
        super().__init__(f"Weather needed for {len(points)} points")
        self.points = points
        self.days = days

    def as_response(self) -> dict:
        return {
            "code": "weather_needed",
            "detail": "The weather service rate-limited the server; fetch these points in the browser.",
            "url": f"{settings.OPEN_METEO_BROWSER_URL}/v1/forecast",
            "params": _query_params(self.days),
            "points": [list(p) for p in self.points],
            "batch_size": BATCH_SIZE,
        }


@dataclass(frozen=True)
class HourlySeries:
    start_unix: int
    wind: tuple[float | None, ...]
    gust: tuple[float | None, ...]
    rain: tuple[float | None, ...]
    snow: tuple[float | None, ...]

    def at(self, unix_hour: int) -> WeatherSample | None:
        i = (unix_hour - self.start_unix) // 3600
        if i < 0 or i >= len(self.wind):
            return None
        values = (self.wind[i], self.gust[i], self.rain[i], self.snow[i])
        if any(v is None for v in values):
            return None
        return WeatherSample(*values)  # type: ignore[arg-type]


def round_point(p: LatLon) -> tuple[float, float]:
    return (round(p.lat, COORD_PRECISION), round(p.lon, COORD_PRECISION))


def forecast_days_needed(until_unix: float) -> int:
    days = math.ceil((until_unix - time.time()) / 86400) + 1
    return max(2, min(MAX_FORECAST_DAYS, days))


def _parse(item: dict) -> HourlySeries:
    h = item["hourly"]
    return HourlySeries(
        start_unix=int(h["time"][0]),
        wind=tuple(h["wind_speed_10m"]),
        gust=tuple(h["wind_gusts_10m"]),
        rain=tuple(h["rain"]),
        snow=tuple(h["snowfall"]),
    )


def _query_params(days: int) -> dict:
    """Open-Meteo query (minus coordinates). Shared with the browser fallback so units match."""
    return {
        "hourly": HOURLY_VARS,
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "GMT",
        "timeformat": "unixtime",
        "forecast_days": days,
    }


def _fetch_batch(points: list[Key], days: int) -> list[HourlySeries]:
    data = get_json(
        f"{settings.OPEN_METEO_BASE_URL}/v1/forecast",
        params={
            "latitude": ",".join(f"{lat}" for lat, _ in points),
            "longitude": ",".join(f"{lon}" for _, lon in points),
            **_query_params(days),
        },
    )
    items = data if isinstance(data, list) else [data]
    if len(items) != len(points):
        raise UpstreamError("Open-Meteo returned an unexpected number of locations")
    return [_parse(item) for item in items]


def parse_provided(items: list[dict]) -> dict[Key, HourlySeries]:
    """Forecasts sent by the browser: ``[{"point": [lat, lon], "hourly": {...Open-Meteo hourly...}}]``.

    Raises ValueError on anything malformed.
    """
    if len(items) > MAX_PROVIDED_POINTS:
        raise ValueError(f"At most {MAX_PROVIDED_POINTS} weather points are accepted")
    out: dict[Key, HourlySeries] = {}
    max_len = MAX_FORECAST_DAYS * 24
    for item in items:
        try:
            lat, lon = (float(v) for v in item["point"])
            h = item["hourly"]
            columns = [h["time"], h["wind_speed_10m"], h["wind_gusts_10m"], h["rain"], h["snowfall"]]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Each weather item needs a point and Open-Meteo hourly arrays") from exc
        n = len(columns[0])
        if not 0 < n <= max_len or any(len(c) != n for c in columns):
            raise ValueError("Weather arrays must be non-empty, equal length and at most 16 days")
        if not all(v is None or isinstance(v, int | float) for c in columns[1:] for v in c):
            raise ValueError("Weather values must be numbers or null")
        out[round_point(LatLon(lat, lon))] = _parse(item)
    return out


def fetch_series(
    points: list[LatLon], until_unix: float, provided: dict[Key, HourlySeries] | None = None
) -> dict[Key, HourlySeries]:
    """Hourly series for every point (keyed by rounded coordinate).

    Points that cannot be fetched are simply missing from the result; callers
    treat them as Unknown rather than failing the whole request.

    ``provided`` (browser-fetched forecasts, see module docstring) fills points
    missing from the server cache; with it the server makes no requests itself.
    Without it, if the weather API rate-limits this server, :class:`WeatherNeeded`
    is raised so the client can fetch the points instead.
    """
    days = forecast_days_needed(until_unix)
    unique = list(dict.fromkeys(round_point(p) for p in points))
    result: dict[Key, HourlySeries] = {}
    missing = []
    for key in unique:
        hit = cache.get(f"wx:{days}:{key[0]}:{key[1]}")
        if hit is not None:
            result[key] = hit
        else:
            missing.append(key)

    if provided is not None:
        for key in missing:
            if key in provided:
                result[key] = provided[key]
        return result

    batches = [missing[i : i + BATCH_SIZE] for i in range(0, len(missing), BATCH_SIZE)]
    errors: list[str] = []
    rate_limited: list[Key] = []

    def run(batch):
        try:
            return batch, _fetch_batch(batch, days)
        except RateLimited as exc:
            errors.append(str(exc))
            rate_limited.extend(batch)
            return batch, None
        except UpstreamError as exc:
            errors.append(str(exc))
            return batch, None

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        for batch, series in pool.map(run, batches):
            if series is None:
                continue
            for key, s in zip(batch, series):
                result[key] = s
                cache.set(f"wx:{days}:{key[0]}:{key[1]}", s, CACHE_SECONDS)

    if rate_limited:
        raise WeatherNeeded(rate_limited, days)
    if missing and not result:
        raise UpstreamError(errors[0] if errors else "Weather service unavailable")
    return result


def sample_for_eta(series: HourlySeries | None, eta_unix: float) -> tuple[WeatherSample | None, list[int]]:
    """Worst of the forecast hours bracketing the ETA (conservative)."""
    if series is None:
        return None, []
    floor_h = int(eta_unix // 3600 * 3600)
    hours = [floor_h] if eta_unix == floor_h else [floor_h, floor_h + 3600]
    samples = [s for s in (series.at(h) for h in hours) if s is not None]
    if not samples:
        return None, hours
    combined = samples[0]
    for s in samples[1:]:
        combined = worst_sample(combined, s)
    return combined, hours
