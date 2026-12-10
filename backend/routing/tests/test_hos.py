import pytest

from routing.services.hos import elapsed_seconds, schedule_stops

H = 3600


@pytest.mark.parametrize(
    "drive_h, elapsed_h",
    [
        (0, 0),
        (5, 5),
        (8, 8),          # break starts exactly at 8h of driving
        (9, 9.5),        # +30 min break
        (11, 11.5),      # end of first shift
        (12, 22.5),      # +10 h rest, then 1 h into second shift
        (19, 29.5),      # second shift: 8 h driving, no break yet
        (20, 31),        # second shift break taken
    ],
)
def test_elapsed_with_hos(drive_h, elapsed_h):
    assert elapsed_seconds(drive_h * H) == pytest.approx(elapsed_h * H)


def test_elapsed_without_hos_is_identity():
    assert elapsed_seconds(15 * H, enabled=False) == 15 * H


def test_no_stops_on_short_trip():
    assert schedule_stops(7.9 * H) == []


def test_stops_on_long_trip():
    stops = schedule_stops(20 * H)
    assert [s.kind for s in stops] == ["break", "rest", "break"]
    assert stops[0].start_offset == pytest.approx(8 * H)
    assert stops[1].start_offset == pytest.approx(11.5 * H)
    assert stops[2].start_offset == pytest.approx(29.5 * H)


def test_no_stop_exactly_at_arrival():
    assert schedule_stops(8 * H) == []
    assert [s.kind for s in schedule_stops(11 * H)] == ["break"]


def test_stops_disabled():
    assert schedule_stops(30 * H, enabled=False) == []


@pytest.mark.parametrize(
    "elapsed_h, drive_h",
    [(0, 0), (8, 8), (8.25, 8), (9.5, 9), (11.5, 11), (15, 11), (21.5, 11), (22.5, 12)],
)
def test_drive_at_elapsed_inverts_elapsed(elapsed_h, drive_h):
    from routing.services.hos import drive_seconds_at_elapsed

    assert drive_seconds_at_elapsed(elapsed_h * H) == pytest.approx(drive_h * H)
