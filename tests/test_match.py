"""Periods, ends and walking to formation spots."""

import pytest

from engine import constants as c
from engine.clock import Period
from engine.events import EventType
from engine.loader import load_setup
from engine.match import MatchEngine
from helpers import Watcher, play

TICKS_PER_HALF = int(45 * 60 / c.TICK_SECONDS)


def test_period_events_are_in_order_and_on_time():
    assert [(e.tick, e.type, e.reason) for e in play().log.events] == [
        (0, EventType.PERIOD_START, "FIRST_HALF"),
        (TICKS_PER_HALF, EventType.PERIOD_END, "FIRST_HALF"),
        (TICKS_PER_HALF, EventType.PERIOD_START, "SECOND_HALF"),
        (2 * TICKS_PER_HALF, EventType.PERIOD_END, "SECOND_HALF"),
    ]


def test_second_half_swaps_ends_and_kick_off_team():
    watcher = Watcher(
        lambda s: (
            s.clock.period,
            s.kick_off_team.name,
            tuple((t.name, d) for t, d in s.attacking_direction.items()),
        )
    )
    play(1, watcher)
    first = {v[1:] for v in watcher.seen if v[0] is Period.FIRST_HALF}
    second = {v[1:] for v in watcher.seen if v[0] is Period.SECOND_HALF}
    assert len(first) == len(second) == 1  # neither changes during a half
    (kicker_1, ends_1), (kicker_2, ends_2) = first.pop(), second.pop()
    assert kicker_1 != kicker_2
    assert ends_2 == tuple((name, -direction) for name, direction in ends_1)


def test_everyone_reaches_a_mirrored_spot_in_each_half():
    ends: dict[Period, dict[int, tuple[float, float]]] = {}
    shapes: dict[Period, dict[int, str]] = {}

    class LastPositions:
        def on_tick(self, state):
            period = state.clock.period
            if period.is_played:
                ends[period] = {
                    p.player.id: (p.position.x, p.position.y) for p in state.players()
                }
                shapes[period] = {p.player.id: state.phase[p.team].value for p in state.players()}

    setup = load_setup(1)
    MatchEngine(setup, [LastPositions()]).simulate()

    slots = {
        s.player.id: s.formation_slot
        for lineup in (setup.home_lineup, setup.away_lineup)
        for s in lineup.starters
    }
    for period, home_direction in ((Period.FIRST_HALF, 1), (Period.SECOND_HALF, -1)):
        assert len(ends[period]) == 22
        for pid, (x, y) in ends[period].items():
            slot = slots[pid]
            attacking = shapes[period][pid] == "ATTACKING"
            base = slot.base_in_possession if attacking else slot.base_out_of_possession
            direction = home_direction if pid < 100 else -home_direction
            assert (x, y) == pytest.approx((base.x * direction, base.y * direction), abs=0.02)


def test_players_jog_to_their_spots():
    watcher = Watcher(lambda s: max(p.velocity.length() for p in s.players()))
    play(1, watcher)
    assert max(watcher.seen) == pytest.approx(c.JOG_SPEED)


def test_condition_drops_and_partly_recovers_at_half_time():
    watcher = Watcher(lambda s: sum(p.condition for p in s.players()) / 22)
    play(1, watcher)
    before, after = watcher.seen[TICKS_PER_HALF - 2], watcher.seen[TICKS_PER_HALF - 1]
    assert before < watcher.seen[0]
    assert before < after <= watcher.seen[0] + 0.001


def test_an_engine_plays_only_one_match():
    engine = MatchEngine(load_setup(1))
    engine.simulate()
    with pytest.raises(RuntimeError):
        engine.simulate()
