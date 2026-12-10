"""Simplified FMCSA Hours-of-Service model for property-carrying drivers.

* 30-minute break once 8 hours of driving have accumulated in a shift.
* 10-hour off-duty rest once 11 hours of driving have accumulated in a shift.

The 14-hour on-duty window and the 70-hour/8-day cycle are not modelled.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

HOUR = 3600.0
BREAK_AFTER = 8 * HOUR
BREAK_LENGTH = 0.5 * HOUR
SHIFT_DRIVING_LIMIT = 11 * HOUR
REST_LENGTH = 10 * HOUR
SHIFT_CYCLE = SHIFT_DRIVING_LIMIT + BREAK_LENGTH + REST_LENGTH


@dataclass(frozen=True)
class ScheduledStop:
    kind: str  # "break" | "rest"
    drive_seconds: float  # cumulative driving time at which the stop begins
    start_offset: float  # elapsed clock seconds from departure
    duration: float


def elapsed_seconds(drive_seconds: float, enabled: bool = True) -> float:
    """Clock time from departure until ``drive_seconds`` of driving are done."""
    if not enabled or drive_seconds <= 0:
        return max(drive_seconds, 0.0)
    completed_shifts = math.ceil(drive_seconds / SHIFT_DRIVING_LIMIT) - 1
    in_shift = drive_seconds - completed_shifts * SHIFT_DRIVING_LIMIT
    elapsed = completed_shifts * SHIFT_CYCLE + in_shift
    if in_shift > BREAK_AFTER:
        elapsed += BREAK_LENGTH
    return elapsed


def schedule_stops(total_drive_seconds: float, enabled: bool = True) -> list[ScheduledStop]:
    """All stops that occur strictly before the destination is reached."""
    if not enabled:
        return []
    stops: list[ScheduledStop] = []
    shift_start_drive = 0.0
    while True:
        break_at = shift_start_drive + BREAK_AFTER
        if break_at >= total_drive_seconds:
            break
        stops.append(ScheduledStop("break", break_at, elapsed_seconds(break_at), BREAK_LENGTH))
        rest_at = shift_start_drive + SHIFT_DRIVING_LIMIT
        if rest_at >= total_drive_seconds:
            break
        stops.append(
            ScheduledStop("rest", rest_at, elapsed_seconds(rest_at), REST_LENGTH)
        )
        shift_start_drive = rest_at
    return stops


def drive_seconds_at_elapsed(elapsed: float, enabled: bool = True) -> float:
    """Inverse of :func:`elapsed_seconds`: driving done after ``elapsed`` clock seconds."""
    if not enabled or elapsed <= 0:
        return max(elapsed, 0.0)
    shifts, r = divmod(elapsed, SHIFT_CYCLE)
    if r <= BREAK_AFTER:
        in_shift = r
    elif r <= BREAK_AFTER + BREAK_LENGTH:
        in_shift = BREAK_AFTER
    elif r <= SHIFT_DRIVING_LIMIT + BREAK_LENGTH:
        in_shift = r - BREAK_LENGTH
    else:
        in_shift = SHIFT_DRIVING_LIMIT
    return shifts * SHIFT_DRIVING_LIMIT + in_shift
