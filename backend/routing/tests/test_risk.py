import pytest

from routing.services.risk import (
    apply_load_rules,
    assess,
    classify_rain,
    classify_snow,
    classify_wind,
    worst_sample,
)
from routing.services.types import RiskLevel as L
from routing.services.types import WeatherSample


def sample(wind=0.0, gust=0.0, rain=0.0, snow=0.0):
    return WeatherSample(wind_mph=wind, gust_mph=gust, rain_in_hr=rain, snow_in_hr=snow)


@pytest.mark.parametrize(
    "mph, expected",
    [
        (0, L.LOW), (24.9, L.LOW),
        (25, L.MODERATE), (34.9, L.MODERATE),
        (35, L.HIGH), (44.9, L.HIGH),
        (45, L.SEVERE), (54.9, L.SEVERE),
        (55, L.NO_TRAVEL), (80, L.NO_TRAVEL),
    ],
)
def test_wind_thresholds(mph, expected):
    assert classify_wind(mph) == expected


@pytest.mark.parametrize(
    "inches, expected",
    [
        (0, L.LOW), (0.09, L.LOW),
        (0.10, L.MODERATE), (0.24, L.MODERATE),
        (0.25, L.HIGH), (0.49, L.HIGH),
        (0.50, L.SEVERE), (1.00, L.SEVERE),  # spec: No Travel is strictly > 1.00
        (1.01, L.NO_TRAVEL),
    ],
)
def test_rain_thresholds(inches, expected):
    assert classify_rain(inches) == expected


@pytest.mark.parametrize(
    "inches, expected",
    [
        (0, L.LOW), (0.49, L.LOW),
        (0.5, L.MODERATE), (0.99, L.MODERATE),
        (1.0, L.HIGH), (1.99, L.HIGH),
        (2.0, L.SEVERE), (3.0, L.SEVERE),  # spec: No Travel is strictly > 3.0
        (3.01, L.NO_TRAVEL),
    ],
)
def test_snow_thresholds(inches, expected):
    assert classify_snow(inches) == expected


@pytest.mark.parametrize(
    "mph, load, expected",
    [
        (55, 0, L.NO_TRAVEL),
        (60, 10_000, L.NO_TRAVEL),
        (45, 30_000, None),  # "over 30,000" is strict
        (45, 30_001, L.NO_TRAVEL),
        (54.9, 45_000, L.NO_TRAVEL),
        (44.9, 30_001, None),  # 45–54 rule does not reach down into 35–44
        (35, 40_000, None),
        (35, 40_001, L.SEVERE),
        (44.9, 80_000, L.SEVERE),
        (34.9, 80_000, None),
    ],
)
def test_load_rules(mph, load, expected):
    assert apply_load_rules(mph, load) == expected


def test_assess_uses_gusts_over_sustained_wind():
    result = assess(sample(wind=20, gust=38), load_lb=10_000)
    assert result.level == L.HIGH


def test_assess_load_escalates_high_wind_to_severe():
    result = assess(sample(wind=30, gust=38, rain=0.12), load_lb=42_000)
    assert result.level == L.SEVERE
    assert any("Load 42,000 lb > 40,000 lb" in r for r in result.reasons)


def test_assess_load_escalates_severe_wind_to_no_travel():
    result = assess(sample(gust=47), load_lb=35_000)
    assert result.level == L.NO_TRAVEL


def test_assess_light_load_is_not_escalated():
    assert assess(sample(gust=47), load_lb=20_000).level == L.SEVERE


def test_assess_takes_worst_condition():
    result = assess(sample(gust=10, rain=0.3, snow=2.5), load_lb=0)
    assert result.level == L.SEVERE
    assert len(result.reasons) == 2


def test_assess_calm_weather_is_low_with_reason():
    result = assess(sample(), load_lb=80_000)
    assert result.level == L.LOW
    assert result.reasons


def test_worst_sample_is_per_variable_max():
    a = sample(wind=10, gust=20, rain=0.3, snow=0)
    b = sample(wind=15, gust=12, rain=0.1, snow=0.6)
    assert worst_sample(a, b) == sample(wind=15, gust=20, rain=0.3, snow=0.6)
