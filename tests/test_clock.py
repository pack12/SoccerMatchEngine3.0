import pytest

from engine.clock import MatchClock, Period


@pytest.mark.parametrize(
    ("period", "elapsed", "minute"),
    [
        (Period.FIRST_HALF, 0, 1),
        (Period.FIRST_HALF, 60, 2),
        (Period.FIRST_HALF, 45 * 60 + 30, 45),
        (Period.SECOND_HALF, 0, 46),
        (Period.SECOND_HALF, 45 * 60 + 30, 90),
    ],
)
def test_match_minute(period, elapsed, minute):
    assert MatchClock(period, elapsed_seconds=elapsed).match_minute() == minute


def test_a_half_lasts_45_minutes_plus_added_time():
    clock = MatchClock(Period.FIRST_HALF, added_time=30)
    clock.advance(45 * 60 + 29.75)
    assert not clock.period_over()
    clock.advance(0.25)
    assert clock.period_over()
