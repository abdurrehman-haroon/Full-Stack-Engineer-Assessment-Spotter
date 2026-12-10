"""Domain types shared by the routing, weather, risk and recommendation services."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum


class RiskLevel(IntEnum):
    """Ordered so that max() gives the most dangerous level."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def key(self) -> str:
        return self.name.lower()

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").title()


@dataclass(frozen=True)
class LatLon:
    lat: float
    lon: float


@dataclass(frozen=True)
class WeatherSample:
    """Forecast values for one place and one hour (rain/snow are totals for that hour)."""

    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True)
class RiskAssessment:
    level: RiskLevel
    reasons: tuple[str, ...]


@dataclass
class RoutePath:
    """A drivable route as returned by a routing provider, normalised.

    ``cum_miles`` and ``cum_drive_seconds`` have one entry per coordinate and
    give the distance / pure driving time from the origin to that vertex.
    """

    coords: list[LatLon]
    cum_miles: list[float]
    cum_drive_seconds: list[float]
    label: str = ""

    @property
    def distance_miles(self) -> float:
        return self.cum_miles[-1]

    @property
    def drive_seconds(self) -> float:
        return self.cum_drive_seconds[-1]


@dataclass
class Stop:
    """A mandatory Hours-of-Service stop placed along the route."""

    kind: str  # "break" (30 min) or "rest" (10 h)
    mile: float
    position: LatLon
    start: datetime
    end: datetime


@dataclass
class Checkpoint:
    mile: float
    position: LatLon
    eta: datetime
    timezone: str
    segment_start_mile: float
    segment_end_mile: float
    weather: WeatherSample | None = None
    level: RiskLevel | None = None  # None means Unknown (no forecast data)
    reasons: tuple[str, ...] = ()

    @property
    def segment_miles(self) -> float:
        return self.segment_end_mile - self.segment_start_mile


@dataclass
class RouteSummary:
    miles_by_level: dict[str, float]
    unknown_miles: float
    average_risk: float | None
    worst_level: RiskLevel | None


@dataclass
class PlannedRoute:
    id: str
    path: RoutePath
    departure: datetime
    arrival: datetime
    checkpoints: list[Checkpoint]
    stops: list[Stop] = field(default_factory=list)
    summary: RouteSummary | None = None
