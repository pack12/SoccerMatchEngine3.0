"""Whole matches: periods, ends, kick-offs and stats."""

import pytest

from engine import constants as c
from engine.clock import Period
from engine.events import EventType, GoalOutcome, ShotOutcome
from engine.loader import load_setup
from engine.match import MatchEngine
from engine.state import PlayStatus
from engine.vec import Vec2
from helpers import play

TICKS_PER_HALF = int(45 * 60 / c.TICK_SECONDS)
PERIOD_EVENTS = (EventType.PERIOD_START, EventType.KICK_OFF, EventType.PERIOD_END)


class Recorder:
    """Keeps what several tests need from one match, so it's only played once."""

    def __init__(self):
        self.sides = {}
        self.kick_offs = []
        self.conditions = []
        self.clock_before_kick_off = set()
        self._was_dead = True
        self._before = None

    def on_tick(self, state):
        period = state.clock.period
        self.conditions.append((period, sum(p.condition for p in state.players()) / 22))
        if not period.is_played:
            return
        ends = tuple((t.name, d) for t, d in state.attacking_direction.items())
        self.sides.setdefault(period, set()).add((state.kick_off_team.name, ends))
        is_dead = state.status is PlayStatus.DEAD_BALL
        if period not in {k[0] for k in self.kick_offs}:
            if is_dead:
                self.clock_before_kick_off.add(state.clock.elapsed_seconds)
            else:
                self.kick_offs.append((period, state.attacking_direction.copy(), self._before))
        self._before = [
            (p.team, p.position, p is (state.restart.taker if state.restart else None))
            for p in state.players()
        ]


@pytest.fixture(scope="module")
def match():
    recorder = Recorder()
    setup = load_setup(1)
    return recorder, MatchEngine(setup, [recorder]).simulate(), setup


def test_period_and_kick_off_events_are_in_order(match):
    _, result, _ = match
    events = []
    for e in result.log.events:
        after_goal = events and events[-1].type is EventType.KICK_OFF
        if e.type in PERIOD_EVENTS and not (after_goal and e.type is EventType.KICK_OFF):
            events.append(e)  # skips kick-offs after goals
    assert [e.type for e in events] == [*PERIOD_EVENTS, *PERIOD_EVENTS]
    assert [e.reason for e in events if e.reason] == ["FIRST_HALF"] * 2 + ["SECOND_HALF"] * 2
    assert events[3].tick == events[2].tick
    for start, end in ((events[1], events[2]), (events[4], events[5])):
        assert end.tick - start.tick == TICKS_PER_HALF


def test_every_event_says_which_minute_it_happened_in(match):
    log = match[1].log.events
    assert all(e.minute is not None for e in log)
    starts = [e for e in log if e.type is EventType.PERIOD_START]
    ends = [e for e in log if e.type is EventType.PERIOD_END]
    assert [e.minute for e in starts] == [1, 46] and [e.minute for e in ends] == [45, 90]

    second_half = log.index(starts[1])
    for half, before in ((log[:second_half], 0), (log[second_half:], 45)):
        kick_off = next(e.tick for e in half if e.type is EventType.KICK_OFF)
        for e in half:
            played = max(0, e.tick - kick_off) * c.TICK_SECONDS
            assert e.minute == before + min(45, int(played // 60) + 1)


def test_the_clock_waits_for_the_kick_off(match):
    assert match[0].clock_before_kick_off == {0.0}


def test_second_half_swaps_ends_and_kick_off_team(match):
    sides = match[0].sides
    assert len(sides[Period.FIRST_HALF]) == len(sides[Period.SECOND_HALF]) == 1
    (kicker_1, ends_1), = sides[Period.FIRST_HALF]
    (kicker_2, ends_2), = sides[Period.SECOND_HALF]
    assert kicker_1 != kicker_2
    assert ends_2 == tuple((name, -direction) for name, direction in ends_1)
    log = match[1].log.events
    starts = [i for i, e in enumerate(log) if e.type is EventType.PERIOD_START]
    first, second = (
        next(e for e in log[i:] if e.type is EventType.KICK_OFF) for i in starts
    )
    assert (first.player_id < 100) != (second.player_id < 100)


def test_everyone_is_legal_at_kick_off(match):
    recorder, _, _ = match
    assert len(recorder.kick_offs) == 2
    for _, directions, players in recorder.kick_offs:
        taker_team = next(team for team, _, is_taker in players if is_taker)
        for team, position, is_taker in players:
            if is_taker:
                assert position.length() <= c.TAKER_DISTANCE
                continue
            assert position.x * directions[team] <= 0
            if team is not taker_team:
                assert position.distance_to(Vec2(0, 0)) >= c.RESTART_DISTANCE


def test_condition_drops_and_partly_recovers_at_half_time(match):
    conditions = match[0].conditions
    first_half = [value for period, value in conditions if period is Period.FIRST_HALF]
    second_half = [value for period, value in conditions if period is Period.SECOND_HALF]
    assert first_half[-1] < first_half[0]
    assert first_half[-1] < second_half[0] < first_half[0]
    assert second_half[-1] < second_half[0]


def test_a_match_looks_like_football(match):
    """Wide bands: a sanity check, not calibration."""
    _, result, setup = match
    for team in (setup.home, setup.away):
        stats = result.stats.teams[team]
        assert 300 < stats.passes < 1000
        assert 0.7 < stats.pass_completion < 0.95
        assert 0.3 < result.stats.possession(team) < 0.7
    passes = sum(t.passes for t in result.stats.teams.values())
    assert sum(t.long_passes for t in result.stats.teams.values()) < 0.25 * passes
    total = sum(result.stats.possession(t) for t in (setup.home, setup.away))
    assert total == pytest.approx(1)


def test_the_score_matches_the_log(match):
    _, result, setup = match
    shots = [e for e in result.log.events if e.type is EventType.SHOT]
    goals = [e for e in result.log.events if e.type is EventType.GOAL]
    for team in (setup.home, setup.away):
        assert result.stats.teams[team].goals == result.score[team]
    assert len(goals) == sum(result.score.values()) > 0
    scored = [e for e in shots if e.outcome is ShotOutcome.GOAL]
    assert len(scored) == sum(e.outcome is GoalOutcome.GOAL for e in goals)
    assert all(0 < e.xg < 1 for e in shots)


def test_the_team_that_conceded_kicks_off(match):
    _, result, setup = match
    home_ids = {p.id for p in setup.home.squad}
    log = result.log.events
    for i, goal in enumerate(log):
        if goal.type is not EventType.GOAL:
            continue
        restart = next(
            e for e in log[i:] if e.type in (EventType.KICK_OFF, EventType.PERIOD_END)
        )
        if restart.type is EventType.PERIOD_END:
            continue
        scored_by_home = (goal.player_id in home_ids) != (goal.outcome is GoalOutcome.OWN_GOAL)
        assert (restart.player_id in home_ids) != scored_by_home


def test_every_pass_is_logged_with_a_possession(match):
    log = match[1].log.events
    assert all(e.possession_id for e in log if e.type is EventType.PASS)
    interceptions = [e for e in log if e.type is EventType.INTERCEPTION]
    assert len({e.possession_id for e in interceptions}) == len(interceptions)


def test_an_engine_plays_only_one_match():
    engine = MatchEngine(load_setup(1))
    engine._state.clock.start(Period.FULL_TIME)
    with pytest.raises(RuntimeError):
        engine.simulate()
