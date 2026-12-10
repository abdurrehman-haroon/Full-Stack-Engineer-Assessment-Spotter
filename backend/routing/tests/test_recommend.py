from datetime import UTC, datetime, timedelta

from routing.services.recommend import explain, rank, summarize
from routing.services.types import Checkpoint, LatLon, PlannedRoute, RiskLevel, RoutePath

L = RiskLevel
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def cp(start, end, level):
    return Checkpoint(
        mile=(start + end) / 2,
        position=LatLon(0, 0),
        eta=T0,
        timezone="UTC",
        segment_start_mile=start,
        segment_end_mile=end,
        level=level,
    )


def route(route_id, levels, hours=10.0, seg=25.0, stop_hours=0.0):
    checkpoints = [cp(i * seg, (i + 1) * seg, lvl) for i, lvl in enumerate(levels)]
    path = RoutePath(coords=[LatLon(0, 0)], cum_miles=[0.0], cum_drive_seconds=[0.0, hours * 3600])
    r = PlannedRoute(
        id=route_id,
        path=path,
        departure=T0,
        arrival=T0 + timedelta(hours=hours + stop_hours),
        checkpoints=checkpoints,
    )
    r.summary = summarize(checkpoints)
    return r


def test_summary_counts_miles_and_mile_weighted_average():
    s = summarize([cp(0, 10, L.LOW), cp(10, 40, L.HIGH), cp(40, 50, None)])
    assert s.miles_by_level["low"] == 10
    assert s.miles_by_level["high"] == 30
    assert s.unknown_miles == 10
    # High = 2 of 4 = 50%; 30 of 40 miles High → 37.5%
    assert s.average_risk == 37.5
    assert s.worst_level == L.HIGH


def test_fewest_severe_beats_everything_else():
    a = route("A", [L.SEVERE, L.LOW, L.LOW], hours=5)
    b = route("B", [L.HIGH, L.HIGH, L.HIGH], hours=9)
    assert [r.id for r in rank([a, b])] == ["B", "A"]


def test_no_travel_is_worse_than_severe():
    a = route("A", [L.NO_TRAVEL, L.LOW])
    b = route("B", [L.SEVERE, L.SEVERE])
    assert rank([a, b])[0].id == "B"


def test_high_miles_break_severe_tie():
    a = route("A", [L.HIGH, L.HIGH, L.LOW])
    b = route("B", [L.HIGH, L.MODERATE, L.MODERATE])
    assert rank([a, b])[0].id == "B"


def test_average_risk_breaks_high_tie():
    a = route("A", [L.MODERATE, L.MODERATE])
    b = route("B", [L.MODERATE, L.LOW])
    assert rank([a, b])[0].id == "B"


def test_travel_time_is_last_tiebreak():
    a = route("A", [L.LOW, L.LOW], hours=8)
    b = route("B", [L.LOW, L.LOW], hours=7)
    ranked = rank([a, b])
    assert ranked[0].id == "B"
    assert explain(ranked) == "Route B recommended. Route A has similar risk but is 1h 00m slower."


def test_explain_mentions_nonzero_ties():
    a = route("A", [L.SEVERE, L.HIGH, L.HIGH])
    b = route("B", [L.SEVERE, L.HIGH, L.LOW])
    assert explain(rank([a, b])) == "Route B recommended. Route A has 50 High miles (vs 25)."


def test_explain_names_deciding_criterion():
    a = route("A", [L.SEVERE, L.SEVERE, L.LOW])
    b = route("B", [L.LOW, L.LOW, L.LOW])
    c = route("C", [L.SEVERE, L.LOW, L.LOW])
    text = explain(rank([a, b, c]))
    assert text == (
        "Route B recommended. Route C has 25 Severe miles (vs 0); Route A has 50 Severe miles (vs 0)."
    )


def test_similar_average_risk_lets_travel_time_decide():
    # A small Moderate stretch (avg 2.5%) is not worth a 5-hour detour.
    fast = route("A", [L.LOW] * 9 + [L.MODERATE], hours=5)  # avg 2.5%
    slow = route("B", [L.LOW] * 10, hours=10)  # avg 0%
    ranked = rank([slow, fast])
    assert ranked[0].id == "A"
    assert explain(ranked) == "Route A recommended. Route B has similar risk but is 5h 00m slower."


def test_meaningful_average_risk_difference_still_wins():
    calm = route("A", [L.LOW, L.LOW], hours=10)
    windy = route("B", [L.MODERATE, L.LOW], hours=8)  # avg 12.5%
    ranked = rank([calm, windy])
    assert ranked[0].id == "A"
    assert explain(ranked) == "Route A recommended. Route B has higher average risk (12% vs 0%)."


def test_strict_criteria_ignore_tolerance():
    # Any High miles lose to zero High miles regardless of time.
    fast = route("A", [L.HIGH] + [L.LOW] * 9, hours=5)
    slow = route("B", [L.MODERATE] * 10, hours=12)
    assert rank([fast, slow])[0].id == "B"


def test_travel_time_is_driving_time_not_arrival():
    # A drives 10h50m with no rest; B drives 11h10m and must take a 10-hour rest.
    # Ranking compares driving time only, so A wins by 20 minutes, not 10h20m.
    a = route("A", [L.LOW, L.LOW], hours=10 + 50 / 60)
    b = route("B", [L.LOW, L.LOW], hours=11 + 10 / 60, stop_hours=10)
    ranked = rank([b, a])
    assert [r.id for r in ranked] == ["A", "B"]
    assert explain(ranked) == "Route A recommended. Route B has similar risk but is 0h 20m slower."
