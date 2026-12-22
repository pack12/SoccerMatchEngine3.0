"""Stats come only from the event log."""

import pytest

from engine.events import EventLog, EventType, MatchEvent, PassOutcome
from engine.loader import load_setup
from engine.state import RestartType
from engine.stats import MatchStats


def test_stats_match_a_hand_written_log():
    setup = load_setup(1)
    pass_, done = EventType.PASS, PassOutcome.COMPLETE
    log = EventLog(
        [
            MatchEvent(0, EventType.PERIOD_START),
            MatchEvent(10, EventType.KICK_OFF, player_id=11),
            MatchEvent(15, pass_, player_id=11, outcome=done),
            MatchEvent(30, pass_, player_id=7, outcome=PassOutcome.INTERCEPTED),
            MatchEvent(30, EventType.INTERCEPTION, player_id=104, target_id=7),
            MatchEvent(40, pass_, player_id=104, outcome=PassOutcome.OUT),
            MatchEvent(  # ten ticks out of play, which count for nobody
                50, EventType.RESTART, player_id=2, from_set_piece=RestartType.THROW_IN
            ),
            MatchEvent(60, EventType.PERIOD_END),
        ]
    )
    stats = MatchStats.from_events(log, setup)
    home, away = stats.teams[setup.home], stats.teams[setup.away]
    assert (home.passes, home.passes_completed, home.interceptions) == (2, 1, 0)
    assert (away.passes, away.passes_completed, away.interceptions) == (1, 0, 1)
    assert home.pass_completion == 0.5
    assert home.restarts == {RestartType.THROW_IN: 1} and not away.restarts
    assert (home.possession_ticks, away.possession_ticks) == (30, 10)
    assert stats.possession(setup.home) == pytest.approx(0.75)


def test_an_empty_log_gives_zeros():
    setup = load_setup(1)
    stats = MatchStats.from_events(EventLog(), setup)
    assert stats.possession(setup.home) == stats.teams[setup.home].pass_completion == 0
