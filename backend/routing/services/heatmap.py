"""Weather heatmap over the trip corridor for every hour from departure to +48 h.

The corridor is a band of square grid cells around all route options. The
grid is coarsened until it fits within ``MAX_CELLS`` so a single request stays
fast and within Open-Meteo's free-tier limits.
"""

from __future__ import annotations

import math
from datetime import datetime

from .geo import cumulative_miles, haversine_miles, point_at
from .risk import assess
from .types import LatLon
from .weather import HourlySeries, fetch_series, round_point

HOURS = 48
MAX_CELLS = 200
MIN_CELL_DEG = 0.2
HALF_WIDTH_MILES = 40.0
MILES_PER_DEG_LAT = 69.05


def corridor_cells(polylines: list[list[LatLon]]) -> tuple[list[LatLon], float, float]:
    """Cell centres covering the corridor, plus cell size (dlat, dlon) in degrees."""
    pts = [p for line in polylines for p in line]
    lat_mid = sum(p.lat for p in pts) / len(pts)
    cos_mid = max(0.2, math.cos(math.radians(lat_mid)))
    lines = [(line, cumulative_miles(line)) for line in polylines if len(line) >= 2]

    dlat = MIN_CELL_DEG
    while True:
        dlon = dlat / cos_mid
        cell_miles = dlat * MILES_PER_DEG_LAT
        half_width = max(HALF_WIDTH_MILES, cell_miles * 0.75)
        reach_i = math.ceil(half_width / cell_miles) + 1
        step = cell_miles / 2
        cells: set[tuple[int, int]] = set()
        for coords, cum in lines:
            n = max(1, int(cum[-1] / step))
            for k in range(n + 1):
                p = point_at(coords, cum, cum[-1] * k / n)
                ci, cj = round(p.lat / dlat), round(p.lon / dlon)
                for i in range(ci - reach_i, ci + reach_i + 1):
                    for j in range(cj - reach_i, cj + reach_i + 1):
                        if (i, j) in cells:
                            continue
                        if haversine_miles(p, LatLon(i * dlat, j * dlon)) <= half_width:
                            cells.add((i, j))
        if len(cells) <= MAX_CELLS:
            break
        dlat *= 1.2
    centres = [LatLon(i * dlat, j * dlon) for i, j in sorted(cells)]
    return centres, dlat, dlon


def build_heatmap(
    polylines: list[list[LatLon]],
    start: datetime,
    load_lb: float,
    provided: dict[tuple[float, float], HourlySeries] | None = None,
) -> dict:
    centres, dlat, dlon = corridor_cells(polylines)
    start_hour = int(start.timestamp() // 3600 * 3600)
    hours = [start_hour + h * 3600 for h in range(HOURS + 1)]
    series = fetch_series(centres, hours[-1] + 3600, provided)

    risk, gust, rain, snow = [], [], [], []
    for hour in hours:
        r_row, g_row, rn_row, s_row = [], [], [], []
        for c in centres:
            s = series.get(round_point(c))
            sample = s.at(hour) if s else None
            if sample is None:
                r_row.append(-1)
                g_row.append(None)
                rn_row.append(None)
                s_row.append(None)
                continue
            r_row.append(int(assess(sample, load_lb).level))
            g_row.append(round(max(sample.gust_mph, sample.wind_mph)))
            rn_row.append(round(sample.rain_in_hr, 3))
            s_row.append(round(sample.snow_in_hr, 3))
        risk.append(r_row)
        gust.append(g_row)
        rain.append(rn_row)
        snow.append(s_row)

    return {
        "cell_size": {"dlat": round(dlat, 5), "dlon": round(dlon, 5)},
        "cells": [[round(c.lon, 5), round(c.lat, 5)] for c in centres],
        "hours": hours,
        "risk": risk,
        "gust_mph": gust,
        "rain_in_hr": rain,
        "snow_in_hr": snow,
    }
