"""Match time and periods (spec sections 2 and 15)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from engine import constants as c


class Period(Enum):
    """Extra time and shootouts join in milestone 8c."""

    PRE_MATCH = "PRE_MATCH"
    FIRST_HALF = "FIRST_HALF"
    HALF_TIME = "HALF_TIME"
    SECOND_HALF = "SECOND_HALF"
    FULL_TIME = "FULL_TIME"

    @property
    def is_played(self) -> bool:
        return self in _START_MINUTE


_START_MINUTE = {Period.FIRST_HALF: 0, Period.SECOND_HALF: c.HALF_MINUTES}

NEXT_PERIOD = {
    Period.PRE_MATCH: Period.FIRST_HALF,
    Period.FIRST_HALF: Period.HALF_TIME,
    Period.HALF_TIME: Period.SECOND_HALF,
    Period.SECOND_HALF: Period.FULL_TIME,
}


@dataclass
class MatchClock:
    period: Period = Period.PRE_MATCH
    elapsed_seconds: float = 0.0  # within the current period
    added_time: float = 0.0  # seconds

    def start(self, period: Period) -> None:
        self.period = period
        self.elapsed_seconds = 0.0
        self.added_time = 0.0

    def advance(self, dt: float) -> None:
        self.elapsed_seconds += dt

    def period_over(self) -> bool:
        """Periods that aren't played (such as half time) take no simulated time."""
        if not self.period.is_played:
            return True
        return self.elapsed_seconds >= c.HALF_MINUTES * c.SECONDS_PER_MINUTE + self.added_time

    def match_minute(self) -> int:
        """The minute being played, from 1. Added time stays on the half's last minute."""
        if self.period is Period.PRE_MATCH:
            return 0
        if self.period is Period.HALF_TIME:
            return c.HALF_MINUTES
        if self.period is Period.FULL_TIME:
            return 2 * c.HALF_MINUTES
        minute = int(self.elapsed_seconds // c.SECONDS_PER_MINUTE) + 1
        return _START_MINUTE[self.period] + min(minute, c.HALF_MINUTES)
