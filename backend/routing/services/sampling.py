"""Place weather checkpoints along a route and compute the truck's ETA at each."""

from __future__ import annotations

from datetime import datetime, timedelta

from . import hos
from .geo import interpolate_series, point_at
from .types import Checkpoint, RoutePath, Stop
from .tz import timezone_at

MIN_INTERVAL_MILES = 5
MAX_INTERVAL_MILES = 100


def checkpoint_miles(total_miles: float, interval: float) -> list[float]:
    """Mile markers 0, interval, 2·interval, … plus the destination.

    A trailing gap shorter than 20% of the interval is merged into the
    destination checkpoint instead of creating two checkpoints a few miles apart.
    """
    miles = [0.0]
    m = interval
    while m < total_miles - 0.2 * interval:
        miles.append(m)
        m += interval
    if total_miles > 0:
        miles.append(total_miles)
    return miles


def segment_bounds(miles: list[float]) -> list[tuple[float, float]]:
    """Each checkpoint represents the road halfway to its neighbours."""
    bounds = []
    for i, m in enumerate(miles):
        start = 0.0 if i == 0 else (miles[i - 1] + m) / 2
        end = miles[-1] if i == len(miles) - 1 else (m + miles[i + 1]) / 2
        bounds.append((start, end))
    return bounds


def drive_seconds_at_mile(path: RoutePath, mile: float) -> float:
    return interpolate_series(path.cum_miles, path.cum_drive_seconds, mile)


def mile_at_drive_seconds(path: RoutePath, seconds: float) -> float:
    return interpolate_series(path.cum_drive_seconds, path.cum_miles, seconds)


def eta_at_mile(path: RoutePath, mile: float, departure: datetime, use_hos: bool) -> datetime:
    driving = drive_seconds_at_mile(path, mile)
    return departure + timedelta(seconds=hos.elapsed_seconds(driving, use_hos))


def build_checkpoints(
    path: RoutePath, departure: datetime, interval_miles: float, use_hos: bool
) -> list[Checkpoint]:
    miles = checkpoint_miles(path.distance_miles, interval_miles)
    checkpoints = []
    for mile, (seg_start, seg_end) in zip(miles, segment_bounds(miles)):
        pos = point_at(path.coords, path.cum_miles, mile)
        checkpoints.append(
            Checkpoint(
                mile=mile,
                position=pos,
                eta=eta_at_mile(path, mile, departure, use_hos),
                timezone=timezone_at(pos.lat, pos.lon),
                segment_start_mile=seg_start,
                segment_end_mile=seg_end,
            )
        )
    return checkpoints


def build_stops(path: RoutePath, departure: datetime, use_hos: bool) -> list[Stop]:
    stops = []
    for s in hos.schedule_stops(path.drive_seconds, use_hos):
        mile = mile_at_drive_seconds(path, s.drive_seconds)
        start = departure + timedelta(seconds=s.start_offset)
        stops.append(
            Stop(
                kind=s.kind,
                mile=mile,
                position=point_at(path.coords, path.cum_miles, mile),
                start=start,
                end=start + timedelta(seconds=s.duration),
            )
        )
    return stops


def arrival_time(path: RoutePath, departure: datetime, use_hos: bool) -> datetime:
    return departure + timedelta(seconds=hos.elapsed_seconds(path.drive_seconds, use_hos))
