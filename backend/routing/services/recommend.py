"""Route summaries and the recommendation ranking.

Ranking (spec order, with No Travel placed ahead of Severe — see DECISIONS.md):
  0. fewest No Travel miles
  1. fewest Severe miles
  2. fewest High miles
  3. lowest average risk (mile-weighted, Unknown excluded, as a percentage:
     0% = all Low, 100% = all No Travel)
  4. shortest travel time = driving time only (HOS breaks/rests excluded)

Criteria 0–2 are strict. For criterion 3, routes whose average risk is within
AVG_RISK_TOLERANCE of the safest route in their group count as "similar risk"
and are ordered by travel time, so a negligible risk difference never sends a
truck on a much longer detour.
"""

from __future__ import annotations

from itertools import groupby

from .types import Checkpoint, PlannedRoute, RiskLevel, RouteSummary

MILE_PRECISION = 1  # miles are compared at 0.1 mi to avoid float noise
AVG_RISK_TOLERANCE = 5.0  # percentage points of average risk


def summarize(checkpoints: list[Checkpoint]) -> RouteSummary:
    miles = {level.key: 0.0 for level in RiskLevel}
    unknown = 0.0
    weighted, known = 0.0, 0.0
    worst: RiskLevel | None = None
    for cp in checkpoints:
        seg = cp.segment_miles
        if cp.level is None:
            unknown += seg
            continue
        miles[cp.level.key] += seg
        weighted += int(cp.level) / int(RiskLevel.NO_TRAVEL) * 100 * seg
        known += seg
        worst = cp.level if worst is None else max(worst, cp.level)
    average = (weighted / known) if known > 0 else None
    return RouteSummary(
        miles_by_level={k: round(v, 1) for k, v in miles.items()},
        unknown_miles=round(unknown, 1),
        average_risk=None if average is None else round(average, 1),
        worst_level=worst,
    )


def _travel_seconds(route: PlannedRoute) -> float:
    """Time behind the wheel; mandatory breaks and rests are not counted."""
    return route.path.cum_drive_seconds[-1]


def _strict_key(route: PlannedRoute) -> tuple[float, float, float]:
    m = route.summary.miles_by_level
    return (
        round(m["no_travel"], MILE_PRECISION),
        round(m["severe"], MILE_PRECISION),
        round(m["high"], MILE_PRECISION),
    )


def _avg(route: PlannedRoute) -> float:
    avg = route.summary.average_risk
    return float("inf") if avg is None else avg


def rank(routes: list[PlannedRoute]) -> list[PlannedRoute]:
    ranked: list[PlannedRoute] = []
    for _, group in groupby(sorted(routes, key=_strict_key), key=_strict_key):
        members = list(group)
        safest = min(_avg(r) for r in members)
        similar = [r for r in members if _avg(r) <= safest + AVG_RISK_TOLERANCE]
        riskier = [r for r in members if _avg(r) > safest + AVG_RISK_TOLERANCE]
        ranked += sorted(similar, key=_travel_seconds)
        ranked += sorted(riskier, key=lambda r: (_avg(r), _travel_seconds(r)))
    return ranked


STRICT_NAMES = ("No Travel miles", "Severe miles", "High miles")


def _fmt_duration(seconds: float) -> str:
    minutes = round(abs(seconds) / 60)
    return f"{minutes // 60}h {minutes % 60:02d}m"


def _why_lost(loser: PlannedRoute, best: PlannedRoute) -> str:
    """One clause saying on which criterion ``loser`` ranked below ``best``."""
    lk, bk = _strict_key(loser), _strict_key(best)
    for name, lv, bv in zip(STRICT_NAMES, lk, bk):
        if lv != bv:
            return f"Route {loser.id} has {lv:.0f} {name} (vs {bv:.0f})"
    if _avg(loser) > _avg(best) + AVG_RISK_TOLERANCE:
        return (
            f"Route {loser.id} has higher average risk "
            f"({loser.summary.average_risk:.0f}% vs {best.summary.average_risk:.0f}%)"
        )
    delta = _travel_seconds(loser) - _travel_seconds(best)
    if delta > 0:
        return f"Route {loser.id} has similar risk but is {_fmt_duration(delta)} slower"
    return f"Route {loser.id} ties on every criterion"


def explain(ranked: list[PlannedRoute]) -> str:
    """Why the first route won: one clause per alternative, naming its deciding criterion."""
    if not ranked:
        return "No routes available."
    best = ranked[0]
    if len(ranked) == 1:
        return f"Route {best.id} is the only route available."
    return f"Route {best.id} recommended. " + "; ".join(_why_lost(r, best) for r in ranked[1:]) + "."
