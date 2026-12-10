"""Open-Meteo hourly forecasts for many points, batched and cached.

Hourly ``rain`` and ``snowfall`` are totals for the preceding hour, so with
``precipitation_unit=inch`` they are directly in in/hr. Times are requested as
Unix timestamps in GMT so no timezone conversion is needed.
"""

from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache

from .http import UpstreamError, get_json
from .risk import worst_sample
from .types import LatLon, WeatherSample

HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,snowfall"
BATCH_SIZE = 50
MAX_WORKERS = 4
CACHE_SECONDS = 60 * 15
COORD_PRECISION = 2  # ~1 km; forecast models are coarser than this
MAX_FORECAST_DAYS = 16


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


def _fetch_batch(points: list[tuple[float, float]], days: int) -> list[HourlySeries]:
    data = get_json(
        f"{settings.OPEN_METEO_BASE_URL}/v1/forecast",
        params={
            "latitude": ",".join(f"{lat}" for lat, _ in points),
            "longitude": ",".join(f"{lon}" for _, lon in points),
            "hourly": HOURLY_VARS,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "timeformat": "unixtime",
            "forecast_days": days,
        },
    )
    items = data if isinstance(data, list) else [data]
    if len(items) != len(points):
        raise UpstreamError("Open-Meteo returned an unexpected number of locations")
    return [_parse(item) for item in items]


def fetch_series(points: list[LatLon], until_unix: float) -> dict[tuple[float, float], HourlySeries]:
    """Hourly series for every point (keyed by rounded coordinate).

    Points that cannot be fetched are simply missing from the result; callers
    treat them as Unknown rather than failing the whole request.
    """
    days = forecast_days_needed(until_unix)
    unique = list(dict.fromkeys(round_point(p) for p in points))
    result: dict[tuple[float, float], HourlySeries] = {}
    missing = []
    for key in unique:
        hit = cache.get(f"wx:{days}:{key[0]}:{key[1]}")
        if hit is not None:
            result[key] = hit
        else:
            missing.append(key)

    batches = [missing[i : i + BATCH_SIZE] for i in range(0, len(missing), BATCH_SIZE)]
    errors: list[str] = []

    def run(batch):
        try:
            return batch, _fetch_batch(batch, days)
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
