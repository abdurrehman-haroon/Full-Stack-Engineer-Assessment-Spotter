"""Weather risk classification — the assessment's threshold table and load rules.

Boundary convention (see DECISIONS.md): a value equal to a boundary belongs to
the *higher* level, except the "No Travel" column for rain and snow, which the
spec writes as a strict ">", so exactly 1.00 in/hr rain stays Severe.
"""

from __future__ import annotations

from .types import RiskAssessment, RiskLevel, WeatherSample

L = RiskLevel

# (lower bound, level, inclusive?) checked from most to least severe.
WIND_THRESHOLDS_MPH: tuple[tuple[float, RiskLevel, bool], ...] = (
    (55.0, L.NO_TRAVEL, True),
    (45.0, L.SEVERE, True),
    (35.0, L.HIGH, True),
    (25.0, L.MODERATE, True),
)
RAIN_THRESHOLDS_IN_HR: tuple[tuple[float, RiskLevel, bool], ...] = (
    (1.00, L.NO_TRAVEL, False),
    (0.50, L.SEVERE, True),
    (0.25, L.HIGH, True),
    (0.10, L.MODERATE, True),
)
SNOW_THRESHOLDS_IN_HR: tuple[tuple[float, RiskLevel, bool], ...] = (
    (3.0, L.NO_TRAVEL, False),
    (2.0, L.SEVERE, True),
    (1.0, L.HIGH, True),
    (0.5, L.MODERATE, True),
)


def _classify(value: float, thresholds: tuple[tuple[float, RiskLevel, bool], ...]) -> RiskLevel:
    for bound, level, inclusive in thresholds:
        if value > bound or (inclusive and value == bound):
            return level
    return L.LOW


def classify_wind(mph: float) -> RiskLevel:
    return _classify(mph, WIND_THRESHOLDS_MPH)


def classify_rain(in_hr: float) -> RiskLevel:
    return _classify(in_hr, RAIN_THRESHOLDS_IN_HR)


def classify_snow(in_hr: float) -> RiskLevel:
    return _classify(in_hr, SNOW_THRESHOLDS_IN_HR)


def apply_load_rules(wind_mph: float, load_lb: float) -> RiskLevel | None:
    """Level forced by the wind + load rules, or None if no load rule applies."""
    if wind_mph >= 55:
        return L.NO_TRAVEL
    if 45 <= wind_mph < 55 and load_lb > 30_000:
        return L.NO_TRAVEL
    if 35 <= wind_mph < 45 and load_lb > 40_000:
        return L.SEVERE
    return None


def effective_wind_mph(sample: WeatherSample) -> float:
    """Wind used for classification: gusts (never below the sustained speed)."""
    return max(sample.gust_mph, sample.wind_mph)


def assess(sample: WeatherSample, load_lb: float) -> RiskAssessment:
    wind = effective_wind_mph(sample)
    wind_level = classify_wind(wind)
    rain_level = classify_rain(sample.rain_in_hr)
    snow_level = classify_snow(sample.snow_in_hr)
    load_level = apply_load_rules(wind, load_lb)

    reasons: list[str] = []
    if wind_level > L.LOW:
        reasons.append(f"Wind gusts {wind:.0f} mph → {wind_level.label}")
    if load_level is not None and load_level > wind_level:
        bracket = "45–54 mph" if wind >= 45 else "35–44 mph"
        limit = "30,000" if wind >= 45 else "40,000"
        reasons.append(
            f"Load {load_lb:,.0f} lb > {limit} lb with {bracket} wind → {load_level.label}"
        )
    if rain_level > L.LOW:
        reasons.append(f"Rain {sample.rain_in_hr:.2f} in/hr → {rain_level.label}")
    if snow_level > L.LOW:
        reasons.append(f"Snow {sample.snow_in_hr:.2f} in/hr → {snow_level.label}")

    level = max(wind_level, rain_level, snow_level, load_level or L.LOW)
    if not reasons:
        reasons.append("All conditions below Moderate thresholds")
    return RiskAssessment(level=level, reasons=tuple(reasons))


def worst_sample(a: WeatherSample, b: WeatherSample) -> WeatherSample:
    """Per-variable maximum of two forecast hours (conservative blend)."""
    return WeatherSample(
        wind_mph=max(a.wind_mph, b.wind_mph),
        gust_mph=max(a.gust_mph, b.gust_mph),
        rain_in_hr=max(a.rain_in_hr, b.rain_in_hr),
        snow_in_hr=max(a.snow_in_hr, b.snow_in_hr),
    )
